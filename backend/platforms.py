"""Platform rule profiles: loaded from backend/profiles/*.yaml and validated with Pydantic."""
import re
from datetime import date
from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import config

PROFILE_DIR = Path(__file__).parent / "profiles"


class FieldRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str                       # field name used in code, e.g. title
    label: str                     # name shown on the web page, e.g. Title
    required: bool = False
    min_chars: Optional[int] = None
    max_chars: Optional[int] = None
    count: Optional[int] = None    # count means this is a list field, e.g. 5 bullet points
    max_chars_each: Optional[int] = None
    max_bytes: Optional[int] = None
    level: Literal["hard", "soft"] = "hard"
    note: Optional[str] = None
    source: Optional[str] = None
    verified_at: Optional[date] = None
    kind: Optional[Literal["text", "list"]] = None
    target_count: Optional[int] = Field(default=None, gt=0)
    min_count: Optional[int] = Field(default=None, ge=0)
    max_count: Optional[int] = Field(default=None, gt=0)
    min_chars_each: Optional[int] = Field(default=None, ge=0)
    min_words: Optional[int] = Field(default=None, ge=0)
    required_level: Literal["hard", "soft"] = "hard"
    rule_levels: dict[Literal["count", "min_count", "max_count", "min_chars_each",
                              "max_chars_each", "min_chars", "max_chars", "min_words",
                              "max_bytes", "duplicate_items", "no_lists", "one_paragraph",
                              "no_urls", "banned_word", "placeholder", "word_repeats", "repeated_keywords",
                              "all_caps", "banned_chars", "emoji", "year", "ranking_claim"],
                      Literal["hard", "soft"]] = Field(default_factory=dict)
    # Context rules (W2-01B). They use the brand/model from the fact card to avoid false positives.
    max_word_repeats: Optional[int] = Field(default=None, gt=0)   # Amazon: a word at most twice (function words exempt)
    no_repeated_keywords: bool = False      # Walmart: a content word or keyword once (brand words exempt)
    no_all_caps: bool = False               # mostly upper-case words (acronyms, brand and model exempt)
    banned_chars: str = ""                  # characters not allowed unless part of the brand name
    no_emoji: bool = False
    check_years: bool = False               # four-digit years (not sizes such as "2000 ml", not model numbers)
    ranking_claims: bool = False            # "#1", "number one", "best-selling" style ranking claims
    duplicate_items: bool = False
    no_lists: bool = False
    one_paragraph: bool = False
    no_urls: bool = False
    banned_phrases: list[str] = Field(default_factory=list)
    placeholder_values: list[str] = Field(default_factory=list)
    source_status: Literal["verified", "project", "pending"] = "pending"

    @property
    def is_list(self) -> bool:
        return self.kind == "list" or (self.kind is None and self.count is not None)

    @property
    def generation_count(self) -> int:
        return self.target_count or self.count or self.min_count or 5

    def severity(self, rule: str) -> str:
        return self.required_level if rule == "required" else self.rule_levels.get(rule, self.level)

    @model_validator(mode="after")
    def validate_limits(self):
        for name in ("min_chars", "max_chars", "count", "max_chars_each", "max_bytes"):
            value = getattr(self, name)
            if value is not None and value <= 0:
                raise ValueError(f"{name} must be positive")
        for low, high in (("min_count", "max_count"), ("min_chars", "max_chars"),
                          ("min_chars_each", "max_chars_each")):
            a, b = getattr(self, low), getattr(self, high)
            if a is not None and b is not None and a > b:
                raise ValueError(f"{low} cannot exceed {high}")
        if not self.is_list and any(getattr(self, k) is not None for k in
                                   ("count", "target_count", "min_count", "max_count", "min_chars_each", "max_chars_each")):
            raise ValueError("List limits require kind: list (or legacy count)")
        if self.is_list:
            target = self.generation_count
            if (self.min_count is not None and target < self.min_count) or (self.max_count is not None and target > self.max_count):
                raise ValueError("Generation count must be inside the allowed range")
        return self


class MainImageRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    background: Optional[str] = None
    min_fill_ratio: Optional[float] = None
    max_fill_ratio: Optional[float] = None
    target_fill_ratio: Optional[float] = None       # what ShelfReady aims for when composing
    min_long_edge: Optional[int] = None
    min_width: Optional[int] = None
    min_height: Optional[int] = None
    output_size: Optional[int] = None              # long edge of the composed main image
    aspect_ratio: Optional[str] = None             # e.g. "1:1"
    max_file_mb: Optional[float] = None
    allow_text: bool = False
    recommended_images: Optional[int] = None       # a recommendation (soft), not a hard minimum
    source: Optional[str] = None
    verified_at: Optional[date] = None


class PlatformProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    custom: bool = False
    fields: list[FieldRule]
    banned_words: list[str] = []
    main_image: MainImageRule
    tone: str = ""
    version: str = "week1"

    def facts_recommended(self) -> Optional[int]:
        """About how many confirmed facts the longest word minimum of this platform needs (one fact carries about
        WORDS_PER_FACT honest words; Walmart's 150-word description -> 8). None when no field has a word minimum."""
        need = [f.min_words for f in self.fields if f.min_words and not f.is_list]
        return -(-max(need) // max(1, config.WORDS_PER_FACT)) if need else None

    def summary(self) -> dict:
        """Short summary for the platform cards on the web page."""
        title = next((f for f in self.fields if f.key == "title"), None)
        hints = []
        if title and title.max_chars:
            hints.append(f"Title up to {title.max_chars} characters")
        if self.main_image.background == "#FFFFFF":
            hints.append("Pure white main image")
        if self.main_image.aspect_ratio:
            hints.append(f"Main image {self.main_image.aspect_ratio}")
        return {
            "id": self.id,
            "name": self.name,
            "custom": self.custom,
            "version": self.version,
            "hints": hints,
            "facts_recommended": self.facts_recommended(),
            "fields": [f.model_dump(mode="json") for f in self.fields],
            "main_image": self.main_image.model_dump(mode="json"),
            "banned_words": self.banned_words,
            "tone": self.tone,
        }


def load_profiles(folder: Path = PROFILE_DIR) -> dict[str, PlatformProfile]:
    """Built-in profiles. Only this folder is read as platform profiles; other rule files
    (for example claims lists) live elsewhere so they are never mistaken for a platform."""
    profiles = {}
    for path in sorted(folder.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        profile = PlatformProfile(**data)   # a malformed profile fails loudly at startup
        profiles[profile.id] = profile
    return profiles


ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


def custom_dir() -> Path:
    d = Path(config.CUSTOM_PROFILE_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d


def load_custom_profiles() -> dict[str, PlatformProfile]:
    """Seller-defined platforms saved from the web form (same format as the built-in YAML)."""
    out = {}
    for path in sorted(custom_dir().glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
            p = PlatformProfile(**data)
            out[p.id] = p
        except Exception:      # a broken saved profile must not stop the app; it is reported by /platforms/custom
            continue
    return out


def save_custom_profile(profile: PlatformProfile) -> Path:
    if not ID_RE.match(profile.id):
        raise ValueError("Platform id: lowercase letters, digits and _, starting with a letter")
    path = custom_dir() / f"{profile.id}.yaml"
    data = profile.model_dump(mode="json", exclude_none=True)
    data["custom"] = True
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return path


def delete_custom_profile(profile_id: str) -> bool:
    path = custom_dir() / f"{profile_id}.yaml"
    if path.exists():
        path.unlink()
        return True
    return False
