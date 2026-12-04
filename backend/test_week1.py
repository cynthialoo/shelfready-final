"""Week 1 automated tests. Run: python -m pytest backend/test_week1.py -q"""
import os

os.environ["MODE"] = "demo"
os.environ["CACHE_PATH"] = "/tmp/shelfready_test_cache.sqlite"

from fastapi.testclient import TestClient  # noqa: E402

from backend.checks import check_compliance  # noqa: E402
from backend.facts import parse_specs  # noqa: E402
from backend.generate import join_phrases, trim_to_limit  # noqa: E402
from backend.main import PROFILES, app  # noqa: E402

client = TestClient(app)


def test_profiles_loaded():
    assert set(PROFILES) == {"amazon", "walmart", "custom_shop"}
    assert PROFILES["amazon"].fields[0].max_chars == 75


def test_parse_specs():
    s = parse_specs("Tumbler, 4 x 4 x 12 in, weighs 1.2 lb")
    assert s == {"dimensions": "4 x 4 x 12 in", "weight": "1.2 lb"}
    assert parse_specs("500 ml bottle, 300 g") == {"capacity": "500 ml", "weight": "300 g"}
    assert parse_specs("20 oz mug, 300 g") == {"weight": "300 g", "capacity": "20 oz"}
    assert parse_specs("a nice mug") == {}


def test_title_never_exceeds_limit():
    phrases = ["DemoBrand Insulated Tumbler", "40 oz", "Sage Green", "Stainless Steel", "Leak-resistant lid with straw"]
    assert len(join_phrases(phrases, 75)) <= 75
    assert len(trim_to_limit("word " * 100, 60)) <= 60


def test_checker_finds_planted_errors():
    bad = {"title": "x" * 80, "item_highlights": "", "bullets": ["a"], "description": "Best seller with free shipping"}
    result = check_compliance(bad, PROFILES["amazon"])
    rules = {i["rule"] for i in result["issues"]}
    assert {"max_chars", "count", "banned_word"} <= rules
    # Item Highlights is now optional pending evidence of a universal requirement.
    assert "required" in {i["rule"] for i in check_compliance({}, PROFILES["amazon"])["issues"]}
    assert result["status"] == "red" and result["score"] < 100


def test_full_flow_demo_mode():
    assert client.get("/health").json()["mode"] == "demo"
    assert len(client.get("/platforms").json()) == 3

    r = client.post("/products", data={"description": "20 oz mug, 300 g", "brand": "Acme", "model": "M-1"})
    assert r.status_code == 200
    body = r.json()
    pid = body["product_id"]
    core = lambda f: {k: f[k] for k in ("value", "source", "confirmed")}
    assert core(body["facts"]["brand"]) == {"value": "Acme", "source": "seller", "confirmed": True}
    assert core(body["facts"]["weight"]) == {"value": "300 g", "source": "seller", "confirmed": False}
    assert body["facts"]["capacity"]["value"] == "20 oz"

    r = client.post("/listing", json={"product_id": pid, "platforms": ["amazon", "walmart", "custom_shop"]})
    assert r.status_code == 200
    out = r.json()
    assert len(out["amazon"]["fields"]["title"]) <= 75
    assert "Acme" in out["amazon"]["fields"]["title"]
    assert len(out["amazon"]["fields"]["bullets"]) == 5
    for platform_id, platform in out.items():
        hard = [i["rule"] for i in platform["check"]["issues"] if i["level"] == "hard"]
        # Demo does not pad missing facts to pass the new real word-count check.
        assert hard == (["min_words"] if platform_id == "walmart" else [])

    assert "===== Amazon =====" in client.get(f"/export/{pid}").text
    assert client.post("/listing", json={"product_id": "nope", "platforms": ["amazon"]}).status_code == 404


def test_origin_field_reaches_the_model_prompt():
    from backend.facts import FactCard
    from backend.generate import facts_as_text

    r = client.post("/products", data={"description": "20 oz mug", "brand": "Acme"})
    pid, facts = r.json()["product_id"], r.json()["facts"]
    assert facts["origin"]["value"] is None          # seller field: empty until the seller fills it in
    facts["origin"] = {"value": "USA", "source": "seller", "confirmed": True, "note": None}
    assert client.put(f"/products/{pid}/facts", json=facts).status_code == 200
    assert "- Made in: USA" in facts_as_text(FactCard(**facts))


def test_regenerate_skips_the_cache(monkeypatch):
    import asyncio
    import json as _json
    import uuid

    from backend import llm

    calls = []

    class FakeResponse:
        def __init__(self, n):
            self.n = n

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": _json.dumps({"version": self.n})}}

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            pass

        async def post(self, url, json):
            calls.append(json["options"])
            return FakeResponse(len(calls))

    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeClient)
    prompt = f"regen-test-{uuid.uuid4()}"     # a fresh prompt, so earlier test runs cannot have cached it
    ask = lambda force=False: asyncio.run(llm.chat_json("m", "sys", prompt, {"type": "object"}, force=force))

    first = ask()
    assert ask() == first                      # normal call: answered from the cache, no new model call
    new = ask(force=True)                      # Regenerate: calls the model again
    assert new != first and len(calls) == 2
    assert "seed" in calls[1] and calls[1]["temperature"] >= 0.8
    assert ask() == new                        # the new version replaced the old cache entry


def test_listing_accepts_regenerate_flag():
    pid = client.post("/products", data={"brand": "Acme"}).json()["product_id"]
    r = client.post("/listing", json={"product_id": pid, "platforms": ["walmart"], "regenerate": True})
    assert r.status_code == 200 and list(r.json()) == ["walmart"]


def test_photos_are_downscaled_to_jpeg_for_the_vision_model():
    import io
    from PIL import Image
    from backend import config
    from backend.facts import for_vision
    buf = io.BytesIO()
    Image.new("RGBA", (3000, 2000), (200, 10, 10, 255)).save(buf, "PNG")
    out = for_vision([buf.getvalue(), b"not an image"])
    img = Image.open(io.BytesIO(out[0]))
    assert img.format == "JPEG" and max(img.size) == config.VISION_MAX_SIDE and out[1] == b"not an image"
