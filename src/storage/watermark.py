from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageStat

from src.storage.constants import MemeType

FONT_FILE = Path(__file__).parent.parent.parent / "static/fonts" / "WorkSans-Medium.ttf"
WIDTH_RATIO = 0.05
TEXT_OPACITY = 0.35
MARGIN = 5
WHITE = 255
LIGHT_BACKGROUND = 178


def draw_text_with_outline(
    draw: ImageDraw,
    position: tuple,
    text: str,
    font: ImageFont,
    text_colour: tuple,
    outline_colour: tuple,
) -> None:
    x, y = position
    for adj in range(-1, 2):
        for ops in range(-1, 2):
            if adj != 0 or ops != 0:
                draw.text((x + adj, y + ops), text, font=font, fill=outline_colour)
    draw.text(position, text, font=font, fill=text_colour)


def find_least_detailed_corner(
    img: Image.Image, text_bbox: tuple[float, float, float, float]
) -> tuple[tuple[float, float], tuple[int, int, int]]:
    """The corner closest to plain black or white, and the text colour readable on it."""
    gray = img.convert("L")
    img_width, img_height = img.size
    width = text_bbox[2] - text_bbox[0]
    height = text_bbox[3] - text_bbox[1]
    right = img_width - width - MARGIN
    bottom = img_height - height - MARGIN
    corners = [(MARGIN, MARGIN), (right, MARGIN), (MARGIN, bottom), (right, bottom)]
    means = [
        (ImageStat.Stat(gray.crop((x, y, x + width, y + height))).mean[0], (x, y))
        for x, y in corners
    ]
    mean, corner = min(means, key=lambda item: min(item[0], WHITE - item[0]))
    return corner, (0, 0, 0) if mean > LIGHT_BACKGROUND else (WHITE, WHITE, WHITE)


def draw_corner_watermark(image_bytes: BytesIO, text: str) -> Image.Image:
    with Image.open(image_bytes).convert("RGBA") as base:
        layer = Image.new("RGBA", base.size, (WHITE, WHITE, WHITE, 0))
        draw = ImageDraw.Draw(layer)
        font = ImageFont.truetype(str(FONT_FILE), base.size[0] * WIDTH_RATIO // 2)
        position, colour = find_least_detailed_corner(base, draw.textbbox((0, 0), text, font=font))
        outline = (
            (0, 0, 0, WHITE) if colour == (WHITE, WHITE, WHITE) else (WHITE, WHITE, WHITE, WHITE)
        )
        draw_text_with_outline(draw, position, text, font, colour, outline)
        layer.putalpha(layer.getchannel("A").point(lambda alpha: alpha * TEXT_OPACITY))
        return Image.alpha_composite(base, layer).convert("RGB")


def add_watermark_to_meme_content(meme_content: bytes, meme_type: MemeType) -> bytes | None:
    if meme_type != MemeType.IMAGE:
        return meme_content

    try:
        image = draw_corner_watermark(BytesIO(meme_content), text="@ffmemesbot")
    except Exception as e:
        print(f"Error while adding watermark: {e}")
        return None

    buff = BytesIO()
    image.save(buff, "JPEG")
    return buff.getvalue()
