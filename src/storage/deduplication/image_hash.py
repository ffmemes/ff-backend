import io

from PIL import Image


def dhash(content: bytes) -> int:
    """64-bit difference hash as a signed int64 (fits Postgres BIGINT)."""
    with Image.open(io.BytesIO(content)) as img:
        pixels = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS).tobytes()
    value = 0
    for row in range(8):
        for col in range(8):
            left = pixels[row * 9 + col]
            value = (value << 1) | (left > pixels[row * 9 + col + 1])
    return value - (1 << 64) if value >= 1 << 63 else value
