#!/usr/bin/env python3
"""Generate a batch of new, researched library articles with the Claude API.

Runs ONLY inside GitHub Actions (or a trusted machine). The API key is read from the
ANTHROPIC_API_KEY environment variable, which the workflow fills from GitHub Secrets.
It is never written to disk, logged, or shipped to the website.

Safety rails:
  * every article is researched with the server-side web_search tool;
  * every URL in an article's `sources` must be one of the URLs that web_search actually
    returned for that article — anything else is stripped, and an article left with
    fewer than 2 verified sources is rejected;
  * duplicate detection by id/slug, normalised title and fuzzy similarity, before AND after writing;
  * length and front-matter checks, then the full validate.py run; failing new files are removed.

Usage:  python generate.py --batch 20 [--category history] [--model claude-sonnet-5-5]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from common import ARTICLES, DATA, ID_RE, RELIABILITY, ROOT, load_articles, load_categories, norm  # noqa: E402

AMMAN = timezone(timedelta(hours=3))
TODAY = datetime.now(AMMAN).date().isoformat()
LOG = DATA / "generation-log.json"

EDITORIAL = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

SYSTEM = f"""أنت محرر وباحث في «الموسوعة الحية»، وهي مكتبة معرفية عربية دائمة. تكتب مقالات موسوعية موثقة بالعربية الفصحى.
التزم بقواعد التحرير التالية التزاماً كاملاً:

{EDITORIAL}

قواعد إضافية لهذه المهمة:
- ابحث بأداة web_search قبل الكتابة. ولا تذكر في `sources` إلا روابط ظهرت فعلاً في نتائج بحثك، وانسخها حرفياً.
- يجب أن يضم المقال قسماً بعنوان «## مفاهيم خاطئة شائعة»، فإن لم يوجد في الموضوع خطأ شائع واضح فاذكر ذلك صراحة.
- يجب أن يضم كل مقال، قبل «## لماذا يهمنا هذا؟»، قسماً بعنوان «## أسئلة لفتح الحوار»: جملة افتتاح، ثم خمسة أسئلة من السهل إلى العميق، ثم رأيان متقابلان للنقاش. وفي الموضوعات الدينية والمآسي تكون الأسئلة للتأمل والفهم باحترام، ولا يوضع نص ديني ثابت موضع «رأي مقابل رأي».
- أعِد ملف Markdown واحداً كاملاً فقط، يبدأ بالسطر --- وفيه الواجهة الأمامية (front matter) ثم النص. لا تكتب أي شيء قبله أو بعده.
"""


def log(msg: str) -> None:
    print(msg, flush=True)


def similar(a: str, b: str) -> float:
    return SequenceMatcher(None, norm(a), norm(b)).ratio()


def text_of(blocks) -> str:
    return "".join(getattr(b, "text", "") for b in blocks if getattr(b, "type", "") == "text")


def call(client, **kw):
    """messages.create with retries and pause_turn continuation; returns (content_blocks, usage_totals)."""
    msgs = list(kw.pop("messages"))
    content, usage = [], {"in": 0, "out": 0, "searches": 0}
    for _ in range(6):
        for attempt in range(5):
            try:
                r = client.messages.create(messages=msgs, **kw)
                break
            except Exception as e:  # noqa: BLE001
                status = getattr(e, "status_code", None)
                msg = getattr(e, "message", "") or str(e)
                if status in (400, 401, 403, 404):   # bad request / auth / billing / model: retrying won't help
                    log(f"   API error {status}: {msg[:400]}")
                    raise SystemExit(f"Stopping: the API refused the request ({status}). See the message above.")
                wait = 10 * (attempt + 1)          # rate limits / overload: back off
                log(f"   API error ({type(e).__name__} {status or ''}); retrying in {wait}s")
                time.sleep(wait)
        else:
            raise RuntimeError("API failed repeatedly")
        content.extend(r.content)
        usage["in"] += r.usage.input_tokens
        usage["out"] += r.usage.output_tokens
        stu = getattr(r.usage, "server_tool_use", None)
        if stu is not None:
            usage["searches"] += getattr(stu, "web_search_requests", 0) or 0
        if r.stop_reason != "pause_turn":
            return content, usage
        msgs = msgs + [{"role": "assistant", "content": r.content}]
    return content, usage


def search_urls(blocks) -> set[str]:
    urls = set()
    for b in blocks:
        if getattr(b, "type", "") == "web_search_tool_result" and isinstance(getattr(b, "content", None), list):
            for item in b.content:
                u = getattr(item, "url", None)
                if u:
                    urls.add(u.rstrip("/"))
        for c in getattr(b, "citations", None) or []:
            u = getattr(c, "url", None)
            if u:
                urls.add(u.rstrip("/"))
    return urls


def plan_topics(client, model, cats, existing, n, only_cat):
    """Ask for 2n candidate topics, then drop anything that duplicates the library."""
    counts = {c["id"]: 0 for c in cats}
    for a in existing:
        counts[a.get("category")] = counts.get(a.get("category"), 0) + 1
    tax = "\n".join(f"- {c['id']} ({c['name']}) [{counts.get(c['id'], 0)} مقال]: " +
                    ", ".join(f"{s['id']}={s['name']}" for s in c["subcategories"])
                    for c in cats if not only_cat or c["id"] == only_cat)
    titles = [a.get("title") for a in existing]
    sample = "\n".join(f"- {t}" for t in titles[-400:])
    prompt = f"""اقترح {n * 2} موضوعاً جديداً لمقالات موسوعية عربية. يجب أن تكون الموضوعات قابلة للتحقق من مصادر موثوقة، ومتنوعة في المناطق والعصور، وأن تبدأ بالأقسام التي فيها مقالات قليلة.
الأقسام وفروعها:
{tax}

هذه موضوعات موجودة فلا تكررها ولا تقترب منها:
{sample}

أعِد JSON فقط، وهو مصفوفة عناصر بالشكل: {{"id": "slug-latin-dashes", "title": "عنوان عربي", "category": "...", "subcategory": "...", "angle": "زاوية المقال في جملة"}}"""
    blocks, usage = call(client, model=model, max_tokens=8000, messages=[{"role": "user", "content": prompt}])
    raw = text_of(blocks)
    m = re.search(r"\[.*\]", raw, re.S)
    cands = json.loads(m.group(0)) if m else []
    cat_ids = {c["id"]: {s["id"] for s in c["subcategories"]} for c in cats}
    have_ids = {a.id for a in existing}
    chosen, rejected = [], []
    for t in cands:
        tid, title = str(t.get("id", "")).strip(), str(t.get("title", "")).strip()
        why = None
        if not ID_RE.match(tid) or not title:
            why = "invalid id/title"
        elif tid in have_ids or any(tid == c["id"] for c in chosen):
            why = "duplicate id"
        elif t.get("category") not in cat_ids or t.get("subcategory") not in cat_ids.get(t.get("category"), set()):
            why = "unknown category"
        elif any(similar(title, x) > 0.8 for x in titles + [c["title"] for c in chosen]):
            why = "duplicate title"
        if why:
            rejected.append({"id": tid, "title": title, "reason": why})
        else:
            chosen.append(t)
        if len(chosen) >= n:
            break
    return chosen, rejected, usage


def write_article(client, model, topic, existing_ids, max_searches):
    user = f"""اكتب مقالاً موسوعياً كاملاً بالعربية عن: «{topic['title']}».
الزاوية: {topic.get('angle', '')}
القيم الإلزامية في الواجهة الأمامية: id: {topic['id']} · category: {topic['category']} · subcategory: {topic['subcategory']} · published: {TODAY} · reviewed: {TODAY} · language: ar
في حقل related استعمل فقط معرّفات من هذه القائمة (اختر حتى 4 معرّفات وثيقة الصلة بالموضوع، أو اترك الحقل فارغاً): {', '.join(sorted(existing_ids)[-300:])}
الطول المطلوب بين 500 و900 كلمة. وابحث قبل الكتابة."""
    blocks, usage = call(client, model=model, max_tokens=8000, system=SYSTEM,
                         tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": max_searches}],
                         messages=[{"role": "user", "content": user}])
    return text_of(blocks).strip(), search_urls(blocks), usage


def check_and_fix(md: str, topic, found_urls: set[str], cats, existing):
    m = re.search(r"^---\s*\n(.*?)\n---\s*\n(.*)$", md.strip().strip("`").removeprefix("markdown").strip(), re.S)
    if not m:
        return None, "no front matter"
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return None, "bad yaml"
    body = m.group(2).strip()
    meta.update({"id": topic["id"], "category": topic["category"], "subcategory": topic["subcategory"],
                 "published": TODAY, "reviewed": TODAY, "language": "ar"})
    if meta.get("reliability") not in RELIABILITY:
        meta["reliability"] = "mixed"
    good = [s for s in (meta.get("sources") or [])
            if isinstance(s, dict) and str(s.get("url", "")).rstrip("/") in found_urls and s.get("title")]
    dropped = len(meta.get("sources") or []) - len(good)
    if len(good) < 2:
        return None, f"only {len(good)} verified sources ({dropped} unverified dropped)"
    meta["sources"] = good
    ids = {a.id for a in existing}
    meta["related"] = [r for r in (meta.get("related") or []) if r in ids][:6]
    if not isinstance(meta.get("keywords"), list) or not meta.get("summary") or not meta.get("title"):
        return None, "missing title/summary/keywords"
    words = len(re.findall(r"\S+", body))
    if words < 350:
        return None, f"too short ({words} words)"
    if any(similar(meta["title"], a.get("title")) > 0.85 for a in existing):
        return None, "duplicate title (post-write)"
    order = ["id", "title", "category", "subcategory", "keywords", "related", "published", "reviewed",
             "reliability", "language", "summary", "sources"]
    fm = yaml.safe_dump({k: meta[k] for k in order if k in meta}, allow_unicode=True, sort_keys=False, width=1000)
    return f"---\n{fm}---\n\n{body}\n", None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=int(os.environ.get("BATCH_SIZE", 10)))
    ap.add_argument("--category", default=os.environ.get("CATEGORY", "") or None)
    ap.add_argument("--model", default=os.environ.get("MODEL", "claude-sonnet-5-5"))
    ap.add_argument("--max-searches", type=int, default=int(os.environ.get("MAX_SEARCHES", 5)))
    args = ap.parse_args()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        log("ANTHROPIC_API_KEY is not set (add it under Settings → Secrets and variables → Actions). Nothing generated.")
        return 1
    import anthropic  # imported late so validate/build never need it

    client = anthropic.Anthropic()
    cats = load_categories()
    existing = load_articles()
    batch = max(1, min(args.batch, 100))
    log(f"Planning {batch} topics with {args.model} (library has {len(existing)} articles)…")
    topics, rej_plan, u0 = plan_topics(client, args.model, cats, existing, batch, args.category)
    totals = {"in": u0["in"], "out": u0["out"], "searches": u0["searches"]}
    created, rejected = [], list(rej_plan)

    for i, t in enumerate(topics, 1):
        log(f"[{i}/{len(topics)}] {t['title']}")
        try:
            md, urls, u = write_article(client, args.model, t, {a.id for a in existing}, args.max_searches)
        except Exception as e:  # noqa: BLE001
            rejected.append({"id": t["id"], "title": t["title"], "reason": f"api: {e}"[:200]})
            continue
        for k in totals:
            totals[k] += u[k]
        fixed, why = check_and_fix(md, t, urls, cats, existing)
        if why:
            log(f"   ✗ rejected: {why}")
            rejected.append({"id": t["id"], "title": t["title"], "reason": why})
            continue
        path = ARTICLES / t["category"] / f"{t['id']}.md"
        if path.exists():
            rejected.append({"id": t["id"], "title": t["title"], "reason": "file exists"})
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(fixed, encoding="utf-8")
        existing = load_articles()
        created.append(str(path.relative_to(ROOT)))
        log("   ✓ written")

    # final gate: full validation; remove any NEW file that breaks it
    res = subprocess.run([sys.executable, "validate.py"], cwd=Path(__file__).parent, capture_output=True, text=True)
    if res.returncode != 0:
        bad = {ln.split(":")[0].replace("ERROR ", "").strip() for ln in res.stdout.splitlines() if ln.startswith("ERROR")}
        for f in list(created):
            if f in bad:
                (ROOT / f).unlink(missing_ok=True)
                created.remove(f)
                rejected.append({"id": Path(f).stem, "title": "", "reason": "failed validate.py"})
        res = subprocess.run([sys.executable, "validate.py"], cwd=Path(__file__).parent, capture_output=True, text=True)
        if res.returncode != 0:
            log(res.stdout)
            log("Validation still failing; aborting without committing.")
            return 2

    # cost estimate (USD) — see platform.claude.com pricing; web search is $10 / 1,000 searches
    price = {"claude-sonnet-5-5": (2, 10), "claude-opus-5-5": (4, 20), "claude-haiku-5-5": (0.1, 0.5)}.get(args.model, (2, 10))
    cost = totals["in"] / 1e6 * price[0] + totals["out"] / 1e6 * price[1] + totals["searches"] * 0.01
    entry = {"at": datetime.now(AMMAN).isoformat(timespec="seconds"), "model": args.model,
             "requested": batch, "created": len(created), "rejected": len(rejected),
             "rejected_duplicates": sum(1 for r in rejected if "duplicate" in r["reason"]),
             "rejected_unverified": sum(1 for r in rejected if "verified" in r["reason"]),
             "tokens_in": totals["in"], "tokens_out": totals["out"], "searches": totals["searches"],
             "est_cost_usd": round(cost, 2), "files": created, "rejections": rejected}
    hist = json.loads(LOG.read_text(encoding="utf-8")) if LOG.exists() else []
    hist.append(entry)
    LOG.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"\nCreated {len(created)} · rejected {len(rejected)} · searches {totals['searches']} · est. ${cost:.2f}")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as fh:
            fh.write(f"created={len(created)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
