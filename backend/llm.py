"""LLM wrapper: every model call goes through this file.

- Uses local Ollama. To switch to a paid API later, only this file changes.
- Asks the model for structured output that follows a JSON schema and returns a Python dict.
- Cache: the same model + prompt + images + sampling settings is answered from the cache.
- Sampling and caching are controlled separately:
    use_cache=False  -> always call the model (the result still replaces the cache entry)
    seed=N           -> reproducible sampling (part of the cache key)
    force=True       -> the Regenerate button: skip the cache, new random seed, higher temperature
- Invalid JSON is retried up to MAX_FORMAT_RETRIES times (new seed; double token limit if the answer was cut off); these format retries are counted separately
  from content repairs (see repair.py) and returned through the optional `stats` dict.
"""
import base64
import hashlib
import json
import random
import sqlite3
from pathlib import Path
from typing import Optional

import httpx

from . import config


class LLMError(RuntimeError):
    pass


class ModelNotInstalled(LLMError):
    """Ollama answered 404: the model has not been pulled. The message tells the user how to fix it."""

    def __init__(self, model: str):
        self.model = model
        super().__init__(f"Model {model} is not installed. Run: ollama pull {model}")


def _ollama_error(e: httpx.HTTPError, model: str, what: str) -> LLMError:
    """Turn an httpx error into a message a seller or teammate can act on."""
    if isinstance(e, httpx.HTTPStatusError) and e.response.status_code == 404:
        return ModelNotInstalled(model)
    if isinstance(e, httpx.HTTPStatusError):
        try:
            detail = e.response.text[:200]
        except Exception:                                  # noqa: BLE001  streamed or closed response
            detail = ""
        return LLMError(f"Ollama returned an error for {what} (model {model}): HTTP {e.response.status_code}"
                        + (f": {detail}" if detail else ""))
    return LLMError(f"Could not reach Ollama at {config.OLLAMA_URL} (model {model}). Is the Ollama app running? ({e})")


def _db() -> sqlite3.Connection:
    Path(config.CACHE_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.CACHE_PATH)
    conn.execute("CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT)")
    return conn


def _cache_get(key: str) -> Optional[dict]:
    with _db() as conn:
        row = conn.execute("SELECT value FROM cache WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def _cache_set(key: str, value) -> None:
    with _db() as conn:
        conn.execute("INSERT OR REPLACE INTO cache VALUES (?, ?)", (key, json.dumps(value, ensure_ascii=False)))


async def chat_json(
    model: str,
    system: str,
    user: str,
    schema: dict,
    images: Optional[list[bytes]] = None,
    temperature: float = 0.2,
    force: bool = False,
    seed: Optional[int] = None,
    use_cache: bool = True,
    stats: Optional[dict] = None,
) -> dict:
    user_msg = {"role": "user", "content": user}
    if images:
        user_msg["images"] = [base64.b64encode(img).decode() for img in images]

    options = {"temperature": temperature}
    if seed is not None:
        options["seed"] = seed
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, user_msg],
        "format": schema,          # Ollama structured output: pass the JSON schema directly
        "stream": False,
        "options": options,
    }

    # The key is computed before any regenerate changes, so a new version replaces the old cache entry
    key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if use_cache and not force:
        cached = _cache_get(key)
        if cached is not None:
            if stats is not None:
                stats["cache_hit"] = True
            return cached
    if force:
        payload["options"] = {"temperature": max(temperature, 0.8), "seed": random.randint(1, 2**31 - 1)}

    # Not part of the cache key, so existing cache entries stay valid
    payload["options"] = {**payload["options"], "num_predict": config.MAX_OUTPUT_TOKENS}

    last_error = None
    for attempt in range(config.MAX_FORMAT_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=600) as client:
                resp = await client.post(f"{config.OLLAMA_URL}/api/chat", json=payload)
                resp.raise_for_status()
        except httpx.HTTPError as e:
            raise _ollama_error(e, model, "chat") from e
        body = resp.json()
        content = body["message"]["content"]
        try:
            data = json.loads(content)
            break
        except json.JSONDecodeError:
            last_error = (f"{content[:120]} ... {content[-120:]} (done_reason={body.get('done_reason')}, "
                          f"{len(content)} chars, attempt {attempt + 1})")
            if stats is not None:
                stats["format_retries"] = stats.get("format_retries", 0) + 1
            # The same seed gives the same broken answer again: vary it (reproducibly) for the retry, and give
            # more room when the answer was cut off by the token limit.
            opts = dict(payload["options"])
            if "seed" in opts:
                opts["seed"] = opts["seed"] + 1000 * (attempt + 1)
            if body.get("done_reason") == "length":
                opts["num_predict"] = opts["num_predict"] * 2
                # a cut-off answer is usually the model repeating itself: discourage that on the retry
                opts["repeat_penalty"] = 1.15
                opts["temperature"] = min(1.0, opts.get("temperature", 0.2) + 0.3)
            payload["options"] = opts
    else:
        raise LLMError(f"The model {model} did not return valid JSON: {last_error}")

    if stats is not None:
        stats["cache_hit"] = False
    _cache_set(key, data)
    return data


async def embed(texts: list[str], model: Optional[str] = None) -> list[list[float]]:
    """Embeddings from Ollama, cached per text."""
    model = model or config.EMBED_MODEL
    out: list[Optional[list[float]]] = []
    missing = []
    for i, t in enumerate(texts):
        key = "embed:" + hashlib.sha256(f"{model}\n{t}".encode()).hexdigest()
        cached = _cache_get(key)
        out.append(cached)
        if cached is None:
            missing.append((i, t, key))
    if missing:
        try:
            async with httpx.AsyncClient(timeout=600) as client:
                resp = await client.post(f"{config.OLLAMA_URL}/api/embed",
                                         json={"model": model, "input": [t for _, t, _ in missing]})
                resp.raise_for_status()
        except httpx.HTTPError as e:
            raise _ollama_error(e, model, "embeddings") from e
        vectors = resp.json()["embeddings"]
        for (i, _, key), vec in zip(missing, vectors):
            _cache_set(key, vec)
            out[i] = vec
    return out  # type: ignore[return-value]
