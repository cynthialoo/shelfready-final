"""Scene (lifestyle) images. Three methods, so the evaluation can compare them (proposal section 8):

  img2img      Stable Diffusion img2img over the whole composed image (baseline 1: the product is redrawn)
  controlnet   ControlNet (canny edges of the product) generates the whole image (baseline 2)
  paste        ours: ControlNet + SD inpainting generates ONLY the background around the product mask,
               then the original product pixels are pasted back, with a contact shadow

Backends:
  IMAGE_BACKEND=diffusers  real models via Hugging Face diffusers (run natively on the Mac: DEVICE=mps;
                           Docker on a Mac has no GPU). Weights download on first use (~4-6 GB).
  IMAGE_BACKEND=demo       no model: a procedural placeholder background so the pipeline, job handling,
                           storage and fidelity checks can be shown. Labelled as a placeholder everywhere;
                           never report demo images as generated results.
"""
import hashlib
import random
import threading
from typing import Optional

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from . import config
from .facts import FactCard, usable_facts
from .images import bbox, load_image, segment
from .llm import LLMError, chat_json

METHODS = ["paste", "controlnet", "img2img"]
NEGATIVE = "text, watermark, logo, extra objects in front of the product, blurry, distorted, low quality"
_PIPES: dict = {}
_PIPE_LOCK = threading.Lock()


# ---------- prompt ----------

SCENE_SCHEMA = {"type": "object", "properties": {"prompts": {"type": "array", "items": {"type": "string"}}},
                "required": ["prompts"]}


async def scene_prompts(card: FactCard, n: int = 3) -> list[str]:
    """Background descriptions from the confirmed facts and target audience. They describe only the setting."""
    f = usable_facts(card)
    where = f.get("use_scenarios", "")
    if config.MODE == "demo":
        base = [s.strip() for s in where.split(",") if s.strip()] or ["kitchen counter", "office desk", "outdoor table"]
        return [f"a softly lit {b.lower()}, natural light, shallow depth of field, product photography" for b in base][:n]
    user = (f"Product: {f.get('product_name', f.get('category', 'product'))}\nUse scenarios: {where or '(not given)'}\n"
            f"Audience: {f.get('target_audience', '(not given)')}\n"
            f"Write {n} short Stable Diffusion prompts describing ONLY the background setting and lighting for a "
            "product photo (no people, no text, no other products in front). Each under 25 words.")
    try:
        raw = await chat_json(config.TEXT_MODEL, "You write concise image prompts.", user, SCENE_SCHEMA, seed=11)
        prompts = [p for p in raw.get("prompts", []) if p.strip()][:n]
    except LLMError:
        prompts = []
    return prompts or [f"a bright {where or 'home'} setting, natural light, product photography"] * n


# ---------- composition shared by all methods ----------

def compose_for_scene(product_img: Image.Image, mask: Image.Image, size: int, height_share: float = 0.58):
    """Place the product bottom-centre on a neutral canvas. Returns (canvas, full-size mask, box)."""
    box = bbox(mask)
    if box is None:
        raise ValueError("No product found in the photo.")
    prod, m = product_img.crop(box), mask.crop(box)
    scale = min(size * height_share / prod.height, size * 0.6 / prod.width)
    new = (max(1, int(prod.width * scale)), max(1, int(prod.height * scale)))
    prod, m = prod.resize(new, Image.LANCZOS), m.resize(new, Image.LANCZOS)
    x, y = (size - new[0]) // 2, int(size * 0.92) - new[1]
    canvas = Image.new("RGB", (size, size), (200, 200, 200))
    canvas.paste(prod, (x, y), m)
    full_mask = Image.new("L", (size, size), 0)
    full_mask.paste(m, (x, y))
    return canvas, full_mask, (x, y, x + new[0], y + new[1])


def add_shadow(bg: Image.Image, mask: Image.Image, strength: float = 0.35) -> Image.Image:
    """Soft contact shadow under the product, so the pasted product sits on the surface."""
    w, h = bg.size
    box = bbox(mask)
    if box is None:
        return bg
    x0, y0, x1, y1 = box
    shadow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shadow).ellipse([x0 + (x1 - x0) * 0.05, y1 - (y1 - y0) * 0.04,
                                    x1 - (x1 - x0) * 0.05, y1 + (y1 - y0) * 0.05], fill=int(255 * strength))
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(4, (x1 - x0) // 12)))
    dark = Image.new("RGB", (w, h), (0, 0, 0))
    return Image.composite(dark, bg, shadow)


def paste_back(background: Image.Image, canvas: Image.Image, mask: Image.Image) -> Image.Image:
    """Original product pixels over the generated background (1px feather only at the edge)."""
    soft = mask.filter(ImageFilter.GaussianBlur(0.8))
    return Image.composite(canvas, add_shadow(background, mask), soft)


def canny_like(img: Image.Image) -> Image.Image:
    """Edge map for ControlNet without OpenCV."""
    e = ImageOps.grayscale(img).filter(ImageFilter.FIND_EDGES)
    e = e.point(lambda v: 255 if v > 30 else 0)
    return Image.merge("RGB", (e, e, e))


# ---------- demo backend ----------

def _demo_background(prompt: str, size: int, seed: int) -> Image.Image:
    rnd = random.Random(int(hashlib.md5(f"{prompt}{seed}".encode()).hexdigest()[:8], 16))
    top = np.array([rnd.randint(150, 235) for _ in range(3)], dtype=float)
    floor = np.array([rnd.randint(90, 190) for _ in range(3)], dtype=float)
    y = np.linspace(0, 1, size)[:, None, None]
    horizon = 0.7
    wall = top * (1 - 0.25 * y)
    ground = floor * (0.9 + 0.1 * (y - horizon) / (1 - horizon))
    arr = np.where(y < horizon, wall, ground) * np.ones((1, size, 1))
    x = np.linspace(-1, 1, size)[None, :, None]
    arr = arr * (1 - 0.18 * (x ** 2 + (y - 0.4) ** 2))
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    for _ in range(3):   # a few blurred shapes as "background objects"
        cx, cy, r = rnd.randint(0, size), rnd.randint(0, int(size * 0.6)), rnd.randint(size // 12, size // 5)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(rnd.randint(120, 240) for _ in range(3)))
    return img.filter(ImageFilter.GaussianBlur(size // 40))


def _demo_generate(method: str, canvas: Image.Image, mask: Image.Image, prompt: str, seed: int) -> Image.Image:
    size = canvas.size[0]
    bg = _demo_background(prompt, size, seed)
    if method == "paste":
        return paste_back(bg, canvas, mask)
    # Baselines redraw the product. The placeholder imitates that with colour drift and loss of detail,
    # so the fidelity checks have something to measure; it is not what a diffusion model would do.
    rnd = random.Random(seed)
    drifted = canvas.filter(ImageFilter.GaussianBlur(2 if method == "img2img" else 3))
    shift = np.array([rnd.randint(-25, 25) for _ in range(3)])
    drifted = Image.fromarray(np.clip(np.asarray(drifted).astype(int) + shift, 0, 255).astype(np.uint8))
    if method == "controlnet":
        drifted = ImageOps.posterize(drifted, 3)
    soft = mask.filter(ImageFilter.GaussianBlur(4))
    return Image.composite(drifted, bg, soft)


# ---------- diffusers backend ----------

def _torch_dtype():
    import torch  # type: ignore
    return torch.float16 if config.DEVICE in ("cuda", "mps") else torch.float32


def _pipe(kind: str):
    with _PIPE_LOCK:
        if kind in _PIPES:
            return _PIPES[kind]
        from diffusers import (ControlNetModel, StableDiffusionControlNetInpaintPipeline,  # type: ignore
                               StableDiffusionControlNetPipeline, StableDiffusionImg2ImgPipeline)
        dtype = _torch_dtype()
        import torch  # type: ignore
        half = {"variant": "fp16"} if dtype == torch.float16 else {}   # fp16 weights: half the download

        def load(cls, name, **kw):
            try:
                return cls.from_pretrained(name, torch_dtype=dtype, **half, **kw)
            except (OSError, ValueError):     # no fp16 files in that repository
                return cls.from_pretrained(name, torch_dtype=dtype, **kw)
        if kind == "img2img":
            p = load(StableDiffusionImg2ImgPipeline, config.SD_MODEL, safety_checker=None)
        else:
            cn = load(ControlNetModel, config.CONTROLNET_MODEL)
            if kind == "controlnet":
                p = load(StableDiffusionControlNetPipeline, config.SD_MODEL, controlnet=cn, safety_checker=None)
            else:
                p = load(StableDiffusionControlNetInpaintPipeline, config.SD_INPAINT_MODEL, controlnet=cn,
                         safety_checker=None)
        p = p.to(config.DEVICE)
        if config.DEVICE == "mps":
            p.enable_attention_slicing()
        _PIPES[kind] = p
        return p


def _diffusers_generate(method: str, canvas: Image.Image, mask: Image.Image, prompt: str, seed: int) -> Image.Image:
    import torch  # type: ignore
    gen = torch.Generator(device="cpu").manual_seed(seed)
    common = dict(prompt=f"{prompt}, professional product photography", negative_prompt=NEGATIVE,
                  num_inference_steps=config.SCENE_STEPS, generator=gen)
    if method == "img2img":
        return _pipe("img2img")(image=canvas, strength=0.6, guidance_scale=7.5, **common).images[0]
    control = canny_like(canvas)
    if method == "controlnet":
        return _pipe("controlnet")(image=control, controlnet_conditioning_scale=1.0, **common).images[0]
    # ours: inpaint the background only (white = repaint). Dilate the product mask slightly so the model does
    # not paint over the product edge; the original pixels are pasted back afterwards anyway.
    # The ring between the product and the dilated mask is not repainted, so a wide dilation leaves a grey halo
    # of the canvas around the product (seen on the first Mac test, 2026-11-21).
    keep = mask.filter(ImageFilter.MaxFilter(config.SCENE_KEEP_DILATE)) if config.SCENE_KEEP_DILATE > 1 else mask
    repaint = ImageChops.invert(keep)
    bg = _pipe("paste")(image=canvas, mask_image=repaint, control_image=control,
                        controlnet_conditioning_scale=0.8, **common).images[0]
    return paste_back(bg.resize(canvas.size), canvas, mask)


# ---------- entry point ----------

def generate_scene(photo: bytes, method: str, prompt: str, seed: int = 0,
                   size: Optional[int] = None) -> tuple[Image.Image, dict]:
    if method not in METHODS:
        raise ValueError(f"Unknown method {method}; choose one of {METHODS}")
    size = size or config.SCENE_SIZE
    img = load_image(photo)
    m, segmenter = segment(img)
    canvas, mask, box = compose_for_scene(img, m, size)
    backend = config.IMAGE_BACKEND
    if backend == "diffusers":
        out = _diffusers_generate(method, canvas, mask, prompt, seed)
    else:
        out = _demo_generate(method, canvas, mask, prompt, seed)
    meta = {"method": method, "prompt": prompt, "seed": seed, "backend": backend, "size": size,
            "segmenter": segmenter, "product_box": list(box),
            "models": ({"img2img": config.SD_MODEL, "controlnet": f"{config.SD_MODEL} + {config.CONTROLNET_MODEL}",
                        "paste": f"{config.SD_INPAINT_MODEL} + {config.CONTROLNET_MODEL}"}[method]
                       if backend == "diffusers" else "none (demo placeholder background)"),
            "placeholder": backend != "diffusers"}
    return out, {**meta, "_canvas": canvas, "_mask": mask}
