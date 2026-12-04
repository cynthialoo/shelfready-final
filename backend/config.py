"""All settings come from environment variables, so local runs and Docker share the same code."""
import os


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


MODE = os.getenv("MODE", "demo")                      # demo | local
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")

# Models (all served by Ollama in local mode)
VISION_MODEL = os.getenv("VISION_MODEL", "qwen2.5vl:7b")      # fact card extraction from photos
VISION_MAX_SIDE = int(os.getenv("VISION_MAX_SIDE", "1024"))      # photos are downscaled to this before the model
TEXT_MODEL = os.getenv("TEXT_MODEL", "qwen2.5:7b")            # copy generation and repair
JUDGE_MODEL = os.getenv("JUDGE_MODEL", "llama3.1:8b")         # grounding judge; differs from the generator
JUDGE_MODELS = _list("JUDGE_MODELS", "")                      # optional majority vote, e.g. llama3.1:8b,mistral:7b,gemma3:4b
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")    # embeddings for similarity
# AI shopper simulation: development models are used while tuning; the held-out model only in the final test
SHOPPER_DEV_MODELS = _list("SHOPPER_DEV_MODELS", "llama3.1:8b,gemma3:4b")
SHOPPER_HOLDOUT_MODEL = os.getenv("SHOPPER_HOLDOUT_MODEL", "mistral:7b")
SHOPPER_SHUFFLES = int(os.getenv("SHOPPER_SHUFFLES", "3"))
SHOPPER_CANDIDATES = int(os.getenv("SHOPPER_CANDIDATES", "10"))
UNIQUENESS_COMPETITORS = int(os.getenv("UNIQUENESS_COMPETITORS", "20"))
# Quick estimate in the web page (the full run stays in eval/exp_shopper.py)
QUICK_SHOPPER_QUESTIONS = int(os.getenv("QUICK_SHOPPER_QUESTIONS", "2"))
QUICK_SHOPPER_MODELS = int(os.getenv("QUICK_SHOPPER_MODELS", "1"))
QUICK_SHOPPER_SHUFFLES = int(os.getenv("QUICK_SHOPPER_SHUFFLES", "2"))

# Repair loop: first generation + at most this many repair attempts
MAX_REPAIRS = int(os.getenv("MAX_REPAIRS", "3"))
WORDS_PER_FACT = int(os.getenv("WORDS_PER_FACT", "20"))   # honest words one confirmed fact can carry (word minimums)
MAX_FORMAT_RETRIES = int(os.getenv("MAX_FORMAT_RETRIES", "2"))
# Upper limit on tokens per model answer. Without it a model can keep writing JSON for minutes (seen in a
# local test: 22,000 tokens in 10 minutes); a cut-off answer is invalid JSON and counts as a format retry.
MAX_OUTPUT_TOKENS = int(os.getenv("MAX_OUTPUT_TOKENS", "2048"))
JUDGE_EXAMPLES = os.environ.get("JUDGE_EXAMPLES", "paired")   # E4 paired examples in the judge prompt ("base": without)
USE_LLM_JUDGE = os.getenv("USE_LLM_JUDGE", "1") == "1"
JUDGE_PENALTY_CAP = int(os.getenv("JUDGE_PENALTY_CAP", "10"))   # judge findings are "please review": at most this many points per listing

# Images. IMAGE_BACKEND=diffusers runs Stable Diffusion locally (Apple Silicon: DEVICE=mps).
# Run the backend natively on the Mac for this; Docker on a Mac cannot use the GPU.
IMAGE_BACKEND = os.getenv("IMAGE_BACKEND", "demo")            # demo | diffusers
DEVICE = os.getenv("DEVICE", "mps")                           # mps | cuda | cpu
SD_MODEL = os.getenv("SD_MODEL", "stable-diffusion-v1-5/stable-diffusion-v1-5")
SD_INPAINT_MODEL = os.getenv("SD_INPAINT_MODEL", "stable-diffusion-v1-5/stable-diffusion-inpainting")
CONTROLNET_MODEL = os.getenv("CONTROLNET_MODEL", "lllyasviel/control_v11p_sd15_canny")
SCENE_STEPS = int(os.getenv("SCENE_STEPS", "25"))
SCENE_SIZE = int(os.getenv("SCENE_SIZE", "512"))
SCENE_KEEP_DILATE = int(os.getenv("SCENE_KEEP_DILATE", "1"))   # px the product mask grows before inpainting; 9 left a grey halo (Mac test 11-21)
SEGMENTER = os.getenv("SEGMENTER", "auto")                    # auto | rembg | threshold
FIDELITY_BACKEND = os.getenv("FIDELITY_BACKEND", "auto")      # auto | dinov2 | clip | proxy
DINO_MODEL = os.getenv("DINO_MODEL", "facebook/dinov2-small")
CLIP_MODEL = os.getenv("CLIP_MODEL", "openai/clip-vit-base-patch32")
OCR_BACKEND = os.getenv("OCR_BACKEND", "auto")                # auto | easyocr | tesseract | none

# Storage
DATA_DIR = os.getenv("DATA_DIR", "data")
CACHE_PATH = os.getenv("CACHE_PATH", f"{DATA_DIR}/cache.sqlite")
STORE_PATH = os.getenv("STORE_PATH", f"{DATA_DIR}/store.sqlite")
MEDIA_DIR = os.getenv("MEDIA_DIR", f"{DATA_DIR}/media")
REFERENCE_DIR = os.getenv("REFERENCE_DIR", f"{DATA_DIR}/processed")
DEMO_REFERENCE_DIR = os.getenv(
    "DEMO_REFERENCE_DIR", os.path.join(os.path.dirname(__file__), "demo_data", "reference"))
CUSTOM_PROFILE_DIR = os.getenv("CUSTOM_PROFILE_DIR", f"{DATA_DIR}/custom_profiles")
