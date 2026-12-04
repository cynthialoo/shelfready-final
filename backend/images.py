"""Main images: segment the product, place it on the platform's background at the platform's fill ratio and
size, and check the result. No generative model is used for main images, so product pixels are not changed.

Segmentation: rembg (U^2-Net) when installed (local mode, see requirements-local.txt); otherwise a
background-colour flood fill that works for studio photos on a plain background. The method used is
recorded with every image.
"""
import io
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import config
from .platforms import MainImageRule


def load_image(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    return img.convert("RGB")


def to_bytes(img: Image.Image, fmt: str = "PNG", quality: int = 92) -> bytes:
    buf = io.BytesIO()
    if fmt.upper() == "JPEG":
        img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)
    else:
        img.save(buf, fmt)
    return buf.getvalue()


def hex_to_rgb(color: Optional[str]) -> tuple[int, int, int]:
    c = (color or "#FFFFFF").lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


# ---------- segmentation ----------

def _rembg_mask(img: Image.Image) -> Optional[Image.Image]:
    try:
        from rembg import remove  # type: ignore
    except Exception:
        return None
    out = remove(img)
    return out.split()[-1].point(lambda v: 255 if v > 127 else 0)


def _threshold_mask(img: Image.Image) -> Image.Image:
    """Background = pixels similar to the border colour that are connected to the border."""
    small = img.copy()
    small.thumbnail((640, 640))
    a = np.asarray(small).astype(float)
    border = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    bg = np.median(border, axis=0)
    dist = np.sqrt(((a - bg) ** 2).sum(axis=2))
    thr = max(18.0, float(np.percentile(np.sqrt(((border - bg) ** 2).sum(axis=1)), 95)) * 1.5)
    cand = Image.fromarray(np.where(dist <= thr, 255, 0).astype(np.uint8)).copy()   # writable copy for floodfill
    h, w = a.shape[:2]
    seeds = [(x, 0) for x in range(0, w, 8)] + [(x, h - 1) for x in range(0, w, 8)] + \
            [(0, y) for y in range(0, h, 8)] + [(w - 1, y) for y in range(0, h, 8)]
    for s in seeds:
        if cand.getpixel(s) == 255:
            ImageDraw.floodfill(cand, s, 128)
    # Enclosed background (e.g. seen through a mug handle): large background-coloured regions that do not
    # touch the border. Small ones are kept as product (they are usually highlights or labels).
    area = w * h
    for y in range(4, h, 12):
        for x in range(4, w, 12):
            if cand.getpixel((x, y)) == 255:
                ImageDraw.floodfill(cand, (x, y), 77)
                arr = np.asarray(cand)
                region = arr == 77
                keep = 128 if region.sum() > 0.003 * area and dist[region].mean() < thr * 0.6 else 200
                cand = Image.fromarray(np.where(region, keep, arr).astype(np.uint8)).copy()
    fg = np.where(np.asarray(cand) == 128, 0, 255).astype(np.uint8)
    mask = Image.fromarray(fg).filter(ImageFilter.MedianFilter(5))
    return mask.resize(img.size, Image.NEAREST)


def segment(img: Image.Image) -> tuple[Image.Image, str]:
    """Returns (binary mask 'L', method)."""
    if config.SEGMENTER in ("auto", "rembg") and config.MODE != "demo":
        m = _rembg_mask(img)
        if m is not None:
            return m, "rembg"
    return _threshold_mask(img), "threshold"


def bbox(mask: Image.Image) -> Optional[tuple[int, int, int, int]]:
    return mask.point(lambda v: 255 if v > 127 else 0).getbbox()


# ---------- composition ----------

def compose_main(img: Image.Image, mask: Image.Image, rule: MainImageRule) -> tuple[Image.Image, dict]:
    box = bbox(mask)
    if box is None:
        raise ValueError("No product found in the photo (the segmentation mask is empty).")
    product = img.crop(box)
    alpha = mask.crop(box).filter(ImageFilter.GaussianBlur(0.8))
    long_edge = rule.output_size or max(rule.min_long_edge or 0, rule.min_width or 0, 1600)
    if rule.aspect_ratio and rule.aspect_ratio != "1:1":
        w_r, h_r = (float(x) for x in rule.aspect_ratio.split(":"))
        size = (long_edge, int(long_edge * h_r / w_r)) if w_r >= h_r else (int(long_edge * w_r / h_r), long_edge)
    else:
        size = (long_edge, long_edge)
    fill = rule.target_fill_ratio or max(rule.min_fill_ratio or 0.8, 0.8)
    scale = fill * min(size[0] / product.width, size[1] / product.height)
    new = (max(1, round(product.width * scale)), max(1, round(product.height * scale)))
    product = product.resize(new, Image.LANCZOS)
    alpha = alpha.resize(new, Image.LANCZOS)
    canvas = Image.new("RGB", size, hex_to_rgb(rule.background))
    pos = ((size[0] - new[0]) // 2, (size[1] - new[1]) // 2)
    canvas.paste(product, pos, alpha)
    return canvas, {"size": size, "fill_target": fill, "product_box": [pos[0], pos[1], pos[0] + new[0], pos[1] + new[1]],
                    "scale": round(scale, 4)}


def encode_for_rule(img: Image.Image, rule: MainImageRule) -> tuple[bytes, str]:
    """JPEG under the platform's file-size limit."""
    limit = (rule.max_file_mb or 10) * 1024 * 1024
    for q in (92, 88, 82, 75, 65):
        data = to_bytes(img, "JPEG", q)
        if len(data) <= limit:
            return data, "jpg"
    return data, "jpg"


# ---------- checks ----------

def detect_text(img: Image.Image) -> Optional[list[str]]:
    """OCR words, or None when no OCR backend is installed."""
    backend = config.OCR_BACKEND
    if backend in ("auto", "easyocr"):
        try:
            import easyocr  # type: ignore
            reader = _easyocr_reader(easyocr)
            return [r[1] for r in reader.readtext(np.asarray(img)) if r[2] > 0.4]
        except ImportError:
            if backend == "easyocr":
                return None
    if backend in ("auto", "tesseract"):
        try:
            import pytesseract  # type: ignore
            text = pytesseract.image_to_string(img)
            return [w for w in text.split() if len(w) > 1]
        except Exception:
            return None
    return None


_READER = None


def _easyocr_reader(easyocr):
    global _READER
    if _READER is None:
        _READER = easyocr.Reader(["en"], gpu=False, verbose=False)
    return _READER


def check_main_image(data: bytes, rule: MainImageRule, image_count: Optional[int] = None) -> dict:
    img = load_image(data)
    w, h = img.size
    a = np.asarray(img).astype(int)
    bg = np.array(hex_to_rgb(rule.background))
    issues, metrics, scope = [], {"width": w, "height": h, "file_mb": round(len(data) / 1024 / 1024, 2)}, {}

    def add(level, rule_name, message):
        issues.append({"field": "main_image", "level": level, "rule": rule_name, "message": message,
                       "category": "image"})

    long_edge = max(w, h)
    if rule.min_long_edge and long_edge < rule.min_long_edge:
        add("hard", "min_long_edge", f"Longest side is {long_edge}px; at least {rule.min_long_edge}px is required")
    if rule.min_width and w < rule.min_width or rule.min_height and h < rule.min_height:
        add("hard", "min_size", f"Image is {w}x{h}px; at least {rule.min_width}x{rule.min_height}px is required")
    if rule.aspect_ratio:
        rw, rh = (float(x) for x in rule.aspect_ratio.split(":"))
        if abs(w / h - rw / rh) > 0.01:
            add("hard", "aspect_ratio", f"Aspect ratio is {w}:{h}; {rule.aspect_ratio} is required")
    if rule.max_file_mb and len(data) > rule.max_file_mb * 1024 * 1024:
        add("hard", "max_file_mb", f"File is {metrics['file_mb']} MB; at most {rule.max_file_mb} MB")

    if rule.background:
        ring = max(2, int(0.02 * min(w, h)))
        border = np.concatenate([a[:ring].reshape(-1, 3), a[-ring:].reshape(-1, 3),
                                 a[:, :ring].reshape(-1, 3), a[:, -ring:].reshape(-1, 3)])
        exact = float(np.mean(np.all(np.abs(border - bg) <= 2, axis=1)))
        metrics["background_match"] = round(exact, 4)
        if exact < 0.98:
            add("hard", "background", f"Only {exact:.0%} of the border is the required background {rule.background}")
        diff = np.abs(a - bg).max(axis=2) > 12
        ys, xs = np.nonzero(diff)
        if len(xs):
            pw, ph = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
            fill = max(pw / w, ph / h)
            metrics["fill_ratio"] = round(float(fill), 3)
            if rule.min_fill_ratio and fill < rule.min_fill_ratio:
                add("hard", "fill_ratio", f"Product fills {fill:.0%} of the frame; at least {rule.min_fill_ratio:.0%} is required")
            if rule.max_fill_ratio and fill > rule.max_fill_ratio:
                add("soft", "fill_ratio", f"Product fills {fill:.0%} of the frame; at most {rule.max_fill_ratio:.0%}")
            touches = xs.min() == 0 or ys.min() == 0 or xs.max() == w - 1 or ys.max() == h - 1
            if touches:
                add("soft", "cropped", "The product touches the edge of the image; check it is not cut off")
        else:
            add("hard", "empty", "No product found on the background")

    if not rule.allow_text:
        words = detect_text(img)
        if words is None:
            scope["text_in_image"] = "not checked (no OCR installed)"
        else:
            scope["text_in_image"] = "OCR"
            metrics["ocr_words"] = words[:10]
            if words:
                add("soft", "text_in_image", f"Text detected in the main image: {' '.join(words[:6])}. "
                                             "Text, logos and watermarks are not allowed (product packaging text is fine)")
    if rule.recommended_images and image_count is not None and image_count < rule.recommended_images:
        add("soft", "image_count", f"{image_count} image(s); {rule.recommended_images} or more are recommended")
    status = "red" if any(i["level"] == "hard" for i in issues) else "yellow" if issues else "green"
    return {"status": status, "issues": issues, "metrics": metrics, "scope": scope}


def with_image_count(check: dict, rule: MainImageRule, image_count: int) -> dict:
    """The same main-image check with the image-count note brought up to date (scene images added later)."""
    issues = [i for i in check.get("issues", []) if i.get("rule") != "image_count"]
    if rule.recommended_images and image_count < rule.recommended_images:
        issues.append({"field": "main_image", "level": "soft", "rule": "image_count", "category": "image",
                       "message": f"{image_count} image(s); {rule.recommended_images} or more are recommended"})
    status = "red" if any(i["level"] == "hard" for i in issues) else "yellow" if issues else "green"
    return {**check, "issues": issues, "status": status}


def make_main_image(data: bytes, rule: MainImageRule) -> tuple[bytes, str, dict]:
    img = load_image(data)
    mask, method = segment(img)
    canvas, info = compose_main(img, mask, rule)
    out, ext = encode_for_rule(canvas, rule)
    return out, ext, {**info, "segmenter": method}
