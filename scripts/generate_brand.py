"""Render the original water-drop and meter-dial icon at both brand sizes."""

import math
from pathlib import Path

from PIL import Image, ImageDraw

OUTPUT = Path(__file__).resolve().parents[1] / "custom_components/aquahawk/brand"


def bezier(start, control1, control2, end):
    """Sample a cubic curve in a 256-unit coordinate system."""
    return [
        tuple(
            (1 - t) ** 3 * start[i]
            + 3 * (1 - t) ** 2 * t * control1[i]
            + 3 * (1 - t) * t**2 * control2[i]
            + t**3 * end[i]
            for i in (0, 1)
        )
        for t in (step / 80 for step in range(81))
    ]


def render(size):
    """Draw at four times resolution for smooth transparent edges."""
    scale = size * 4 / 256
    image = Image.new("RGBA", (size * 4, size * 4))
    draw = ImageDraw.Draw(image)
    outline = bezier((128, 16), (110, 49), (47, 111), (47, 153))
    outline += bezier((47, 153), (47, 261), (209, 261), (209, 153))
    outline += bezier((209, 153), (209, 111), (146, 49), (128, 16))
    draw.polygon([(x * scale, y * scale) for x, y in outline], fill="#0789B5")

    def box(values):
        return tuple(value * scale for value in values)

    draw.ellipse(box((73, 108, 183, 218)), fill="#FFFFFF")
    draw.arc(box((84, 119, 172, 207)), 200, 340, fill="#0B526E", width=round(7 * scale))
    for angle in (210, 240, 270, 300, 330):
        radians = math.radians(angle)
        points = [
            (
                (128 + radius * math.cos(radians)) * scale,
                (163 + radius * math.sin(radians)) * scale,
            )
            for radius in (33, 40)
        ]
        draw.line(points, fill="#0B526E", width=round(3 * scale))
    draw.line(box((128, 163, 151, 139)), fill="#F19A38", width=round(7 * scale))
    draw.ellipse(box((122, 157, 134, 169)), fill="#0B526E")
    draw.rounded_rectangle(box((100, 182, 156, 197)), radius=3 * scale, fill="#0B526E")
    return image.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    OUTPUT.mkdir(exist_ok=True)
    render(256).save(OUTPUT / "icon.png", optimize=True)
    render(512).save(OUTPUT / "icon@2x.png", optimize=True)
