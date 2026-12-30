#!/usr/bin/env bash
# Shows the whole credentials file in the terminal, a page at a time. For
# emergencies, when CredExpress itself can't be run.
#
#   ./decrypt.sh
#
# It asks for the file and the master password, and needs only bash, gpg and less.
#
# Don't type a real master password into the copy in the project folder, which
# other programs can change. Keep a copy with a backup of your credential file, on a
# USB stick for example, and run that one. If the stick won't let it run:
#
#   bash decrypt.sh
#
# The decrypted text is never written to a file. It is held in a variable and sent
# through pipes, which exist only in memory. The app avoids pipes, because other
# programs of the same user can read them, but a shell script has nothing better.
set -uo pipefail
PATH=/usr/bin:/bin

fail() {
  echo "$*" >&2
  exit 1
}

# Also refuses `./decrypt.sh > file`, which would save every password.
[[ -t 0 && -t 1 ]] || fail "Run this in a terminal, without redirecting it."

for tool in gpg less; do
  command -v "$tool" >/dev/null || fail "$tool is not installed. Try: sudo apt install $tool"
done

# Start again with swap turned off, so that memory isn't written to disk. Where the
# system doesn't allow that, carry on without it. The installed launcher does the same.
NO_SWAP=(systemd-run --user --scope -q --collect -p MemorySwapMax=0)
if [[ -z "${DECRYPT_RESTARTED:-}" ]] && "${NO_SWAP[@]}" true 2>/dev/null; then
  DECRYPT_RESTARTED=1 exec "${NO_SWAP[@]}" bash "${BASH_SOURCE[0]}"
fi
# No crash dumps. Ubuntu's crash reporter ignores the limit, so the second line leaves
# nearly all memory out of any dump, for gpg and less too. That covers accidents, not a
# program that crashes them on purpose, because it can undo the second line first.
ulimit -c 0
{ echo 0 >/proc/self/coredump_filter; } 2>/dev/null

# -- the file ------------------------------------------------------------------

# -e makes Tab complete file names.
IFS= read -r -e -p "Full path of the credentials file: " file || exit 1
# Dragging a file into the terminal adds quotes and a space.
file="${file#"${file%%[![:space:]]*}"}"
file="${file%"${file##*[![:space:]]}"}"
if [[ "$file" == \'*\' || "$file" == \"*\" ]]; then file="${file:1:-1}"; fi
if [[ "$file" == "~/"* ]]; then file="$HOME/${file:2}"; fi
[[ -f "$file" ]] || fail "There is no such file: $file"
[[ -r "$file" ]] || fail "You don't have permission to read: $file"

# -- decrypting ----------------------------------------------------------------

# Prints the decrypted text. Returns 0 only if gpg finished without an error and
# said DECRYPTION_OKAY, 2 for a wrong password, 3 for a damaged file and 4 for
# anything else. Both signs are needed: see decrypt() in credexpress/gpg.py, which
# also explains the options. NEED_PASSPHRASE_SYM means the file was encrypted with a
# password. A file cut short can get that far and no further.
#
# The password goes through a pipe, never on a command line. gpg could ask for it
# itself, but then it passes through gpg-agent, which keeps running afterwards.
#
# The text goes out through descriptor 4, while awk reads gpg's status lines.
decrypt() {
  {
    printf '%s\n' "$password" |
      gpg --no-options --no-keyring --batch --quiet --no-symkey-cache \
        --pinentry-mode loopback --passphrase-fd 0 --status-fd 3 \
        --decrypt --output - -- "$file" 3>&1 >&4 2>/dev/null |
      awk '
        $2 == "DECRYPTION_OKAY" { okay = 1 }
        $2 == "NEED_PASSPHRASE_SYM" { encrypted = 1 }
        $2 == "ERROR" && /_BAD_PASSPHRASE/ { wrong = 1 }
        END { exit okay ? 0 : wrong ? 2 : encrypted ? 3 : 4 }'
    local codes=("${PIPESTATUS[@]}")
    if ((codes[2] != 0)); then return "${codes[2]}"; fi
    if ((codes[1] != 0)); then return 3; fi
  } 4>&1
}

while true; do
  IFS= read -rs -p "Master password: " password || exit 1
  echo
  if [[ -z "$password" ]]; then continue; fi
  text="$(decrypt)"
  result=$?
  unset password
  case $result in
    0) break ;;
    2) echo "Wrong master password. Try again, or press Ctrl+C to stop." ;;
    3) fail "The file is damaged, or has been altered since it was saved. Try a backup." ;;
    *) fail "The file isn't a password-encrypted GPG file, or gpg could not read it." ;;
  esac
done

# -- showing it ----------------------------------------------------------------

# Only once gpg has finished: run together, gpg and less both change the terminal's
# settings, and less sometimes stopped answering keys.
#
# printf into a pipe, never `<<<`, which writes a large text to a file in /tmp.
# LESSSECURE turns off everything in less that writes files or starts programs. The
# user's own LESS options are dropped, since -X would leave the passwords on screen.
# Ctrl+C is ignored by printf because it would cut the text short.
{
  trap '' INT
  printf '%s\n' "$text"
} 2>/dev/null |
  env -u LESS -u LESSOPEN -u LESSCLOSE LESSSECURE=1 LESSHISTFILE=- \
    less -i -P 'Space\: next page   b\: back   /word\: search   n\: next match   q\: quit'

# less puts the earlier screen back when it closes. A terminal that can't do that
# still shows the last page, so clear it.
tput smcup >/dev/null 2>&1 || clear
