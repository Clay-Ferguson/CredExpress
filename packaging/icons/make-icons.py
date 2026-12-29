#!/usr/bin/env python3
"""Regenerate the installable PNG icon set from source.png beside it.

Only needed when the source artwork changes; the PNGs it writes are checked in, so
build-deb.sh never has to convert anything (and never needs Pillow).

    uv run --no-project --with pillow packaging/icons/make-icons.py

An icon theme's sizes are squares, so artwork that isn't one is centered on a
transparent square canvas first and nothing is stretched. Sizes stop below the
source's own (512x512): anything larger would only be the same picture blurred. The
window icon (credexpress/data/credexpress.png), which a checkout run needs because no
desktop entry is installed to supply one, is a copy of the largest.
"""
from pathlib import Path

from PIL import Image

SIZES = (16, 22, 24, 32, 48, 64, 128, 256)

root = Path(__file__).resolve().parent
checkout = root.parents[1]
art = Image.open(root / "source.png").convert("RGBA")
side = max(art.size)
square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
square.paste(art, ((side - art.width) // 2, (side - art.height) // 2))

outputs = [(size, root / f"hicolor/{size}x{size}/apps/credexpress.png") for size in SIZES]
outputs.append((SIZES[-1], checkout / "credexpress/data/credexpress.png"))
for size, out in outputs:
    out.parent.mkdir(parents=True, exist_ok=True)
    square.resize((size, size), Image.Resampling.LANCZOS).save(out, optimize=True)
    print(out.relative_to(checkout))
