#!/usr/bin/env bash
# Build a Debian package (.deb) of CredExpress.
#
# Usage:  packaging/build-deb.sh          (from anywhere)
# Output: dist/credexpress_<version>_all.deb   (dist/ at the top of the checkout)
# Then:   sudo apt install --reinstall ./dist/credexpress_<version>_all.deb
#         (--reinstall, or apt skips a rebuild whose version is already installed)
#
# Built by hand with dpkg-deb rather than with debhelper: CredExpress is pure Python
# with no build step, so all the package has to do is put files in the right
# places and name its dependencies. PyQt6 and PyYAML come from the distribution
# (python3-pyqt6, python3-yaml) rather than being bundled, which keeps the
# package architecture-independent and tiny. windowchrome isn't packaged
# anywhere, so its source is copied in from the sibling checkout.
#
# Installed layout:
#   /usr/bin/credexpress                              launcher
#   /usr/lib/credexpress/credexpress/                      the app, including data/
#                                                (the window icon)
#   /usr/lib/credexpress/windowchrome/                copy of ../windowchrome
#   /usr/lib/credexpress/docs/                        the User Guide (help.DOCS_DIR), and the
#                                                Developer Guide beside it
#   /usr/share/applications/credexpress.desktop       menu entry
#   /usr/share/icons/hicolor/*/apps/credexpress.png   themed icon, every size
#   /etc/apport/report-ignore/credexpress             no crash reports for gpg
#
# __main__ calls setDesktopFileName("credexpress") to tie the window to the desktop
# entry, so renaming either one breaks the icon in the dock.
#
# That the installed files belong to root is a security feature, not a side effect.
# The checkout can be changed by anything running as the user, or in a VM that shares
# the folder, so running it with real credentials would let any of those alter the
# program that takes the master password. Use only the installed copy for that.
set -euo pipefail

# Every directory the package creates must be 755 and every file 644 or 755,
# whatever the builder's own umask is (Ubuntu's default 002 would otherwise
# leave /usr, /usr/lib and friends group-writable in the package).
umask 022

# HERE is packaging/, which holds what only the package needs (this script, the
# desktop entry template, the icons); ROOT is the checkout, which holds the app.
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(dirname -- "$HERE")"
WINDOWCHROME="$ROOT/../windowchrome/windowchrome"
DIST="$ROOT/dist"
PACKAGE=credexpress
ARCH=all

die() {
  echo "Error: $*" >&2
  exit 1
}

command -v dpkg-deb >/dev/null 2>&1 || die "dpkg-deb not found (it is part of dpkg, on every Debian-based system)."

VERSION="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$ROOT/pyproject.toml" | head -n 1)"
[ -n "$VERSION" ] || die "could not read the version from pyproject.toml."

[ -f "$WINDOWCHROME/__init__.py" ] || die "windowchrome not found at $WINDOWCHROME.
It has to be checked out beside CredExpress, as ../windowchrome."

# The Maintainer field is whoever builds the package, taken from git (where there is
# one) unless CREDEXPRESS_MAINTAINER="Name <email>" says otherwise.
if [ -z "${CREDEXPRESS_MAINTAINER:-}" ]; then
  name="$(git -C "$ROOT" config user.name 2>/dev/null || true)"
  email="$(git -C "$ROOT" config user.email 2>/dev/null || true)"
  [ -n "$name" ] && [ -n "$email" ] || die "set git user.name and user.email, or CREDEXPRESS_MAINTAINER=\"Name <email>\"."
  CREDEXPRESS_MAINTAINER="$name <$email>"
fi

STAGE="$DIST/${PACKAGE}_${VERSION}_${ARCH}"
DEB="$DIST/${PACKAGE}_${VERSION}_${ARCH}.deb"
LIB="$STAGE/usr/lib/$PACKAGE"
rm -rf "$STAGE" "$DEB"

# -- files -------------------------------------------------------------------

install -d -m 755 \
  "$LIB" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/doc/$PACKAGE" \
  "$STAGE/DEBIAN"

# Copy every file of a directory tree into the stage: files 644, and the
# directories `install -D` creates for them 755 (the umask above). Whole trees
# rather than a glob per directory, so a new module, subpackage or data file
# ships without anyone having to remember a line here — a per-directory copy
# would leave it out of a package that installs cleanly and fails on first
# use. __pycache__ is left behind on purpose and compiled fresh by postinst.
copy_tree() {
  local src="$1" dest="$2" file
  while IFS= read -r -d '' file; do
    install -D -m 644 "$src/$file" "$dest/$file"
  done < <(cd "$src" && find . -name __pycache__ -prune -o -type f -print0)
}

copy_tree "$ROOT/credexpress" "$LIB/credexpress"
copy_tree "$WINDOWCHROME" "$LIB/windowchrome"
copy_tree "$ROOT/docs" "$LIB/docs"

install -m 644 "$ROOT/LICENSE.md" "$STAGE/usr/share/doc/$PACKAGE/copyright"

# Icon=credexpress in the desktop entry is a *theme* name, not a path, so the PNGs
# have to land in the hicolor theme for it to resolve. They are checked in at
# every size rather than converted here, which keeps this script free of
# Pillow and ImageMagick; regenerate them with packaging/icons/make-icons.py if
# the artwork changes. (icons/source.png is that artwork and is not installed.)
for icon in "$HERE"/icons/hicolor/*/apps/credexpress.png; do
  size_dir="$(basename "$(dirname "$(dirname "$icon")")")"
  install -d -m 755 "$STAGE/usr/share/icons/hicolor/$size_dir/apps"
  install -m 644 "$icon" "$STAGE/usr/share/icons/hicolor/$size_dir/apps/credexpress.png"
done

# -I (isolated mode) keeps PYTHONPATH and ~/.local site-packages out, so the app
# always runs against the distribution's python3-pyqt6 and python3-yaml rather
# than a pip-installed copy that happens to be lying around.
#
# Swap is turned off for the app, so that nothing decrypted is written to disk that
# way. That takes a systemd user session that allows it. Where there is none the app
# still starts, without it.
cat > "$STAGE/usr/bin/$PACKAGE" <<'EOF'
#!/bin/sh
# Launcher, installed by the credexpress package.
APP='import sys; sys.path.insert(0, "/usr/lib/credexpress"); from credexpress.__main__ import main; sys.exit(main())'
# The first one keeps systemd-run from replacing a "$" in a file name. Versions before
# 254 don't have that option, and refuse it.
for expand in --expand-environment=no ""; do
  if systemd-run --user --scope -q --collect $expand -p MemorySwapMax=0 true 2>/dev/null; then
    exec systemd-run --user --scope -q --collect $expand -p MemorySwapMax=0 /usr/bin/python3 -I -c "$APP" "$@"
  fi
done
exec /usr/bin/python3 -I -c "$APP" "$@"
EOF
chmod 755 "$STAGE/usr/bin/$PACKAGE"

# The desktop entry, pointed at the installed launcher. Icon= is already the
# theme name and is rewritten only to keep it pinned to $PACKAGE. The
# template's comment lines are dropped, since they only describe the template.
sed \
  -e '/^#/d' \
  -e "s|^Exec=.*|Exec=$PACKAGE|" \
  -e "s|^Icon=.*|Icon=$PACKAGE|" \
  "$HERE/credexpress.desktop" > "$STAGE/usr/share/applications/credexpress.desktop"
chmod 644 "$STAGE/usr/share/applications/credexpress.desktop"

# While gpg works for the app, it holds the master password and the decrypted text. Any
# of the user's programs can crash it, and Ubuntu's crash reporter, apport, would then
# save its memory in a file that program can read. apport skips the programs listed here,
# and only root can change the list. It has to be readable by everyone, because apport
# reads it as the user. Without apport, it does nothing.
#
# Deliberately not a conffile, although it is in /etc: every install puts it back, and
# removing the package removes it.
install -d -m 755 "$STAGE/etc/apport/report-ignore"
cat > "$STAGE/etc/apport/report-ignore/$PACKAGE" <<'EOF'
# Installed by the credexpress package. A crash report for gpg could contain the
# master password and every password in the credential file.
/usr/bin/gpg
EOF
chmod 644 "$STAGE/etc/apport/report-ignore/$PACKAGE"

# -- smoke test ----------------------------------------------------------------

# A file the copy missed installs cleanly and fails on first launch, so the
# staged tree is checked before it is packed, with the launcher's own
# interpreter (/usr/bin/python3, not whichever python3 is first on PATH, which
# in an activated venv or a pyenv/conda/uv shell has no python3-yaml) and its
# flags (-I) plus -B so nothing is written into the stage. Three checks, the first
# two needing nothing but Python and PyYAML, so they run on a build machine
# with no Qt:
#
#   - every import inside the staged packages names a file that was staged;
#   - the window icon and the User Guide are there, with every file the guide links to,
#     fake entries are read correctly, and crash reports are turned off for the gpg
#     that the app runs;
#   - the modules import: all of them where /usr/bin/python3 has PyQt6, and
#     otherwise only the Qt-free ones.
[ -x /usr/bin/python3 ] || die "/usr/bin/python3 not found; it is needed to check the staged files (apt install python3)."
/usr/bin/python3 -I -B - "$LIB" <<'PY' || die "the staged files failed the smoke test (above); nothing was packaged."
import ast
import importlib
import pathlib
import re
import sys

lib = pathlib.Path(sys.argv[1])
sys.path.insert(0, str(lib))
problems = []


def is_module(path):
    return path.with_suffix(".py").is_file() or (path / "__init__.py").is_file()


for package in ("credexpress", "windowchrome"):
    for source in sorted((lib / package).rglob("*.py")):
        where = source.relative_to(lib)
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                base = source.parent
                for _ in range(node.level - 1):
                    base = base.parent
                if node.module:
                    if not is_module(base.joinpath(*node.module.split("."))):
                        problems.append(f"{where}: from {'.' * node.level}{node.module}")
                elif not (base / "__init__.py").is_file():
                    problems.append(f"{where}: from {'.' * node.level} (no package)")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module]
                for name in names:
                    top = name.split(".")[0]
                    if top in ("credexpress", "windowchrome") and not is_module(lib.joinpath(*name.split("."))):
                        problems.append(f"{where}: import {name}")

if not (lib / "credexpress" / "data" / "credexpress.png").is_file():
    problems.append("credexpress/data/credexpress.png is missing (the window icon and the Unlock screen use it)")

if not (lib / "docs" / "USER_GUIDE.md").is_file():
    problems.append("docs/USER_GUIDE.md is missing (help.DOCS_DIR opens it)")
for doc in sorted((lib / "docs").rglob("*.md")):
    for target in re.findall(r"\]\(([^)\s]+)", doc.read_text(encoding="utf-8")):
        if re.match(r"[a-z]+:|#", target):
            continue
        if not (doc.parent / target.split("#")[0]).exists():
            problems.append(f"{doc.relative_to(lib)}: link to {target}")

from credexpress.entries import parse

parsed = parse('# heading\n>Fake Service, user, p,w "x" \\\n>malformed\n')
found = [(entry.service, entry.username, entry.password) for entry in parsed.entries]
if found != [("Fake Service", "user", 'p,w "x" \\')] or parsed.malformed != (3,):
    problems.append("entries.parse() did not read the fake entries correctly")

from credexpress.gpg import GPG

ignored = lib.parents[2] / "etc" / "apport" / "report-ignore" / "credexpress"
if not ignored.is_file() or GPG not in ignored.read_text(encoding="utf-8").splitlines():
    problems.append(f"etc/apport/report-ignore/credexpress is missing or does not list {GPG}")

try:
    import PyQt6.QtWidgets  # noqa: F401
    modules = [p.stem for p in (lib / "credexpress").glob("*.py") if p.stem != "__init__"]
    scope = "every module"
except ImportError:
    modules = ["config", "entries", "gpg", "hardening", "store"]
    scope = "the Qt-free modules (no PyQt6 for this python3)"
for name in sorted(modules):
    try:
        importlib.import_module(f"credexpress.{name}")
    except Exception as exc:
        problems.append(f"import credexpress.{name}: {exc!r}")

if problems:
    print("\n".join(problems), file=sys.stderr)
    sys.exit(1)
print(f"Smoke test passed: imports resolve, fake entries are read, {scope} import.")
PY

# -- package metadata --------------------------------------------------------

# Compiled as root at install time, since a user running CredExpress can't write
# __pycache__ under /usr/lib; without it every launch compiles in memory.
# The two cache refreshes are what make the icon and the menu entry appear
# without a logout; both are absent on a bare system and harmless when they are.
cat > "$STAGE/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  python3 -m compileall -q /usr/lib/credexpress >/dev/null 2>&1 || true
  gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
  update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
EOF

# Removes what postinst compiled, so dpkg can remove the directories it
# installed (it only deletes files it knows about). Runs before upgrades too;
# the new version's postinst compiles again.
cat > "$STAGE/DEBIAN/prerm" <<'EOF'
#!/bin/sh
set -e
find /usr/lib/credexpress -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
EOF

# The icon is gone by now, so the cache has to be rebuilt again or the desktop
# keeps showing it in menus until something else refreshes it.
cat > "$STAGE/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
  gtk-update-icon-cache -f -t /usr/share/icons/hicolor >/dev/null 2>&1 || true
  update-desktop-database /usr/share/applications >/dev/null 2>&1 || true
fi
EOF
chmod 755 "$STAGE/DEBIAN/postinst" "$STAGE/DEBIAN/prerm" "$STAGE/DEBIAN/postrm"

INSTALLED_SIZE="$(du -sk --exclude=DEBIAN "$STAGE" | cut -f1)"

cat > "$STAGE/DEBIAN/control" <<EOF
Package: $PACKAGE
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Depends: python3 (>= 3.11), python3-pyqt6, python3-yaml, gpg
Recommends: qt6-wayland
Maintainer: $CREDEXPRESS_MAINTAINER
Installed-Size: $INSTALLED_SIZE
Description: personal password manager over one GPG-encrypted text file
 CredExpress finds entries by service name and copies the username or password
 to the clipboard for a short time, without showing the password. The file can
 also be edited as plain text. It is decrypted only in memory, and stays an
 ordinary GPG file that gpg -d can open.
EOF

# -- build -------------------------------------------------------------------

# --root-owner-group: files owned by root without needing fakeroot.
# -Zxz: every dpkg can read xz; Ubuntu's default zstd is not readable by
# older Debian dpkg releases.
dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$DEB" >/dev/null
rm -rf "$STAGE"

echo "Built $DEB"
echo ""
echo "Install:  sudo apt install --reinstall $DEB"
echo "Remove:   sudo apt remove $PACKAGE"
