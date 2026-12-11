"""Shared loaders for the Living Encyclopedia build and validation scripts."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"
ARTICLES = CONTENT / "articles"
DATA = ROOT / "data"

REQUIRED = ["id", "title", "category", "keywords", "published", "reviewed",
            "reliability", "language", "summary", "sources"]

RELIABILITY = {
    "established": ("حقيقة موثقة", "ok"),
    "mixed": ("حقائق ثابتة مع روايات", "mixed"),
    "disputed": ("موضع خلاف بين الباحثين", "warn"),
    "tradition": ("رواية تراثية", "warn"),
    "legend": ("أسطورة", "legend"),
    "unsupported": ("ادعاء غير مثبت", "bad"),
}

FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.S)
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@dataclass
class Article:
    path: Path
    meta: dict
    body: str
    words: int = 0
    related_resolved: list = field(default_factory=list)

    @property
    def id(self) -> str:
        return str(self.meta.get("id", ""))

    def get(self, key, default=None):
        return self.meta.get(key, default)


def _iso(v) -> str:
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    return str(v or "")


def load_categories() -> list[dict]:
    cats = yaml.safe_load((CONTENT / "categories.yml").read_text(encoding="utf-8")) or []
    for c in cats:
        c.setdefault("subcategories", [])
    return cats


def parse_article(path: Path) -> Article:
    text = path.read_text(encoding="utf-8")
    m = FM_RE.match(text)
    if not m:
        raise ValueError(f"{path}: missing YAML front matter")
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"{path}: invalid front matter — quote values that contain ':' ({e})") from None
    for k in ("published", "reviewed"):
        if k in meta:
            meta[k] = _iso(meta[k])
    meta.setdefault("related", [])
    meta.setdefault("subcategory", "")
    meta.setdefault("language", "ar")
    body = m.group(2).strip()
    words = len(re.findall(r"\S+", body))
    return Article(path=path, meta=meta, body=body, words=words)


def load_articles() -> list[Article]:
    return [parse_article(p) for p in sorted(ARTICLES.rglob("*.md"))]


def load_doses() -> list[dict]:
    idx = json.loads((DATA / "index.json").read_text(encoding="utf-8"))
    doses = idx.get("doses", [])
    doses.sort(key=lambda d: d.get("number", 0), reverse=True)
    return doses


def load_dose(entry: dict) -> dict:
    f = entry.get("file") or f"{entry['date']}.json"
    return json.loads((DATA / "doses" / f).read_text(encoding="utf-8"))


_AR_NORM = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ـ": ""})
_DIAC = re.compile(r"[ً-ْٰ]")


def norm(s: str) -> str:
    """Normalise Arabic text for duplicate detection and search."""
    s = _DIAC.sub("", s or "").translate(_AR_NORM).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()
