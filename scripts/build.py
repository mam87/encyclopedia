#!/usr/bin/env python3
"""Build the Living Encyclopedia into _site/ (GitHub Pages artifact).

Markdown in content/ is the source of truth. This script renders:
  /                     library home (search, categories, latest dose, recent)
  /daily/               the original daily feed (unchanged behaviour)
  /a/<id>/              one static page per article (indexed by Pagefind)
  /c/<category>/        static category listings
  /library/ /search/ /me/ /random/   client-side discovery pages
  /data/lib/meta.json + all-NNNN.json + cat/<id>-NNNN.json  sharded indexes
  /data/articles-index.json                 central article index
  /sitemap.xml /robots.txt /404.html
Pagefind is run afterwards (in CI) over _site to build the full-text index.
"""
from __future__ import annotations

import html
import json
import math
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import markdown
from markdown.extensions.toc import slugify_unicode

from common import (DATA, RELIABILITY, ROOT, load_articles, load_categories,
                    load_dose, load_doses)

SITE = ROOT / "_site"
BASE_URL = "https://mam87.github.io/encyclopedia/"
SITE_NAME = "الموسوعة الحية"
e = html.escape


# ───────────────────────── helpers ─────────────────────────

def rel_root(depth: int) -> str:
    return "../" * depth


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fmt_date(iso: str) -> str:
    months = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
              "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
    try:
        y, m, d = (int(x) for x in iso[:10].split("-"))
        return f"{d} {months[m - 1]} {y}"
    except Exception:  # noqa: BLE001
        return iso


def reading_minutes(words: int) -> int:
    return max(1, math.ceil(words / 180))


def layout(*, title: str, body: str, depth: int, description: str = "",
           page: str = "", head: str = "", canonical: str = "") -> str:
    r = rel_root(depth)
    full_title = f"{title} — {SITE_NAME}" if title != SITE_NAME else SITE_NAME
    desc = e(description or "مكتبة معرفية عربية دائمة وموثّقة: تاريخ، دين، علوم، أدب، ثقافات الشعوب وتراثها، تتوسع كل يوم.")
    canon = f'<link rel="canonical" href="{BASE_URL}{canonical}">' if canonical is not None else ""
    return f"""<!DOCTYPE html>
<html lang="ar" dir="rtl" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(full_title)}</title>
<meta name="description" content="{desc}">
<meta property="og:title" content="{e(full_title)}">
<meta property="og:description" content="{desc}">
<meta property="og:locale" content="ar_AR">
<meta name="theme-color" content="#0f0d0a">
{canon}
<script>try{{var t=localStorage.getItem('enc-theme');if(t)document.documentElement.dataset.theme=t;}}catch(_){{}}</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Amiri:ital,wght@0,400;0,700;1,400&family=Noto+Naskh+Arabic:wght@400;500;700&family=Tajawal:wght@300;400;500;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{r}assets/lib.css">
{head}
</head>
<body class="page-{page}" data-root="{r}">
<a class="skip" href="#main">تخطَّ إلى المحتوى</a>
<header class="topbar">
  <div class="shell topbar-in">
    <a class="brand" href="{r}" aria-label="{SITE_NAME} — الرئيسية">
      <span class="brand-mark">م</span>
      <span class="brand-text"><strong>{SITE_NAME}</strong><small>مكتبة معرفة تتوسع كل يوم</small></span>
    </a>
    <form class="topsearch" action="{r}search/" role="search">
      <input name="q" type="search" placeholder="ابحث في المكتبة…" aria-label="بحث" autocomplete="off">
    </form>
    <nav class="topnav" aria-label="التنقل الرئيسي">
      <a href="{r}search/" data-nav="search" class="nav-search" aria-label="بحث">🔍</a>
      <a href="{r}library/" data-nav="library">المكتبة</a>
      <a href="{r}daily/" data-nav="daily">جرعة اليوم</a>
      <a href="{r}lab/" data-nav="lab"><span class="hide-sm">أخبار </span>المختبرات</a>
      <a href="{r}random/" data-random>مقال عشوائي</a>
      <a href="{r}me/" data-nav="me">مكتبتي</a>
      <button class="theme-btn" type="button" data-theme-toggle aria-label="تبديل الوضع الليلي والنهاري">◐</button>
    </nav>
  </div>
</header>
<main id="main" class="shell">
{body}
</main>
<footer class="foot">
  <div class="shell">
    <p><strong>{SITE_NAME}</strong>: كل مقال فيها مرفق بمصادره، ومكتوب بجانبه ما إذا كان حقيقة موثقة أم رواية أم أسطورة.</p>
    <p class="muted">المحتوى ملفات Markdown مفتوحة على <a href="https://github.com/mam87/encyclopedia">GitHub</a>، ويُحفظ كل تعديل عليها في سجل الإصدارات.</p>
  </div>
</footer>
<script src="{r}assets/lib.js" defer></script>
</body>
</html>
"""


def rel_badge(key: str) -> str:
    label, cls = RELIABILITY.get(key, (key, "warn"))
    return f'<span class="rel rel-{cls}" title="درجة الموثوقية">{e(label)}</span>'


def ink(cat_id) -> int:
    """Stable 0..5 «ink» colour for a category (same formula as lib.js)."""
    return sum(ord(ch) for ch in str(cat_id or "")) % 6


def card(a, cats_by_id, r: str) -> str:
    c = cats_by_id.get(a.get("category"), {})
    return f"""<a class="acard" data-ink="{ink(a.get('category'))}" href="{r}a/{a.id}/">
  <span class="acard-cat">{e(c.get('icon', ''))} {e(c.get('name', ''))}</span>
  <h3>{e(a.get('title'))}</h3>
  <p>{e(a.get('summary', ''))}</p>
  <span class="acard-meta">{rel_badge(a.get('reliability'))}<span>{reading_minutes(a.words)} د قراءة</span></span>
</a>"""


# ───────────────────────── pages ─────────────────────────

def build_article(a, cats_by_id, by_id, arts) -> str:
    md = markdown.Markdown(extensions=["tables", "sane_lists", "toc", "attr_list"],
                          extension_configs={"toc": {"slugify": slugify_unicode, "toc_depth": "2-3"}})
    body_html = md.convert(a.body)
    toc = [t for t in getattr(md, "toc_tokens", []) if t.get("level") == 2]
    c = cats_by_id.get(a.get("category"), {})
    sub_name = next((s["name"] for s in c.get("subcategories", []) if s["id"] == a.get("subcategory")), "")
    r = rel_root(2)

    # related: explicit first, then same subcategory, then same category
    rel_ids = list(dict.fromkeys(a.get("related") or []))
    for pool in (lambda x: x.get("subcategory") == a.get("subcategory") and x.get("category") == a.get("category"),
                 lambda x: x.get("category") == a.get("category")):
        for x in sorted(arts, key=lambda x: x.get("published"), reverse=True):
            if len(rel_ids) >= 4:
                break
            if x.id != a.id and x.id not in rel_ids and pool(x):
                rel_ids.append(x.id)
    related = [by_id[i] for i in rel_ids if i in by_id][:6]
    a.related_resolved = [x.id for x in related]

    toc_html = "".join(f'<li><a href="#{t["id"]}">{e(t["name"])}</a></li>' for t in toc)
    refs = "".join(
        f'<li><a href="{e(s["url"])}" target="_blank" rel="noopener">{e(s["title"])}</a></li>'
        for s in a.get("sources", []))
    kws = "".join(f'<a class="chip" href="{r}search/?q={e(k)}">{e(k)}</a>' for k in a.get("keywords", []))
    rel_cards = "".join(card(x, cats_by_id, r) for x in related)
    reviewed = a.get("reviewed")
    rev = f' · رُوجع {fmt_date(reviewed)}' if reviewed and reviewed != a.get("published") else ""

    body = f"""
<div class="progress" aria-hidden="true"><span></span></div>
<article class="article" data-article-id="{a.id}" data-article-title="{e(a.get('title'))}" data-rec='{e(json.dumps({"id": a.id, "t": a.get("title"), "s": a.get("summary", ""), "c": a.get("category"), "r": a.get("reliability"), "m": reading_minutes(a.words)}, ensure_ascii=False))}'>
  <nav class="crumbs" aria-label="مسار التنقل">
    <a href="{r}">الرئيسية</a> ‹ <a href="{r}c/{c.get('id')}/">{e(c.get('name', ''))}</a>{f' ‹ <a href="{r}library/?cat={c.get("id")}&sub={a.get("subcategory")}">{e(sub_name)}</a>' if sub_name else ''}
  </nav>
  <header class="article-head" data-pagefind-body>
    <p class="kicker">{e(c.get('icon', ''))} {e(c.get('name', ''))}{f' · {e(sub_name)}' if sub_name else ''}</p>
    <h1 data-pagefind-meta="title">{e(a.get('title'))}</h1>
    <p class="lead">{e(a.get('summary', ''))}</p>
    <div class="article-meta">
      {rel_badge(a.get('reliability'))}
      <span>{reading_minutes(a.words)} دقائق قراءة</span>
      <span>نُشر {fmt_date(a.get('published'))}{rev}</span>
    </div>
    <div class="article-actions">
      <button type="button" class="btn" data-bookmark>☆ احفظ في مكتبتي</button>
      <button type="button" class="btn ghost" data-share>نسخ الرابط</button>
    </div>
  </header>
  <div class="article-grid">
    <details class="toc-box" open aria-label="محتويات المقال">
      <summary class="toc-title">في هذا المقال</summary>
      <ol>{toc_html}<li><a href="#refs">المراجع</a></li></ol>
    </details>
    <div class="prose" data-pagefind-body>
      <span hidden data-pagefind-filter="category">{e(c.get('name', ''))}</span>
      <span hidden data-pagefind-filter="reliability">{e(RELIABILITY.get(a.get('reliability'), ('',))[0])}</span>
      <span hidden data-pagefind-meta="summary">{e(a.get('summary', ''))}</span>
      {body_html}
      <section class="refs" id="refs">
        <h2>المراجع</h2>
        <ol>{refs}</ol>
        <p class="muted small">تاريخ آخر مراجعة: {fmt_date(reviewed or a.get('published'))}</p>
      </section>
      <div class="chips" aria-label="كلمات مفتاحية">{kws}</div>
    </div>
  </div>
</article>
<section class="related">
  <h2 class="sec-title">موضوعات ذات صلة</h2>
  <div class="grid">{rel_cards}</div>
</section>
"""
    return layout(title=a.get("title"), body=body, depth=2, description=a.get("summary", ""),
                  page="article", canonical=f"a/{a.id}/")


def build_home(arts, cats, cats_by_id, doses, lab_teaser: str = "") -> str:
    r = ""
    counts = {c["id"]: 0 for c in cats}
    for a in arts:
        counts[a.get("category")] = counts.get(a.get("category"), 0) + 1
    cat_tiles = "".join(
        f'<a class="cat-tile" data-ink="{ink(c["id"])}" href="c/{c["id"]}/"><span class="ci">{e(c.get("icon", ""))}</span>'
        f'<strong>{e(c["name"])}</strong><small>{counts.get(c["id"], 0)} مقال</small></a>'
        for c in cats)
    recent = sorted(arts, key=lambda a: (a.get("published"), a.id), reverse=True)[:8]
    recent_html = "".join(card(a, cats_by_id, r) for a in recent)

    dose_html = ""
    if doses:
        d = load_dose(doses[0])
        items = "".join(
            f'<li><a href="{"a/" + s["article"] + "/" if s.get("article") else "daily/"}">{e(s.get("title", ""))}</a></li>'
            for s in d.get("sections", [])[:5])
        dose_html = f"""
<section class="dose-card">
  <div>
    <p class="kicker">جرعة اليوم · رقم {d.get('number')}{(' · ' + e(d['edition'])) if d.get('edition') else ''}</p>
    <h2><a href="daily/">{e(d.get('title', ''))}</a></h2>
    <p class="muted">{e(d.get('intro', ''))}</p>
    <a class="btn" href="daily/">اقرأ الجرعة كاملة ←</a>
  </div>
  <ol class="dose-list">{items}</ol>
</section>"""

    body = f"""
<section class="hero hero-home">
  <svg class="khatam" viewBox="0 0 200 200" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="1.2"><rect x="44" y="44" width="112" height="112"/><rect x="44" y="44" width="112" height="112" transform="rotate(45 100 100)"/><circle cx="100" cy="100" r="40"/><rect x="66" y="66" width="68" height="68" transform="rotate(22.5 100 100)"/><rect x="66" y="66" width="68" height="68" transform="rotate(67.5 100 100)"/><circle cx="100" cy="100" r="92"/></g></svg>
  <p class="kicker">مكتبة معرفة عربية دائمة</p>
  <h1>اقرأ عن العالم بمصادر موثقة</h1>
  <p class="lead">مقالات في التاريخ والدين والعلوم والأدب وثقافات الشعوب. كل مقال مكتوب بجانبه ما إذا كانت معلومته حقيقة موثقة أم رواية أم أسطورة.</p>
  <form class="bigsearch" action="search/" role="search">
    <input name="q" type="search" placeholder="ابحث عن شخصية، حدث، مكان، فكرة…" aria-label="ابحث في المكتبة">
    <button class="btn">بحث</button>
  </form>
  <p class="stats"><span>{len(arts)}</span> مقالاً في <span>{len(cats)}</span> قسماً · <a href="random/" data-random>✦ فاجئني بمقال</a></p>
</section>
{dose_html}
<section id="continue" class="continue" hidden>
  <h2 class="sec-title">تابع القراءة</h2>
  <div class="grid" data-history-cards></div>
</section>
<section class="shelves">
  <h2 class="sec-title">رفوف المكتبة <a class="more" href="library/">تصفّح الكل ←</a></h2>
  <div class="cats">{cat_tiles}</div>
</section>
<section>
  <h2 class="sec-title">أُضيف حديثاً <a class="more" href="library/">كل المقالات ←</a></h2>
  <div class="grid">{recent_html}</div>
</section>
{lab_teaser}
<section class="stream" data-stream aria-live="polite">
  <h2 class="sec-title">استكشف المكتبة <button class="btn ghost tiny" data-stream-reset title="ابدأ التصفح من جديد">↺ ابدأ من جديد</button></h2>
  <p class="muted" data-stream-status></p>
  <div class="chips" data-stream-counters></div>
  <div class="grid" data-stream-grid></div>
  <div class="stream-actions">
    <button class="btn big" type="button" data-refresh>⟳ تحديث المكتبة وجلب المزيد</button>
    <button class="btn ghost big" type="button" data-discover>✦ اكتشف مقالات عشوائية</button>
  </div>
  <p class="muted small center">في كل ضغطة يُضاف إلى ما سبق 50 مقالاً لم ترها من قبل، ولا يُحذف شيء مما عُرض عليك.</p>
</section>
"""
    return layout(title=SITE_NAME, body=body, depth=0, page="home", canonical="")


def build_category(c, arts, cats_by_id) -> str:
    r = rel_root(2)
    items = sorted([a for a in arts if a.get("category") == c["id"]],
                   key=lambda a: (a.get("published"), a.id), reverse=True)
    subs = "".join(
        f'<a class="chip" href="{r}library/?cat={c["id"]}&sub={s["id"]}">{e(s["name"])} '
        f'<b>{sum(1 for a in items if a.get("subcategory") == s["id"])}</b></a>'
        for s in c["subcategories"])
    grid = "".join(card(a, cats_by_id, r) for a in items) or \
        '<p class="empty">لم تُنشر مقالات في هذا القسم بعد. ستُضاف إليه مقالات مع الجرعات القادمة.</p>'
    body = f"""
<section class="hero small">
  <p class="kicker"><a href="{r}library/">المكتبة</a></p>
  <h1>{e(c.get('icon', ''))} {e(c['name'])}</h1>
  <p class="lead muted">{e(c.get('en', ''))} · {len(items)} مقال</p>
  <div class="chips center">{subs}</div>
</section>
<div class="grid">{grid}</div>
"""
    return layout(title=c["name"], body=body, depth=2, page="category", canonical=f"c/{c['id']}/")


def shell_page(title: str, slug: str, inner: str, page: str, depth: int = 1) -> str:
    return layout(title=title, body=inner, depth=depth, page=page, canonical=f"{slug}/")


LIBRARY = """
<section class="hero small">
  <h1>المكتبة</h1>
  <p class="lead muted">تصفّح كل المقالات، ورتّبها، واختر منها بحسب القسم أو الفرع أو درجة الموثوقية.</p>
</section>
<div class="filters" data-library>
  <div class="chips" data-cat-chips></div>
  <div class="filter-row">
    <select data-sub aria-label="الفرع"><option value="">كل الفروع</option></select>
    <select data-rel aria-label="درجة الموثوقية"><option value="">كل درجات الموثوقية</option></select>
    <select data-sort aria-label="الترتيب">
      <option value="new">الأحدث أولاً</option><option value="old">الأقدم أولاً</option><option value="az">أبجدياً</option>
    </select>
    <input type="search" data-filter placeholder="تصفية بالكلمات…" aria-label="تصفية">
  </div>
  <p class="muted small" data-count></p>
</div>
<div class="grid" data-results></div>
<div class="pager-row"><button class="btn ghost" data-more hidden>عرض المزيد</button></div>
"""

SEARCH = """
<section class="hero small">
  <h1>البحث</h1>
  <form class="bigsearch" data-search-form role="search">
    <input name="q" type="search" placeholder="اكتب كلمة أو عبارة…" aria-label="بحث" autofocus>
    <button class="btn">بحث</button>
  </form>
  <p class="muted small" data-search-status></p>
</section>
<div class="search-results" data-search-results></div>
"""

ME = """
<section class="hero small">
  <h1>مكتبتي</h1>
  <p class="lead muted">المقالات التي حفظتها والمقالات التي قرأتها. تُحفظ هذه القوائم في متصفحك هذا فقط.</p>
</section>
<section><h2 class="sec-title">المحفوظات</h2><div class="grid" data-bookmarks></div></section>
<section><h2 class="sec-title">الأكثر قراءة لديك</h2><div class="grid" data-most></div></section>
<section><h2 class="sec-title">سجل القراءة <button class="btn ghost tiny" data-clear-history>مسح السجل</button></h2><div class="grid" data-history></div></section>
"""

RANDOM = """<section class="hero small"><h1>✦ جارٍ اختيار مقال لك…</h1>
<p class="muted">إن لم تنتقل الصفحة تلقائياً، فادخل إلى <a href="../library/">المكتبة</a>.</p></section>"""

NOT_FOUND = """<section class="hero small"><h1>هذه الصفحة غير موجودة</h1>
<p class="lead muted">ربما نُقلت الصفحة أو أُدخل الرابط خطأً. جرّب البحث:</p>
<form class="bigsearch" action="/encyclopedia/search/"><input name="q" type="search" placeholder="ابحث…"><button class="btn">بحث</button></form>
<p><a href="/encyclopedia/">العودة إلى الرئيسية</a></p></section>"""


def build_daily() -> str:
    """Re-use the original feed page (index.html at repo root) under /daily/."""
    src = (ROOT / "index.html").read_text(encoding="utf-8")
    src = src.replace('href="assets/', 'href="../assets/').replace('src="assets/', 'src="../assets/')
    src = src.replace('<a class="brand" href="./"', '<a class="brand" href="../"')
    src = src.replace('<script src="../assets/app.js">',
                      '<script>window.ENC_ROOT="../";</script>\n<script src="../assets/app.js">')
    src = src.replace('<button class="archive-btn"',
                      '<a class="archive-btn" href="../library/">المكتبة</a>\n    <button class="archive-btn"', 1)
    return src


# ───────────────────────── main ─────────────────────────

def main() -> None:
    cats = load_categories()
    cats_by_id = {c["id"]: c for c in cats}
    arts = load_articles()
    by_id = {a.id: a for a in arts}
    doses = load_doses()

    if SITE.exists():
        shutil.rmtree(SITE)
    shutil.copytree(ROOT / "assets", SITE / "assets")
    shutil.copytree(DATA, SITE / "data")
    (SITE / ".nojekyll").write_text("")

    for a in arts:
        write(SITE / "a" / a.id / "index.html", build_article(a, cats_by_id, by_id, arts))
    for c in cats:
        write(SITE / "c" / c["id"] / "index.html", build_category(c, arts, cats_by_id))

    import build_lab
    labs = build_lab.build(SITE, layout, write, fmt_date)
    write(SITE / "index.html", build_home(arts, cats, cats_by_id, doses,
                                          build_lab.home_teaser(labs, build_lab.load_specialties(), fmt_date)))
    write(SITE / "daily" / "index.html", build_daily())
    write(SITE / "library" / "index.html", shell_page("المكتبة", "library", LIBRARY, "library"))
    write(SITE / "search" / "index.html", shell_page("البحث", "search", SEARCH, "search"))
    write(SITE / "me" / "index.html", shell_page("مكتبتي", "me", ME, "me"))
    write(SITE / "random" / "index.html", shell_page("مقال عشوائي", "random", RANDOM, "random"))
    write(SITE / "404.html", layout(title="غير موجودة", body=NOT_FOUND, depth=0, page="404", canonical=None)
          .replace('data-root=""', 'data-root="/encyclopedia/"')
          .replace('href="assets/', 'href="/encyclopedia/assets/').replace('src="assets/', 'src="/encyclopedia/assets/'))

    # ── sharded indexes for the front-end (scales to many thousands of articles) ──
    # Articles get a stable sequence number by (published, id); new articles land in the
    # last chunk, so older chunk files never change and stay cacheable.
    CHUNK = 50
    ordered = sorted(arts, key=lambda a: (a.get("published"), a.id))
    recs = []
    for n, a in enumerate(ordered, 1):
        recs.append({"n": n, "id": a.id, "t": a.get("title"), "s": a.get("summary", ""),
                     "c": a.get("category"), "sc": a.get("subcategory", ""),
                     "k": a.get("keywords", []), "p": a.get("published"), "r": a.get("reliability"),
                     "m": reading_minutes(a.words)})
    libdir = SITE / "data" / "lib"
    chunks = [recs[i:i + CHUNK] for i in range(0, len(recs), CHUNK)] or [[]]
    for i, ch in enumerate(chunks):
        write(libdir / f"all-{i:04d}.json", json.dumps(ch, ensure_ascii=False, separators=(",", ":")))
    cat_counts, cat_chunks, sub_counts = {}, {}, {}
    for c in cats:
        items = [r for r in recs if r["c"] == c["id"]]
        cat_counts[c["id"]] = len(items)
        parts = [items[i:i + CHUNK] for i in range(0, len(items), CHUNK)]
        cat_chunks[c["id"]] = len(parts)
        for i, ch in enumerate(parts):
            write(libdir / "cat" / f"{c['id']}-{i:04d}.json", json.dumps(ch, ensure_ascii=False, separators=(",", ":")))
        for s_ in c["subcategories"]:
            sub_counts[f"{c['id']}/{s_['id']}"] = sum(1 for r in items if r["sc"] == s_["id"])
    meta = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total": len(recs), "chunkSize": CHUNK, "chunks": len(chunks),
        "cats": cat_counts, "catChunks": cat_chunks, "subs": sub_counts,
        "reliability": {k: v[0] for k, v in RELIABILITY.items()},
        "categories": [{"id": c["id"], "name": c["name"], "en": c.get("en", ""), "icon": c.get("icon", ""),
                        "subcategories": c["subcategories"]} for c in cats],
    }
    write(libdir / "meta.json", json.dumps(meta, ensure_ascii=False, separators=(",", ":")))
    # central article index (id, slug, category, subcategory, date, tags, related, sources count)
    write(SITE / "data" / "articles-index.json", json.dumps([{
        "id": a.id, "slug": a.id, "title": a.get("title"), "category": a.get("category"),
        "subcategory": a.get("subcategory", ""), "published": a.get("published"), "reviewed": a.get("reviewed"),
        "tags": a.get("keywords", []), "related": a.related_resolved, "reliability": a.get("reliability"),
        "sources": len(a.get("sources") or []), "url": f"a/{a.id}/"} for a in ordered],
        ensure_ascii=False, separators=(",", ":")))

    urls = [""] + ["daily/", "library/", "lab/"] + [f"c/{c['id']}/" for c in cats] + [f"a/{a.id}/" for a in arts] \
        + [f"lab/n/{a.id}/" for a in labs] + [f"lab/s/{s['id']}/" for s in build_lab.load_specialties()]
    lastmod = {f"a/{a.id}/": a.get("reviewed") or a.get("published") for a in arts}
    lastmod.update({f"lab/n/{a.id}/": a.get("verified") for a in labs})
    sm = "".join(f"<url><loc>{BASE_URL}{u}</loc>{f'<lastmod>{lastmod[u]}</lastmod>' if u in lastmod else ''}</url>" for u in urls)
    write(SITE / "sitemap.xml", f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>')
    write(SITE / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}sitemap.xml\n")

    print(f"built {len(arts)} articles, {len(cats)} categories, {len(doses)} doses, {len(labs)} lab news → {SITE}")


if __name__ == "__main__":
    main()
