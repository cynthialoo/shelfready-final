"""Test settings: demo mode and throw-away storage, set before the app is imported."""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="shelfready_test_")
os.environ["MODE"] = "demo"
os.environ["IMAGE_BACKEND"] = "demo"
os.environ["DATA_DIR"] = _tmp
os.environ["CACHE_PATH"] = os.path.join(_tmp, "cache.sqlite")
os.environ["STORE_PATH"] = os.path.join(_tmp, "store.sqlite")
os.environ["MEDIA_DIR"] = os.path.join(_tmp, "media")
os.environ["CUSTOM_PROFILE_DIR"] = os.path.join(_tmp, "custom_profiles")
os.environ["REFERENCE_DIR"] = os.path.join(_tmp, "processed")
