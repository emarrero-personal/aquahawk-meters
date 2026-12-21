"""Export Home Assistant icon sizes from the project's approved artwork."""

from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "branding/aquahawk_meters.png"
OUTPUT = ROOT / "custom_components/aquahawk_meters/brand"


def render(size):
    """Resize without cropping the artwork or replacing its transparency."""
    with Image.open(SOURCE) as original:
        icon = ImageOps.contain(
            original.convert("RGBA"), (size, size), Image.Resampling.LANCZOS
        )
    canvas = Image.new("RGBA", (size, size))
    canvas.alpha_composite(icon, ((size - icon.width) // 2, (size - icon.height) // 2))
    return canvas


if __name__ == "__main__":
    OUTPUT.mkdir(exist_ok=True)
    render(256).save(OUTPUT / "icon.png", optimize=True)
    render(512).save(OUTPUT / "icon@2x.png", optimize=True)
