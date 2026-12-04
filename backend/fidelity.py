"""Fidelity check: is the product in a generated image still the seller's product?

Compares the product region of the generated image with the same region of the reference composition
(original pixels at the same position and scale), using the product mask:
  - feature similarity: DINOv2 or CLIP image embeddings (local mode, transformers installed);
    otherwise a labelled pixel proxy (colour-histogram correlation + structural similarity)
  - colour difference: mean CIEDE2000 (ΔE00) over product pixels
  - text: OCR words on the product (packaging/logo). No text on the original -> "not applicable"
    (not counted as a pass); no OCR installed -> "not checked".
Note for the paste-back method: product pixels are copied back, so these scores are high by construction.
They do not show that the edges, shadow, perspective or scene look right; that needs human review.
"""
import difflib
from typing import Optional

import numpy as np
from PIL import Image

from . import config
from .images import detect_text

THRESHOLDS = {"dinov2": 0.80, "clip": 0.85, "proxy": 0.85, "delta_e": 5.0, "ocr": 0.8}
_MODELS: dict = {}


# ---------- colour ----------

def _srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[:, 1] - 16, 500 * (f[:, 0] - f[:, 1]), 200 * (f[:, 1] - f[:, 2])], axis=1)


def delta_e2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    L1, a1, b1 = lab1.T
    L2, a2, b2 = lab2.T
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cb = (C1 + C2) / 2
    G = 0.5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    dLp, dCp = L2 - L1, C2p - C1p
    dh = h2p - h1p
    dh = np.where(np.abs(dh) > 180, dh - 360 * np.sign(dh), dh)
    dh = np.where(C1p * C2p == 0, 0, dh)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lbp, Cbp = (L1 + L2) / 2, (C1p + C2p) / 2
    hsum = h1p + h2p
    hbp = np.where(C1p * C2p == 0, hsum, np.where(np.abs(h1p - h2p) > 180,
                                                  np.where(hsum < 360, (hsum + 360) / 2, (hsum - 360) / 2), hsum / 2))
    T = (1 - 0.17 * np.cos(np.radians(hbp - 30)) + 0.24 * np.cos(np.radians(2 * hbp))
         + 0.32 * np.cos(np.radians(3 * hbp + 6)) - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    dtheta = 30 * np.exp(-(((hbp - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25 ** 7))
    Sl = 1 + 0.015 * (Lbp - 50) ** 2 / np.sqrt(20 + (Lbp - 50) ** 2)
    Sc, Sh = 1 + 0.045 * Cbp, 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dtheta)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


# ---------- similarity ----------

def _ssim(a: np.ndarray, b: np.ndarray) -> float:
    a, b = a.astype(float), b.astype(float)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    ma, mb = a.mean(), b.mean()
    va, vb = a.var(), b.var()
    cov = ((a - ma) * (b - mb)).mean()
    return float(((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma ** 2 + mb ** 2 + c1) * (va + vb + c2)))


def _hist_corr(p1: np.ndarray, p2: np.ndarray) -> float:
    h1, _ = np.histogramdd(p1, bins=(8, 8, 8), range=[(0, 256)] * 3)
    h2, _ = np.histogramdd(p2, bins=(8, 8, 8), range=[(0, 256)] * 3)
    h1, h2 = h1.ravel() - h1.mean(), h2.ravel() - h2.mean()
    d = np.linalg.norm(h1) * np.linalg.norm(h2)
    return float(h1 @ h2 / d) if d else 0.0


def _embed_model(name: str):
    if name in _MODELS:
        return _MODELS[name]
    import torch  # type: ignore  # noqa: F401
    if name == "dinov2":
        from transformers import AutoImageProcessor, AutoModel  # type: ignore
        m = (AutoImageProcessor.from_pretrained(config.DINO_MODEL), AutoModel.from_pretrained(config.DINO_MODEL).eval())
    else:
        from transformers import CLIPModel, CLIPProcessor  # type: ignore
        m = (CLIPProcessor.from_pretrained(config.CLIP_MODEL), CLIPModel.from_pretrained(config.CLIP_MODEL).eval())
    _MODELS[name] = m
    return m


def _embed(name: str, img: Image.Image) -> np.ndarray:
    import torch  # type: ignore
    proc, model = _embed_model(name)
    with torch.no_grad():
        inputs = proc(images=img, return_tensors="pt")
        if name == "dinov2":
            vec = model(**inputs).last_hidden_state[:, 0]
        else:
            vec = model.get_image_features(**inputs)
    return vec[0].numpy()


def _backend() -> str:
    want = config.FIDELITY_BACKEND
    if want == "proxy" or config.MODE == "demo":
        return "proxy"
    try:
        import torch  # type: ignore  # noqa: F401
        import transformers  # type: ignore  # noqa: F401
    except ImportError:
        return "proxy"
    return "clip" if want == "clip" else "dinov2"


def compare(reference: Image.Image, generated: Image.Image, mask: Image.Image) -> dict:
    """reference and generated: same size; mask: product pixels (L)."""
    if generated.size != reference.size:
        generated = generated.resize(reference.size, Image.LANCZOS)
    box = mask.point(lambda v: 255 if v > 127 else 0).getbbox()
    if box is None:
        return {"passed": False, "error": "empty product mask"}
    ref, gen, m = reference.crop(box), generated.crop(box), mask.crop(box)
    ma = np.asarray(m) > 127
    ra, ga = np.asarray(ref.convert("RGB")).astype(float), np.asarray(gen.convert("RGB")).astype(float)
    pr, pg = ra[ma], ga[ma]
    de = float(delta_e2000(_srgb_to_lab(pr), _srgb_to_lab(pg)).mean())

    backend = _backend()
    gray = Image.new("RGB", ref.size, (128, 128, 128))
    ref_m, gen_m = Image.composite(ref, gray, m), Image.composite(gen, gray, m)
    if backend == "proxy":
        sim = 0.5 * max(0.0, _hist_corr(pr, pg)) + 0.5 * max(0.0, _ssim(np.asarray(ref_m.convert("L")),
                                                                      np.asarray(gen_m.convert("L"))))
    else:
        a, b = _embed(backend, ref_m), _embed(backend, gen_m)
        sim = float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))

    ocr_ref, ocr_gen = detect_text(ref_m), detect_text(gen_m)
    if ocr_ref is None:
        ocr = {"status": "not checked (no OCR installed)", "score": None}
    elif not ocr_ref:
        ocr = {"status": "not applicable (no text on the product)", "score": None}
    else:
        s = difflib.SequenceMatcher(None, " ".join(ocr_ref).lower(), " ".join(ocr_gen or []).lower()).ratio()
        ocr = {"status": "checked", "score": round(s, 3), "reference": ocr_ref, "generated": ocr_gen}

    checks = {
        "similarity": {"backend": backend, "score": round(sim, 4), "threshold": THRESHOLDS[backend],
                       "passed": sim >= THRESHOLDS[backend]},
        "delta_e": {"score": round(de, 3), "threshold": THRESHOLDS["delta_e"], "passed": de <= THRESHOLDS["delta_e"]},
        "ocr": {**ocr, "threshold": THRESHOLDS["ocr"],
                "passed": None if ocr["score"] is None else ocr["score"] >= THRESHOLDS["ocr"]},
    }
    passed = checks["similarity"]["passed"] and checks["delta_e"]["passed"] and checks["ocr"]["passed"] is not False
    return {"passed": bool(passed), "checks": checks, "region": list(box),
            "note": None if backend != "proxy" else "Pixel proxy (no DINOv2/CLIP in this mode); thresholds are provisional."}


def fidelity_issues(result: dict, method: Optional[str] = None) -> list[dict]:
    issues = []
    c = result.get("checks", {})
    if c and not c["similarity"]["passed"]:
        issues.append({"field": "scene_image", "level": "hard", "rule": "fidelity_similarity", "category": "image",
                       "message": f"Product looks different from the original (similarity {c['similarity']['score']} "
                                  f"< {c['similarity']['threshold']}, {c['similarity']['backend']})"})
    if c and not c["delta_e"]["passed"]:
        issues.append({"field": "scene_image", "level": "hard", "rule": "fidelity_color", "category": "image",
                       "message": f"Product colour changed (ΔE00 {c['delta_e']['score']} > {c['delta_e']['threshold']})"})
    if c and c["ocr"]["passed"] is False:
        issues.append({"field": "scene_image", "level": "hard", "rule": "fidelity_text", "category": "image",
                       "message": f"Packaging/logo text changed (OCR match {c['ocr']['score']})"})
    if method == "paste":
        issues.append({"field": "scene_image", "level": "soft", "rule": "human_review", "category": "image",
                       "message": "Product pixels are pasted back, so the scores above are high by construction. "
                                  "Check edges, shadow and whether the scene makes sense."})
    return issues
