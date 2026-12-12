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

from common import (ARTICLES, DATA, DOI_RE, ID_RE, LAB_CLASS, LAB_DATA, LAB_EVIDENCE, LAB_REQUIRED,
                    LAB_SECTIONS, LAB_SOURCE_TYPES, LABNEWS, PMID_RE, RELIABILITY, REQUIRED, load_articles,
                    load_categories, load_dose, load_doses, load_labnews, load_specialties, norm)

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

    labs = validate_labnews()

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
    print(f"\n{len(arts)} articles · {len(cats)} categories · {len(doses)} doses · {len(labs)} lab news · "
          f"{len(errors)} errors · {len(warnings)} warnings")
    return 1 if errors else 0


def validate_labnews() -> list:
    """Checks for content/labnews/: required fields, enums, identifiers, sections, duplicates."""
    import re as _re
    specs = load_specialties()
    spec_ids = {s["id"] for s in specs}
    if len(spec_ids) != len(specs):
        err("labnews/specialties.yml: duplicate specialty id")
    labs = load_labnews()
    seen_id, seen_url, seen_doi, seen_pmid, titles = {}, {}, {}, {}, []
    date_re = _re.compile(r"^\d{4}-\d{2}-\d{2}$")
    for a in labs:
        rel = a.path.relative_to(LABNEWS.parent.parent)
        for k in LAB_REQUIRED:
            if a.get(k) in (None, "", []):
                err(f"{rel}: missing required field '{k}'")
        aid = a.id
        if aid and not ID_RE.match(aid):
            err(f"{rel}: id '{aid}' must be lowercase-latin-with-dashes")
        if aid and a.path.stem != aid:
            err(f"{rel}: file name must equal id ('{aid}.md')")
        if aid in seen_id:
            err(f"{rel}: duplicate id '{aid}' (also in {seen_id[aid]})")
        seen_id[aid] = str(rel)
        for k in ("published", "added", "verified"):
            if a.get(k) and not date_re.match(str(a.get(k))):
                err(f"{rel}: {k} must be YYYY-MM-DD")
        if str(a.get("published", "")) > str(a.get("verified", "")):
            err(f"{rel}: verified date is before the publication date")
        if a.get("published") and a.path.parent.name != str(a.get("published"))[:4]:
            err(f"{rel}: lab news must live in content/labnews/<publication year>/")
        if a.get("specialty") not in spec_ids:
            err(f"{rel}: unknown specialty '{a.get('specialty')}'")
        for s in a.get("specialties") or []:
            if s not in spec_ids:
                err(f"{rel}: unknown extra specialty '{s}'")
        if a.get("classification") not in LAB_CLASS:
            err(f"{rel}: classification must be one of {sorted(LAB_CLASS)}")
        if a.get("evidence") not in LAB_EVIDENCE:
            err(f"{rel}: evidence must be one of {sorted(LAB_EVIDENCE)}")
        if a.get("source_type") not in LAB_SOURCE_TYPES:
            err(f"{rel}: source_type must be one of {sorted(LAB_SOURCE_TYPES)}")
        cls = a.get("classification")
        if cls == "company-announcement" and a.get("source_type") not in ("manufacturer", "news-outlet"):
            warn(f"{rel}: company-announcement whose source is neither the manufacturer nor a news outlet republishing it")
        if cls in ("peer-reviewed-study", "review") and not (a.get("doi") or a.get("pmid")):
            err(f"{rel}: peer-reviewed items need a DOI or PMID taken from the source")
        url = str(a.get("source_url", ""))
        if not url.startswith("https://"):
            err(f"{rel}: source_url must be https")
        doi, pmid = a.get("doi"), a.get("pmid")
        if doi and not DOI_RE.match(doi):
            err(f"{rel}: malformed DOI '{doi}'")
        if pmid and not PMID_RE.match(pmid):
            err(f"{rel}: malformed PMID '{pmid}'")
        for key, val, bucket in (("source_url", url.rstrip("/").lower(), seen_url),
                                 ("DOI", (doi or "").lower(), seen_doi), ("PMID", pmid or "", seen_pmid)):
            if val:
                if val in bucket:
                    err(f"{rel}: duplicate {key} (also in {bucket[val]})")
                bucket[val] = str(rel)
        for h in LAB_SECTIONS:
            if f"## {h}" not in a.body:
                err(f"{rel}: missing section '## {h}'")
        if a.words < 220:
            warn(f"{rel}: only {a.words} words")
        titles.append((norm(str(a.get("title_en", ""))), str(rel)))
    for i in range(len(titles)):
        for j in range(i + 1, len(titles)):
            if titles[i][0] and SequenceMatcher(None, titles[i][0], titles[j][0]).ratio() > 0.9:
                err(f"possible duplicate lab news: {titles[i][1]} <-> {titles[j][1]}")
    for f in ("queue.json", "runs.json", "state.json"):
        p = LAB_DATA / f
        if p.exists():
            json.loads(p.read_text(encoding="utf-8"))
    return labs


if __name__ == "__main__":
    sys.exit(main(check_links="--check-links" in sys.argv))
