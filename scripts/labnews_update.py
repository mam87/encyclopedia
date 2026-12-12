#!/usr/bin/env python3
"""Update the «أخبار المختبرات الطبية العالمية» archive (runs in GitHub Actions).

Stage 1 — collect (free, no key): PubMed E-utilities + official RSS feeds → data/lab/queue.json.
          Metadata (title, date, journal, DOI, PMID, link) comes ONLY from these APIs.
Stage 2 — translate (needs ANTHROPIC_API_KEY): for up to --batch queued candidates, the source text
          (PubMed abstract or the page itself) is sent to Claude, which writes the Arabic fields only.
          Identifiers, dates and links are never taken from the model. Each new file must pass
          validate.py, or it is removed. Without a key, stage 2 is skipped and reported as such.

Every run appends an honest report to data/lab/runs.json (read by the site's update button).

Usage: python labnews_update.py --batch 20 --mode latest|backfill
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from common import (LAB_CLASS, LAB_DATA, LAB_EVIDENCE, LABNEWS, load_labnews,  # noqa: E402
                    load_specialties, norm)

AMMAN = timezone(timedelta(hours=3))
TODAY = datetime.now(AMMAN).date().isoformat()
QUEUE, RUNS, STATE = LAB_DATA / "queue.json", LAB_DATA / "runs.json", LAB_DATA / "state.json"
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
UA = {"User-Agent": "encyclopedia-labnews/1.0 (+https://github.com/mam87/encyclopedia)"}


def log(m: str) -> None:
    print(m, flush=True)


def load(p: Path, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ───────────────────────── stage 1: collect ─────────────────────────

def pm_date(s: dict) -> str:
    for k in ("sortpubdate", "epubdate", "pubdate"):
        v = (s.get(k) or "").strip()
        m = re.match(r"(\d{4})[/ -](\d{2}|[A-Za-z]{3})?[/ -]?(\d{1,2})?", v)
        if m:
            y, mo, d = m.group(1), m.group(2) or "01", m.group(3) or "01"
            if not mo.isdigit():
                mo = f"{['jan','feb','mar','apr','may','jun','jul','aug','sep','oct','nov','dec'].index(mo.lower()[:3]) + 1:02d}"
            return f"{y}-{int(mo):02d}-{int(d):02d}"
    return ""


def collect_pubmed(cfg: list, mindate: str, maxdate: str, per_query: int, report: dict) -> list:
    out = []
    for q in cfg:
        try:
            params = {"db": "pubmed", "term": q["query"] + " AND hasabstract", "retmode": "json", "retmax": per_query,
                      "sort": "pub_date", "datetype": "pdat", "mindate": mindate.replace("-", "/"),
                      "maxdate": maxdate.replace("-", "/")}
            ids = json.loads(get(EUTILS + "esearch.fcgi?" + urllib.parse.urlencode(params)))["esearchresult"]["idlist"]
            time.sleep(0.4)
            if not ids:
                report["sources"].append({"source": q["query"][:60], "ok": True, "found": 0})
                continue
            summ = json.loads(get(EUTILS + "esummary.fcgi?" + urllib.parse.urlencode(
                {"db": "pubmed", "id": ",".join(ids), "retmode": "json"})))["result"]
            time.sleep(0.4)
            n = 0
            for pmid in ids:
                s = summ.get(pmid) or {}
                doi = next((x["value"] for x in s.get("articleids", []) if x.get("idtype") == "doi"), "")
                types = s.get("pubtype", [])
                if any(t in types for t in ("Erratum", "Retraction Notice", "Comment", "Editorial", "Letter", "Published Erratum")):
                    continue
                out.append({"kind": "pubmed", "pmid": pmid, "doi": doi, "title_en": html.unescape(re.sub(r"<[^>]+>", "", s.get("title", ""))).strip(),
                            "journal": s.get("fulljournalname", "") or q.get("journal", ""), "published": pm_date(s),
                            "pubtypes": types, "source": s.get("source", "") or q.get("journal", "PubMed"),
                            "source_type": "journal", "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                            "specialty_hint": q.get("specialty", "")})
                n += 1
            report["sources"].append({"source": q["query"][:60], "ok": True, "found": n})
        except Exception as e:  # noqa: BLE001
            report["sources"].append({"source": q["query"][:60], "ok": False, "error": str(e)[:200]})
    return out


def collect_rss(cfg: list, keywords: list, since: str, report: dict) -> list:
    out = []
    kws = [k.lower() for k in keywords]
    for f in cfg:
        try:
            root = ET.fromstring(get(f["url"]))
            items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
            n = 0
            for it in items:
                t = (it.findtext("title") or it.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
                link = (it.findtext("link") or "").strip()
                if not link:
                    el = it.find("{http://www.w3.org/2005/Atom}link")
                    link = el.get("href", "") if el is not None else ""
                desc = it.findtext("description") or it.findtext("{http://www.w3.org/2005/Atom}summary") or ""
                raw_d = it.findtext("pubDate") or it.findtext("{http://www.w3.org/2005/Atom}updated") or ""
                d = ""
                for fmt in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ"):
                    try:
                        d = datetime.strptime(raw_d.strip(), fmt).date().isoformat()
                        break
                    except ValueError:
                        pass
                hay = f" {t} {desc} ".lower()
                if not (t and link.startswith("https://") and d and d >= since and any(k in hay for k in kws)):
                    continue
                out.append({"kind": "web", "title_en": html.unescape(t), "url": link, "published": d,
                            "source": f["name"], "source_type": f["source_type"], "doi": "", "pmid": ""})
                n += 1
            report["sources"].append({"source": f["name"], "ok": True, "found": n})
        except Exception as e:  # noqa: BLE001
            report["sources"].append({"source": f["name"], "ok": False, "error": str(e)[:200]})
    return out


def is_dup(c: dict, known: dict) -> bool:
    u = c["url"].rstrip("/").lower()
    if u in known["urls"] or (c.get("doi") and c["doi"].lower() in known["dois"]) or (c.get("pmid") and c["pmid"] in known["pmids"]):
        return True
    t = norm(c["title_en"])
    return any(SequenceMatcher(None, t, x).ratio() > 0.9 for x in known["titles"])


def known_set(labs, queue) -> dict:
    k = {"urls": set(), "dois": set(), "pmids": set(), "titles": []}
    for a in labs:
        k["urls"].add(str(a.get("source_url", "")).rstrip("/").lower())
        if a.get("doi"):
            k["dois"].add(a.get("doi").lower())
        if a.get("pmid"):
            k["pmids"].add(a.get("pmid"))
        k["titles"].append(norm(str(a.get("title_en", ""))))
    for c in queue:
        k["urls"].add(c["url"].rstrip("/").lower())
        if c.get("doi"):
            k["dois"].add(c["doi"].lower())
        if c.get("pmid"):
            k["pmids"].add(c["pmid"])
        k["titles"].append(norm(c["title_en"]))
    return k


# ───────────────────────── stage 2: translate ─────────────────────────

def source_text(c: dict) -> str:
    if c["kind"] == "pubmed":
        txt = get(EUTILS + "efetch.fcgi?" + urllib.parse.urlencode(
            {"db": "pubmed", "id": c["pmid"], "rettype": "abstract", "retmode": "text"})).decode("utf-8", "ignore")
    else:
        raw = get(c["url"]).decode("utf-8", "ignore")
        raw = re.sub(r"(?is)<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", raw)
        txt = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return re.sub(r"\s+", " ", txt).strip()[:14000]


def classify(c: dict) -> str:
    """Deterministic classification wherever the metadata allows it."""
    if c["kind"] == "pubmed":
        t = set(c.get("pubtypes", []))
        if t & {"Practice Guideline", "Guideline", "Consensus Development Conference"}:
            return "guideline"
        if t & {"Review", "Systematic Review", "Meta-Analysis"}:
            return "review"
        if "Preprint" in t:
            return "preprint"
        return "peer-reviewed-study"
    if c["source_type"] == "manufacturer":
        return "company-announcement"
    return ""  # model chooses among the non-research classes


SYSTEM = """أنت محرر علمي متخصص في طب المختبرات، تكتب لأخصائيي المختبرات ومديريها بالعربية الفصحى الدقيقة.
تنقل الخبر أو البحث إلى العربية بأسلوبك (لا ترجمة حرفية)، وتُبقي المصطلحات الإنجليزية الأساسية بين قوسين عند أول ذكر.
لا تضف أي معلومة غير موجودة في النص المصدر. لا تخترع أرقاماً أو أسماء أو تواريخ أو معرّفات.
إن كان النص المصدر لا يكفي لكتابة خبر موثوق فأعد {"reject": "السبب"}.
أعد JSON فقط بلا أي نص قبله أو بعده."""


def ask_model(client, model: str, c: dict, text: str, specs: list, fixed_cls: str) -> dict:
    cls_opts = [fixed_cls] if fixed_cls else [k for k, v in LAB_CLASS.items() if v[1] != "research"]
    spec_list = "\n".join(f"- {s['id']}: {s['en']}" for s in specs)
    prompt = f"""البيانات الوصفية (ثابتة، لا تغيّرها): {json.dumps({k: c.get(k) for k in ('title_en', 'source', 'journal', 'published', 'doi', 'pmid', 'url', 'pubtypes')}, ensure_ascii=False)}

النص المصدر:
<<<{text}>>>

اكتب JSON بالمفاتيح التالية:
"title_ar": عنوان عربي دقيق غير مضلل (لا يبالغ في النتائج).
"summary": جملتان بالعربية.
"specialty": واحد من المعرفات التالية، "specialties": قائمة إضافية (0-2) من المعرفات نفسها:
{spec_list}
"classification": واحد من {cls_opts}
"evidence": واحد من {list(LAB_EVIDENCE)} (للدراسات: قدّر بحسب التصميم وحجم العينة؛ للأخبار غير البحثية استعمل not-applicable؛ وللبحث الأولي preliminary)
"keywords": 4-7 كلمات (عربية وإنجليزية)
"sections": كائن مفاتيحه الخمسة بالضبط: "الخلاصة"، "الشرح العلمي"، "لماذا يهم المختبرات الطبية؟"، "الانعكاسات العملية"، "حدود الدليل وجودته". كل قيمة فقرة أو فقرتان (أو نقاط تبدأ بـ "- ")، والمجموع 300-600 كلمة. اذكر في «حدود الدليل» التصميم والقيود كما وردت في النص، وميّز بوضوح بين الدراسة المحكّمة والبيان الصحفي والإعلان التجاري والموافقة التنظيمية."""
    msg = client.messages.create(model=model, max_tokens=4000, system=SYSTEM,
                                 messages=[{"role": "user", "content": prompt}])
    raw = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    return json.loads(raw)


def slug(c: dict) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", c["title_en"].lower()).strip("-")
    base = "-".join(base.split("-")[:8]) or "news"
    tail = c.get("pmid") or re.sub(r"[^0-9]", "", c["published"])
    return f"{base}-{tail}"[:90].strip("-")


def yq(s: str) -> str:
    return json.dumps(str(s), ensure_ascii=False)


def write_record(c: dict, out: dict, spec_ids: set) -> Path:
    sp = out["specialty"] if out.get("specialty") in spec_ids else c.get("specialty_hint") or "conferences-research"
    extra = [x for x in out.get("specialties", []) if x in spec_ids and x != sp][:2]
    cls = out["classification"] if out.get("classification") in LAB_CLASS else "news-report"
    ev = out["evidence"] if out.get("evidence") in LAB_EVIDENCE else "not-applicable"
    secs = out["sections"]
    body = "\n\n".join(f"## {h}\n\n{str(secs[h]).strip()}" for h in
                       ("الخلاصة", "الشرح العلمي", "لماذا يهم المختبرات الطبية؟", "الانعكاسات العملية", "حدود الدليل وجودته"))
    fm = [f"id: {slug(c)}", f"title_ar: {yq(out['title_ar'])}", f"title_en: {yq(c['title_en'])}",
          f"published: {c['published']}", f"source: {yq(c['source'])}", f"source_url: {c['url']}",
          f"source_type: {c['source_type']}", f"specialty: {sp}", f"specialties: [{', '.join(extra)}]",
          f"classification: {cls}", f"evidence: {ev}"]
    if c.get("journal"):
        fm.append(f"journal: {yq(c['journal'])}")
    if c.get("doi"):
        fm.append(f"doi: {yq(c['doi'])}")
    if c.get("pmid"):
        fm.append(f"pmid: {yq(c['pmid'])}")
    fm += [f"keywords: [{', '.join(yq(k) for k in out.get('keywords', [])[:7])}]",
           f"summary: {yq(out['summary'])}", f"added: {TODAY}", f"verified: {TODAY}", "generated_by: labnews_update.py"]
    p = LABNEWS / c["published"][:4] / f"{slug(c)}.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("---\n" + "\n".join(fm) + "\n---\n\n" + body + "\n", encoding="utf-8")
    return p


def validate_file(p: Path) -> str:
    r = subprocess.run([sys.executable, "validate.py"], cwd=Path(__file__).parent, capture_output=True, text=True)
    bad = [ln for ln in r.stdout.splitlines() if ln.startswith("ERROR") and p.name in ln]
    return "\n".join(bad)


# ───────────────────────── main ─────────────────────────

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=int(os.environ.get("BATCH_SIZE", "20") or 20))
    ap.add_argument("--mode", default=os.environ.get("MODE", "latest") or "latest", choices=["latest", "backfill"])
    ap.add_argument("--model", default=os.environ.get("MODEL", "claude-sonnet-5-5") or "claude-sonnet-5-5")
    args = ap.parse_args()
    batch = max(1, min(args.batch, 100))

    cfg = yaml.safe_load((LABNEWS / "sources.yml").read_text(encoding="utf-8"))
    specs = load_specialties()
    spec_ids = {s["id"] for s in specs}
    labs = load_labnews()
    queue = load(QUEUE, [])
    state = load(STATE, {})
    runs = load(RUNS, [])
    report = {"run_id": os.environ.get("GITHUB_RUN_ID", "local"), "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "mode": args.mode, "batch": batch, "sources": [], "collected": 0, "duplicates": 0,
              "added": 0, "added_ids": [], "rejected": [], "translation": ""}

    # window: latest = last 60 days; backfill = one month further back each run, down to 5 years.
    today = date.fromisoformat(TODAY)
    if args.mode == "latest":
        mindate, maxdate = (today - timedelta(days=60)).isoformat(), TODAY
    else:
        cur = date.fromisoformat(state.get("backfill_until", (today - timedelta(days=365)).isoformat()))
        floor = today - timedelta(days=5 * 365)
        if cur <= floor:
            report["translation"] = "backfill complete (5 years)"
            mindate = maxdate = None
        else:
            mindate, maxdate = max(floor, cur - timedelta(days=31)).isoformat(), cur.isoformat()
    if mindate:
        found = collect_pubmed(cfg.get("pubmed", []), mindate, maxdate, 10 if args.mode == "latest" else 6, report)
        if args.mode == "latest":
            found += collect_rss(cfg.get("rss", []), cfg.get("lab_keywords", []), mindate, report)
        known = known_set(labs, queue)
        for c in found:
            if not c.get("published") or not c.get("title_en"):
                continue
            if is_dup(c, known):
                report["duplicates"] += 1
                continue
            c["queued"] = TODAY
            c["mode"] = args.mode
            queue.append(c)
            known["urls"].add(c["url"].rstrip("/").lower())
            known["titles"].append(norm(c["title_en"]))
            report["collected"] += 1
        if args.mode == "backfill":
            state["backfill_until"] = mindate
        report["window"] = [mindate, maxdate]

    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        report["translation"] = report["translation"] or "skipped: ANTHROPIC_API_KEY is not configured — candidates were queued only"
    else:
        import anthropic
        client = anthropic.Anthropic(api_key=key)
        pool = sorted([c for c in queue if c.get("mode", "latest") == args.mode], key=lambda c: c["published"],
                      reverse=args.mode == "latest")
        done = []
        for c in pool:
            if report["added"] >= batch:
                break
            try:
                text = source_text(c)
                if len(text) < 400:
                    raise ValueError("source text too short to summarise reliably")
                out = ask_model(client, args.model, c, text, specs, classify(c))
                if out.get("reject"):
                    raise ValueError("model rejected: " + str(out["reject"])[:150])
                if not all(out.get(k) for k in ("title_ar", "summary", "sections")):
                    raise ValueError("incomplete model output")
                p = write_record(c, out, spec_ids)
                problems = validate_file(p)
                if problems:
                    p.unlink()
                    raise ValueError("validation: " + problems[:300])
                report["added"] += 1
                report["added_ids"].append(p.stem)
                done.append(c)
                log(f"✓ {p.stem}")
            except Exception as e:  # noqa: BLE001
                report["rejected"].append({"title": c["title_en"][:120], "reason": str(e)[:300]})
                c["failures"] = c.get("failures", 0) + 1
                if c["failures"] >= 3:
                    done.append(c)
                log(f"✗ {c['title_en'][:70]} — {e}")
            time.sleep(1)
        queue = [c for c in queue if c not in done]
        report["translation"] = f"ok: model {args.model}"

    report["queue_size"] = len(queue)
    report["finished"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    runs.append(report)
    save(QUEUE, queue)
    save(STATE, state)
    save(RUNS, runs[-200:])
    log(json.dumps({k: report[k] for k in ("collected", "duplicates", "added", "queue_size", "translation")}, ensure_ascii=False))
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a") as f:
            f.write(f"added={report['added']}\ncollected={report['collected']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
