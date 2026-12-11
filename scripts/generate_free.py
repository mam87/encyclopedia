#!/usr/bin/env python3
"""FREE article generator: GitHub Models (no API key, no cost) + Wikipedia as the source text.

Runs inside GitHub Actions with `permissions: models: read`; it authenticates with the
workflow's own GITHUB_TOKEN, so nothing has to be bought or stored.

Accuracy rails (stricter than "trust the model"):
  * the script itself fetches the Wikipedia articles (English + Arabic when available);
  * the model is told to write ONLY from that fetched text;
  * `sources` are set by the script to the pages it actually fetched — the model cannot add any;
  * duplicate detection (id, title similarity), length and structure checks, then validate.py.

The free tier is rate limited: the script spaces its calls and stops cleanly at the first
HTTP 429, committing whatever was already written.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from common import ARTICLES, DATA, ID_RE, RELIABILITY, ROOT, load_articles, load_categories, norm  # noqa: E402

AMMAN = timezone(timedelta(hours=3))
TODAY = datetime.now(AMMAN).date().isoformat()
LOG = DATA / "generation-log.json"
API = "https://models.github.ai/inference/chat/completions"
CATALOG = "https://models.github.ai/catalog/models"
PREFERRED = ["openai/gpt-4.1", "openai/gpt-4o", "openai/gpt-4.1-mini", "openai/gpt-4o-mini"]
UA = "LivingEncyclopediaBot/1.0 (https://github.com/mam87/encyclopedia)"


class RateLimited(Exception):
    pass


def log(m: str) -> None:
    print(m, flush=True)


def http_json(url: str, data: dict | None = None, headers: dict | None = None, timeout: int = 120):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": UA, **(headers or {})})
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "ignore")
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                raise RuntimeError(f"non-JSON reply (HTTP {r.status}, {r.headers.get('Content-Type')}): {raw[:300]!r}") from None
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise RateLimited(e.read().decode("utf-8", "ignore")[:300]) from None
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:300]}") from None


# ── GitHub Models ──
def pick_model(token: str, wanted: str | None) -> str:
    if wanted:
        return wanted
    try:
        cat = http_json(CATALOG, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        ids = {m.get("id") for m in cat} if isinstance(cat, list) else set()
        for p in PREFERRED:
            if p in ids:
                return p
    except Exception as e:  # noqa: BLE001
        log(f"catalog lookup failed ({e}); using default")
    return PREFERRED[0]


def chat(token: str, model: str, system: str, user: str, max_tokens: int = 4000) -> str:
    for attempt in range(3):
        try:
            res = http_json(API, {"model": model, "temperature": 0.4, "max_tokens": max_tokens,
                                  "messages": [{"role": "system", "content": system},
                                               {"role": "user", "content": user}]},
                            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
            return res["choices"][0]["message"]["content"]
        except RateLimited:
            raise
        except RuntimeError as e:
            log(f"   model call error: {str(e)[:300]}")
            if "HTTP 4" in str(e) and "HTTP 408" not in str(e):
                raise
            time.sleep(15 * (attempt + 1))
    raise RuntimeError("model call failed repeatedly")


# ── Wikipedia ──
def wiki_extract(lang: str, title: str, max_chars: int) -> tuple[str, str] | None:
    q = urllib.parse.urlencode({"action": "query", "prop": "extracts|info", "explaintext": 1, "redirects": 1,
                                "inprop": "url", "titles": title, "format": "json", "formatversion": 2})
    try:
        d = http_json(f"https://{lang}.wikipedia.org/w/api.php?{q}", timeout=40)
    except Exception:  # noqa: BLE001
        return None
    pages = d.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing") or not pages[0].get("extract"):
        return None
    p = pages[0]
    text = re.sub(r"\n{3,}", "\n\n", p["extract"])
    text = re.split(r"\n== (?:See also|References|External links|Notes|Further reading|انظر أيضًا|المراجع|وصلات خارجية|مراجع) ==", text)[0]
    if len(text) < 1500:
        return None
    return p.get("fullurl") or f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(p['title'])}", text[:max_chars]


def ar_title_for(en_title: str) -> str | None:
    q = urllib.parse.urlencode({"action": "query", "prop": "langlinks", "lllang": "ar", "titles": en_title,
                                "redirects": 1, "format": "json", "formatversion": 2})
    try:
        d = http_json(f"https://en.wikipedia.org/w/api.php?{q}", timeout=40)
        ll = d["query"]["pages"][0].get("langlinks") or []
        return ll[0]["title"] if ll else None
    except Exception:  # noqa: BLE001
        return None


# ── pipeline ──
SYSTEM = """أنت محرر في «الموسوعة الحية»، وهي مكتبة معرفية عربية دائمة. تكتب بعربية فصحى سلسة بأسلوب يشبه BBC History.
قواعد صارمة:
- اكتب فقط من النص المرجعي المرفق، ولا تضف أي اسم أو تاريخ أو رقم أو اقتباس غير موجود فيه.
- أعِد الصياغة بأسلوبك ولا تترجم الفقرات حرفياً.
- ميّز بوضوح بين الحقيقة الثابتة والرواية والأسطورة والمسائل المختلف فيها.
- في الموضوعات الدينية: لا تذكر حديثاً إلا إذا ورد في النص المرجعي مع درجته."""

FORMAT = """أعِد الناتج بهذا الشكل بالضبط:
---
title: عنوان عربي جذاب
summary: جملة أو جملتان تلخصان المقال
keywords: [كلمة, كلمة, English term]
reliability: established|mixed|disputed|tradition|legend
---

## مقدمة
...
## السياق التاريخي
...
## التفاصيل
...
## حقائق مهمة
- ...
## معلومة مدهشة
...
## مفاهيم خاطئة شائعة
- ...
## بين الحقيقة والرواية
(اكتب هذا القسم فقط إذا كان في الموضوع خلاف أو رواية)
## لماذا يهمنا هذا؟
...

يجب أن يكون الطول بين 450 و800 كلمة."""


def similar(a, b):
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def plan(token, model, cats, existing, n, only_cat):
    counts = {}
    for a in existing:
        counts[a.get("category")] = counts.get(a.get("category"), 0) + 1
    order = sorted([c for c in cats if not only_cat or c["id"] == only_cat], key=lambda c: counts.get(c["id"], 0))
    tax = "\n".join(f"- {c['id']} ({c['name']}, {counts.get(c['id'], 0)} مقال): " +
                    ", ".join(s["id"] for s in c["subcategories"]) for c in order)
    have = "\n".join(f"- {a.get('title')}" for a in existing[-300:])
    user = f"""اقترح {n * 2} موضوعاً موسوعياً جديداً، لكل منها مقالة مفصلة في ويكيبيديا الإنجليزية. ابدأ بالأقسام التي فيها مقالات أقل، ونوّع بين المناطق والعصور، ومنها الأردن والعالم العربي.
الأقسام وفروعها:
{tax}
لا تكرر هذه الموضوعات الموجودة:
{have}
أعِد JSON فقط، وهو مصفوفة عناصر بالشكل: {{"id":"latin-slug","en_wiki":"English Wikipedia title","category":"...","subcategory":"..."}}"""
    raw = chat(token, model, "You are a careful encyclopedia editor. Reply with JSON only.", user, 3000)
    m = re.search(r"\[.*\]", raw, re.S)
    return json.loads(m.group(0)) if m else []


def build_md(head: dict, body: str, topic: dict, sources: list, existing) -> tuple[str | None, str | None]:
    if not body or "## مفاهيم خاطئة شائعة" not in body:
        return None, "missing required sections"
    words = len(re.findall(r"\S+", body))
    if words < 350:
        return None, f"too short ({words} words)"
    title = str(head.get("title", "")).strip()
    if not title or not head.get("summary"):
        return None, "missing title/summary"
    if any(similar(title, a.get("title")) > 0.82 for a in existing):
        return None, "duplicate title"
    rel = head.get("reliability") if head.get("reliability") in RELIABILITY else "mixed"
    kws = head.get("keywords") if isinstance(head.get("keywords"), list) else [title]
    # related: existing articles in the same category (cheap, deterministic)
    related = [a.id for a in existing if a.get("category") == topic["category"]][-3:]
    meta = {"id": topic["id"], "title": title, "category": topic["category"], "subcategory": topic["subcategory"],
            "keywords": [str(k) for k in kws][:10], "related": related, "published": TODAY, "reviewed": TODAY,
            "reliability": rel, "language": "ar", "summary": str(head["summary"]).strip(), "sources": sources}
    fm = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000)
    return f"---\n{fm}---\n\n{body.strip()}\n", None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=int(os.environ.get("BATCH_SIZE", 8)))
    ap.add_argument("--category", default=os.environ.get("CATEGORY") or None)
    ap.add_argument("--model", default=os.environ.get("MODEL") or None)
    ap.add_argument("--delay", type=int, default=int(os.environ.get("DELAY", 20)))
    args = ap.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        log("GITHUB_TOKEN missing (the workflow needs `permissions: models: read`).")
        return 1
    cats = load_categories()
    cat_ids = {c["id"]: {s["id"] for s in c["subcategories"]} for c in cats}
    existing = load_articles()
    model = pick_model(token, args.model)
    batch = max(1, min(args.batch, 30))
    log(f"Model: {model} · library has {len(existing)} articles · planning {batch} topics")
    created, rejected = [], []
    try:
        topics = plan(token, model, cats, existing, batch, args.category)
    except RateLimited as e:
        log(f"Rate limited before planning finished: {e}")
        return 0
    seen = set()
    for t in topics:
        if len(created) >= batch:
            break
        tid, en = str(t.get("id", "")), str(t.get("en_wiki", ""))
        if not ID_RE.match(tid) or not en or tid in seen or any(a.id == tid for a in existing):
            rejected.append({"id": tid, "reason": "invalid or duplicate id"}); continue
        if t.get("category") not in cat_ids or t.get("subcategory") not in cat_ids[t.get("category")]:
            rejected.append({"id": tid, "reason": "unknown category"}); continue
        seen.add(tid)
        en_page = wiki_extract("en", en, 14000)
        if not en_page:
            rejected.append({"id": tid, "reason": f"no usable Wikipedia article for '{en}'"}); continue
        sources = [{"title": f"Wikipedia — {en}", "url": en_page[0]}]
        ref_text = f"[English Wikipedia: {en}]\n{en_page[1]}"
        ar_t = ar_title_for(en)
        if ar_t:
            ar_page = wiki_extract("ar", ar_t, 6000)
            if ar_page:
                sources.append({"title": f"ويكيبيديا — {ar_t}", "url": ar_page[0]})
                ref_text += f"\n\n[ويكيبيديا العربية: {ar_t}]\n{ar_page[1]}"
        log(f"[{len(created) + 1}/{batch}] {en}")
        try:
            out = chat(token, model, SYSTEM, f"{FORMAT}\n\nالموضوع: {en}\n\nالنص المرجعي:\n{ref_text}", 4000)
        except RateLimited as e:
            log(f"   rate limit reached — stopping cleanly ({e[:120] if isinstance(e, str) else ''})")
            break
        except Exception as e:  # noqa: BLE001
            rejected.append({"id": tid, "reason": f"model error: {e}"[:200]}); continue
        m = re.search(r"^\s*---\s*\n(.*?)\n---\s*\n(.*)$", out.strip().strip("`").removeprefix("markdown"), re.S)
        if not m:
            rejected.append({"id": tid, "reason": "bad output format"}); log("   ✗ bad format"); continue
        try:
            head = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            rejected.append({"id": tid, "reason": "bad yaml"}); log("   ✗ bad yaml"); continue
        md, why = build_md(head, m.group(2), t, sources, existing)
        if why:
            rejected.append({"id": tid, "reason": why}); log(f"   ✗ {why}"); continue
        path = ARTICLES / t["category"] / f"{tid}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(md, encoding="utf-8")
        existing = load_articles()
        created.append(str(path.relative_to(ROOT)))
        log("   ✓ written")
        time.sleep(args.delay)

    res = subprocess.run([sys.executable, "validate.py"], cwd=Path(__file__).parent, capture_output=True, text=True)
    if res.returncode != 0:
        bad = {ln.split(":")[0].replace("ERROR ", "").strip() for ln in res.stdout.splitlines() if ln.startswith("ERROR")}
        for f in list(created):
            if f in bad:
                (ROOT / f).unlink(missing_ok=True); created.remove(f)
                rejected.append({"id": Path(f).stem, "reason": "failed validate.py"})
        if subprocess.run([sys.executable, "validate.py"], cwd=Path(__file__).parent).returncode != 0:
            log("validation still failing; aborting"); return 2

    hist = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    hist.append({"at": datetime.now(AMMAN).isoformat(timespec="seconds"), "engine": "github-models (free)",
                 "model": model, "requested": batch, "created": len(created), "rejected": len(rejected),
                 "rejected_duplicates": sum(1 for r in rejected if "duplicate" in r["reason"]),
                 "est_cost_usd": 0, "files": created, "rejections": rejected})
    LOG.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"\nCreated {len(created)} · rejected {len(rejected)} · cost $0")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            fh.write(f"created={len(created)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
