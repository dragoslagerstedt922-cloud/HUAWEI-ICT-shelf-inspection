"""Render and hold short-lived detection previews for the current server."""
from io import BytesIO
from secrets import token_urlsafe
from threading import Lock
from time import monotonic

from PIL import Image, ImageDraw, ImageFont, ImageOps


COLORS = ("#e83949", "#ff991c", "#239e62")
_previews: dict[str, tuple[float, bytes]] = {}
_lock = Lock()
TTL_SECONDS = 900
MAX_PREVIEWS = 16
PREVIEW_HEADER_HEIGHT = 54


def create_preview(content, detections, open_image, inspected_at):
    with open_image(BytesIO(content)) as original:
        frame = ImageOps.exif_transpose(original).convert("RGB")
    width, height = frame.size
    frame.thumbnail((1600, 1600 - PREVIEW_HEADER_HEIGHT))
    sx, sy = frame.width / width, frame.height / height
    draw = ImageDraw.Draw(frame)
    font = ImageFont.load_default(size=max(13, frame.width // 85))
    labels = []
    for detection in detections:
        color = COLORS[detection["class_id"]]
        x1, y1, x2, y2 = detection["bbox_xyxy"]
        x, y = x1 * sx, y1 * sy
        draw.rectangle((x, y, x2 * sx, y2 * sy), outline=color, width=3)
        label = f"{detection['class_name']} {detection['confidence']:.0%}"
        label_width = draw.textlength(label, font=font) + 8
        label_height = font.size + 8
        lx = max(0, min(x, frame.width - label_width))
        ly = max(0, min(y - label_height, frame.height - label_height))
        labels.append((lx, ly, label_width, label_height, color, label))
    for lx, ly, label_width, label_height, color, label in labels:
        draw.rectangle((lx, ly, lx + label_width, ly + label_height), fill=color)
        draw.text((lx + 4, ly + 2), label, fill="black", font=font)
    header_font = ImageFont.load_default(size=23)
    stamp = f"Inspection time  {inspected_at:%Y-%m-%d %H:%M:%S}  UTC+08"
    canvas_width = max(frame.width, int(header_font.getlength(stamp)) + 28)
    canvas = Image.new("RGB", (canvas_width, frame.height + PREVIEW_HEADER_HEIGHT), "#14202b")
    canvas.paste(frame, ((canvas_width - frame.width) // 2, PREVIEW_HEADER_HEIGHT))
    ImageDraw.Draw(canvas).text((14, PREVIEW_HEADER_HEIGHT // 2), stamp, font=header_font,
                                fill="white", anchor="lm")
    output = BytesIO()
    canvas.save(output, format="JPEG", quality=88)
    key = token_urlsafe(24)
    with _lock:
        now = monotonic()
        for expired in [k for k, (until, _) in _previews.items() if until <= now]:
            del _previews[expired]
        if len(_previews) >= MAX_PREVIEWS:
            del _previews[next(iter(_previews))]
        _previews[key] = (now + TTL_SECONDS, output.getvalue())
    return f"/images/previews/{key}.jpg"


def read_preview(key: str) -> bytes | None:
    with _lock:
        item = _previews.get(key)
        if item is None:
            return None
        until, content = item
        if until <= monotonic():
            del _previews[key]
            return None
        return content
