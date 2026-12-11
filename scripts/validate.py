#!/usr/bin/env python3
"""Validate every article, the category tree and the daily feed.

Exits non-zero on any error so GitHub Actions blocks a broken deploy.
Run with --check-links to also test that every source URL answers (slow, network).
"""
from __future__ import annotations

import json
import sys
import urllib.request
from difflib import SequenceMatcher

from common import (ARTICLES, DATA, ID_RE, RELIABILITY, REQUIRED, load_articles,
                    load_categories, load_dose, load_doses, norm)

errors: list[str] = []
warnings: list[str] = []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def main(check_links: bool = False) -> int:
    cats = load_categories()
    cat_ids = {c["id"]: {s["id"] for s in c["subcategories"]} for c in cats}
    if len(cat_ids) != len(cats):
        err("categories.yml: duplicate category id")

    arts = load_articles()
    ids: dict[str, str] = {}
    titles: list[tuple[str, str]] = []

    for a in arts:
        rel = a.path.relative_to(ARTICLES.parent.parent)
        for k in REQUIRED:
            if a.get(k) in (None, "", []):
                err(f"{rel}: missing required field '{k}'")
        aid = a.id
        if aid and not ID_RE.match(aid):
            err(f"{rel}: id '{aid}' must be lowercase-latin-with-dashes")
        if aid and a.path.stem != aid:
            err(f"{rel}: file name must equal id ('{aid}.md')")
        if aid in ids:
            err(f"{rel}: duplicate id '{aid}' (also in {ids[aid]})")
        ids[aid] = str(rel)

        cat = a.get("category")
        if cat not in cat_ids:
            err(f"{rel}: unknown category '{cat}' — add it to content/categories.yml")
        elif a.get("subcategory") and a.get("subcategory") not in cat_ids[cat]:
            err(f"{rel}: unknown subcategory '{a.get('subcategory')}' for '{cat}'")
        if a.path.parent.name != cat:
            err(f"{rel}: article must live in content/articles/{cat}/")

        if a.get("reliability") not in RELIABILITY:
            err(f"{rel}: reliability must be one of {sorted(RELIABILITY)}")

        srcs = a.get("sources") or []
        for s in srcs:
            if not isinstance(s, dict) or not s.get("title") or not str(s.get("url", "")).startswith("http"):
                err(f"{rel}: every source needs a title and an http(s) url")
        if not isinstance(a.get("keywords"), list):
            err(f"{rel}: keywords must be a list")
        if "## مفاهيم خاطئة شائعة" not in a.body:
            warn(f"{rel}: no '## مفاهيم خاطئة شائعة' section")
        if a.words < 250:
            warn(f"{rel}: only {a.words} words — articles should be substantial")
        if a.get("reviewed", "") < a.get("published", ""):
            err(f"{rel}: reviewed date is before published date")
        titles.append((norm(a.get("title", "")), str(rel)))

    # related links must resolve
    for a in arts:
        for r in a.get("related") or []:
            if r not in ids:
                err(f"{ids[a.id]}: related article '{r}' does not exist")
            if r == a.id:
                err(f"{ids[a.id]}: article lists itself as related")

    # near-duplicate titles
    for i in range(len(titles)):
        for j in range(i + 1, len(titles)):
            if SequenceMatcher(None, titles[i][0], titles[j][0]).ratio() > 0.85:
                err(f"possible duplicate articles: {titles[i][1]} ↔ {titles[j][1]}")

    # daily feed
    try:
        doses = load_doses()
    except Exception as e:  # noqa: BLE001
        err(f"data/index.json: {e}")
        doses = []
    nums = [d.get("number") for d in doses]
    if len(nums) != len(set(nums)):
        err("data/index.json: duplicate dose numbers")
    for d in doses:
        try:
            dose = load_dose(d)
        except Exception as e:  # noqa: BLE001
            err(f"dose {d.get('id') or d.get('date')}: {e}")
            continue
        for s in dose.get("sections", []):
            art = s.get("article")
            if art and art not in ids:
                err(f"dose #{dose.get('number')}: section links to missing article '{art}'")
            if s.get("type") == "quiz":
                if not (0 <= int(s.get("answer", -1)) < len(s.get("options", []))):
                    err(f"dose #{dose.get('number')}: quiz answer index out of range")
    json.loads((DATA / "topics.json").read_text(encoding="utf-8"))

    if check_links:
        seen = set()
        for a in arts:
            for s in a.get("sources") or []:
                u = s.get("url")
                if u in seen:
                    continue
                seen.add(u)
                try:
                    req = urllib.request.Request(u, method="HEAD", headers={"User-Agent": "Mozilla/5.0 encyclopedia-link-check"})
                    with urllib.request.urlopen(req, timeout=20) as r:
                        if r.status >= 400:
                            warn(f"{ids[a.id]}: {u} → HTTP {r.status}")
                except Exception as e:  # noqa: BLE001
                    code = getattr(e, "code", None)
                    if code in (403, 405, 429):  # many sites block HEAD/bots; not a broken link
                        continue
                    warn(f"{ids[a.id]}: {u} → {e}")

    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    print(f"\n{len(arts)} articles · {len(cats)} categories · {len(doses)} doses · "
          f"{len(errors)} errors · {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(check_links="--check-links" in sys.argv))
