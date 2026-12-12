"""Render the «أخبار المختبرات الطبية العالمية» section into _site/lab/.

  /lab/                    archive hub: filters, update button, latest items
  /lab/n/<id>/             one static page per news record (indexed by Pagefind)
  /lab/s/<specialty>/      static listing per specialty (works without JavaScript)
  /data/lab/index.json     compact index used by the hub's filters (already copied with data/)
"""
from __future__ import annotations

import html
import json

import markdown
from markdown.extensions.toc import slugify_unicode

from common import LAB_CLASS, LAB_EVIDENCE, LAB_KIND, load_labnews, load_specialties

e = html.escape
REPO = "mam87/encyclopedia"
WORKFLOW = "labnews.yml"

SOURCE_TYPE_AR = {
    "regulator": "جهة تنظيمية", "public-health-agency": "وكالة صحة عامة", "professional-body": "هيئة مهنية",
    "standards-body": "جهة معايير", "journal": "مجلة علمية", "news-outlet": "منصة إخبارية متخصصة",
    "manufacturer": "شركة مصنّعة", "institution": "مؤسسة أكاديمية أو بحثية",
}


def kind_of(a) -> str:
    return LAB_CLASS.get(a.get("classification"), ("", "news"))[1]


def badges(a) -> str:
    cls_label = LAB_CLASS.get(a.get("classification"), (a.get("classification"), ""))[0]
    ev_label, ev_cls = LAB_EVIDENCE.get(a.get("evidence"), (a.get("evidence"), "warn"))
    k = kind_of(a)
    return (f'<span class="lbadge k-{k}">{e(cls_label)}</span>'
            f'<span class="rel rel-{ev_cls}" title="جودة الدليل">{e(ev_label)}</span>')


def lab_card(a, specs_by_id, r: str, fmt_date) -> str:
    s = specs_by_id.get(a.get("specialty"), {})
    return f"""<a class="acard lcard" href="{r}lab/n/{a.id}/">
  <span class="acard-cat">{e(s.get('icon', ''))} {e(s.get('ar', ''))}</span>
  <h3>{e(a.get('title_ar'))}</h3>
  <p class="en" dir="ltr" lang="en">{e(a.get('title_en'))}</p>
  <span class="acard-meta">{badges(a)}</span>
  <span class="lmeta">{e(a.get('source'))} · {fmt_date(a.get('published'))}</span>
</a>"""


def record(a, specs_by_id) -> dict:
    s = specs_by_id.get(a.get("specialty"), {})
    groups = sorted({specs_by_id.get(x, {}).get("group", "") for x in [a.get("specialty"), *a.get("specialties", [])]} - {""})
    return {"id": a.id, "t": a.get("title_ar"), "te": a.get("title_en"), "s": a.get("summary", ""),
            "p": a.get("published"), "a": a.get("added"), "src": a.get("source"), "st": a.get("source_type"),
            "sp": a.get("specialty"), "sps": a.get("specialties", []), "g": groups,
            "cl": a.get("classification"), "k": kind_of(a), "ev": a.get("evidence"),
            "doi": a.get("doi") or "", "pmid": a.get("pmid") or "", "kw": a.get("keywords", []),
            "icon": s.get("icon", "")}


def build_news_page(a, specs_by_id, same_spec, layout, fmt_date) -> str:
    r = "../../../"
    md = markdown.Markdown(extensions=["tables", "sane_lists", "toc", "attr_list"],
                          extension_configs={"toc": {"slugify": slugify_unicode, "toc_depth": "2-3"}})
    body_html = md.convert(a.body)
    toc = [t for t in getattr(md, "toc_tokens", []) if t.get("level") == 2]
    toc_html = "".join(f'<li><a href="#{t["id"]}">{e(t["name"])}</a></li>' for t in toc)
    s = specs_by_id.get(a.get("specialty"), {})
    extra = [specs_by_id[x] for x in a.get("specialties", []) if x in specs_by_id]
    k = kind_of(a)
    doi, pmid = a.get("doi"), a.get("pmid")
    rows = [
        ("العنوان الأصلي", f'<span dir="ltr" lang="en">{e(a.get("title_en"))}</span>'),
        ("تاريخ النشر الأصلي", fmt_date(a.get("published"))),
        ("المصدر", f'{e(a.get("source"))} <span class="muted">({e(SOURCE_TYPE_AR.get(a.get("source_type"), ""))})</span>'),
        ("التخصص", " · ".join(f'<a href="{r}lab/s/{x["id"]}/">{e(x["ar"])}</a>' for x in [s, *extra] if x)),
        ("تصنيف الخبر", e(LAB_CLASS.get(a.get("classification"), ("",))[0]) + f' <span class="muted">· {e(LAB_KIND.get(k, ""))}</span>'),
        ("جودة الدليل", e(LAB_EVIDENCE.get(a.get("evidence"), ("",))[0])),
    ]
    if a.get("journal"):
        rows.append(("المجلة", f'<span dir="ltr" lang="en">{e(a.get("journal"))}</span>'))
    if doi:
        rows.append(("DOI", f'<a dir="ltr" href="https://doi.org/{e(doi)}" target="_blank" rel="noopener">{e(doi)}</a>'))
    if pmid:
        rows.append(("PMID", f'<a dir="ltr" href="https://pubmed.ncbi.nlm.nih.gov/{e(pmid)}/" target="_blank" rel="noopener">{e(pmid)}</a>'))
    rows.append(("الرابط الأصلي", f'<a dir="ltr" href="{e(a.get("source_url"))}" target="_blank" rel="noopener">{e(a.get("source_url"))}</a>'))
    rows.append(("أُضيف إلى الأرشيف", fmt_date(a.get("added"))))
    rows.append(("آخر تحقق", fmt_date(a.get("verified"))))
    info = "".join(f"<dt>{k_}</dt><dd>{v}</dd>" for k_, v in rows)

    notices = ""
    if k == "industry":
        notices += '<p class="lnotice warn">⚠ <strong>إعلان تجاري:</strong> مصدر هذا الخبر شركة تجارية، وهو ليس دليلاً علمياً مستقلاً ولا موافقة تنظيمية ما لم يُذكر ذلك صراحة.</p>'
    if a.get("classification") == "preprint" or a.get("evidence") == "preliminary":
        notices += '<p class="lnotice bad">⚠ <strong>نتائج أولية:</strong> لم تخضع هذه النتائج بعد لتحكيم كافٍ أو لم تُكرَّر في دراسات مستقلة، فلا تُبنى عليها قرارات سريرية.</p>'

    rel_cards = "".join(lab_card(x, specs_by_id, r, fmt_date) for x in same_spec)
    kws = "".join(f'<span class="chip">{e(x)}</span>' for x in a.get("keywords", []))
    rec = json.dumps({"id": a.id, "t": a.get("title_ar")}, ensure_ascii=False)
    body = f"""
<div class="progress" aria-hidden="true"><span></span></div>
<article class="article lab-article" data-lab-id="{a.id}" data-rec='{e(rec)}'>
  <nav class="crumbs" aria-label="مسار التنقل">
    <a href="{r}">الرئيسية</a> ‹ <a href="{r}lab/">أخبار المختبرات</a> ‹ <a href="{r}lab/s/{s.get('id')}/">{e(s.get('ar', ''))}</a>
  </nav>
  <header class="article-head" data-pagefind-body>
    <p class="kicker">🧪 أخبار المختبرات الطبية العالمية · {e(s.get('ar', ''))}</p>
    <h1 data-pagefind-meta="title">{e(a.get('title_ar'))}</h1>
    <p class="en-title" dir="ltr" lang="en">{e(a.get('title_en'))}</p>
    <p class="lead">{e(a.get('summary', ''))}</p>
    <div class="article-meta">{badges(a)}<span>{e(a.get('source'))}</span><span>{fmt_date(a.get('published'))}</span></div>
  </header>
  {notices}
  <div class="article-grid">
    <aside class="toc-box" aria-label="محتويات الخبر">
      <p class="toc-title">في هذا الخبر</p>
      <ol>{toc_html}<li><a href="#card">بطاقة المصدر</a></li></ol>
    </aside>
    <div class="prose" data-pagefind-body>
      <span hidden data-pagefind-filter="category">أخبار المختبرات</span>
      <span hidden data-pagefind-filter="lab-specialty">{e(s.get('ar', ''))}</span>
      <span hidden data-pagefind-meta="summary">{e(a.get('summary', ''))}</span>
      {body_html}
      <section class="refs lab-card-src" id="card">
        <h2>بطاقة المصدر</h2>
        <dl class="lab-info">{info}</dl>
        <p class="muted small">نُقل هذا الخبر إلى العربية وشُرح بتصرف، والمرجع هو النص الأصلي في الرابط أعلاه.</p>
      </section>
      <div class="chips" aria-label="كلمات مفتاحية">{kws}</div>
    </div>
  </div>
</article>
<section class="related">
  <h2 class="sec-title">أحدث الأخبار في التخصص نفسه</h2>
  <div class="grid">{rel_cards}</div>
</section>
"""
    return layout(title=a.get("title_ar"), body=body, depth=3, description=a.get("summary", ""),
                  page="lab-news", canonical=f"lab/n/{a.id}/")


def hub_html(labs, specs, counts, fmt_date) -> str:
    last = max((a.get("added") for a in labs), default="")
    newest = max((a.get("published") for a in labs), default="")
    tiles = "".join(
        f'<a class="cat-tile" href="s/{s["id"]}/"><span class="ci">{e(s["icon"])}</span>'
        f'<strong>{e(s["ar"])}</strong><small dir="ltr">{e(s["en"])}</small><small>{counts.get(s["id"], 0)} خبر</small></a>'
        for s in specs)
    kinds = "".join(f'<button type="button" class="chip" data-kind="{k}">{e(v)}</button>' for k, v in LAB_KIND.items())
    spec_opts = "".join(f'<option value="{s["id"]}">{e(s["ar"])}</option>' for s in specs)
    return f"""
<section class="hero small">
  <p class="kicker">قسم جديد في المكتبة</p>
  <h1>🧪 أخبار المختبرات الطبية العالمية</h1>
  <p class="lead">أخبار وأبحاث وإرشادات وتشريعات طب المختبرات من مصادر دولية موثوقة، منقولة إلى العربية مع المصطلح الإنجليزي، ومشروحة لأخصائيي المختبرات ومديريها. لكل خبر رابطه الأصلي، وتصنيفه، وتقدير لجودة دليله.</p>
  <p class="stats"><span>{len(labs)}</span> سجلاً في الأرشيف · أحدث خبر بتاريخ <span>{fmt_date(newest) if newest else '—'}</span> · آخر تحديث للأرشيف <span>{fmt_date(last) if last else '—'}</span></p>
</section>

<section class="lab-update" data-lab-update>
  <div class="lab-update-row">
    <button class="btn big" type="button" data-lab-run>⟳ تحديث أخبار المختبرات العالمية</button>
    <label>عدد الأخبار <select data-lab-batch><option>5</option><option>10</option><option selected>20</option><option>30</option><option>50</option></select></label>
    <label>النوع <select data-lab-mode><option value="latest">الأحدث</option><option value="backfill">أرشيف السنوات السابقة</option></select></label>
    <button class="btn ghost tiny" type="button" data-lab-settings>⚙ مفتاح التشغيل</button>
  </div>
  <div class="lab-status" data-lab-status aria-live="polite"></div>
  <details class="lab-howto">
    <summary>كيف يعمل هذا الزر؟</summary>
    <p>الموقع ثابت على GitHub Pages، فلا يحفظ أي مفتاح سري في صفحاته. يشغّل الزر سير العمل <code dir="ltr">{WORKFLOW}</code> في مستودع GitHub. يجمع سير العمل أحدث الأخبار المرشحة من المصادر المعتمدة (PubMed وخلاصات RSS الرسمية) ويستبعد المكرر منها. ثم يترجمها ويلخصها إذا كان السر <code dir="ltr">ANTHROPIC_API_KEY</code> مضبوطاً، ويحفظ كل ما نجح، ثم يعيد بناء الموقع. ولا يظهر العدد هنا إلا بعد أن يُحفظ المحتوى فعلاً في المستودع.</p>
    <p>لتشغيله من المتصفح يحتاج مالك المستودع إلى رمز وصول دقيق (fine-grained token) خاص بهذا المستودع، بصلاحيتين: <b>Actions: Read and write</b> و<b>Contents: Read-only</b>. يُحفظ الرمز في متصفحك هذا فقط (localStorage)، ولا يُرسل إلا إلى api.github.com.</p>
  </details>
</section>

<div class="filters" data-lab-filters>
  <div class="chips" data-kind-chips><button type="button" class="chip on" data-kind="">الكل</button>{kinds}</div>
  <div class="filter-row lab-filter-row">
    <select data-f-spec aria-label="التخصص"><option value="">كل التخصصات</option>{spec_opts}</select>
    <select data-f-src aria-label="المصدر"><option value="">كل المصادر</option></select>
    <select data-f-group aria-label="محور"><option value="">كل المحاور</option><option value="technology">التقنية</option><option value="quality">الجودة والاعتماد</option></select>
    <select data-f-period aria-label="التاريخ"><option value="">كل التواريخ</option><option value="30">آخر 30 يوماً</option><option value="90">آخر 3 أشهر</option><option value="365">آخر 12 شهراً</option></select>
    <select data-f-sort aria-label="الترتيب"><option value="new">الأحدث نشراً</option><option value="added">الأحدث إضافةً</option><option value="old">الأقدم نشراً</option></select>
    <input type="search" data-f-q placeholder="تصفية بكلمة (عربية أو إنجليزية، أو DOI، أو PMID)…" aria-label="تصفية">
  </div>
  <p class="muted small" data-f-count></p>
</div>
<div class="grid" data-lab-results><p class="empty">جارٍ تحميل الأرشيف…</p></div>
<div class="pager-row"><button class="btn ghost" data-lab-more hidden>عرض المزيد</button></div>

<section>
  <h2 class="sec-title">التخصصات</h2>
  <div class="cats">{tiles}</div>
</section>
<noscript><p class="muted center">التصفية تحتاج إلى JavaScript؛ يمكنك تصفح الأخبار من صفحات التخصصات أعلاه.</p></noscript>
"""


def build(SITE, layout, write, fmt_date) -> list:
    specs = load_specialties()
    specs_by_id = {s["id"]: s for s in specs}
    labs = sorted(load_labnews(), key=lambda a: (a.get("published"), a.id), reverse=True)
    counts: dict[str, int] = {}
    for a in labs:
        for sp in {a.get("specialty"), *a.get("specialties", [])}:
            counts[sp] = counts.get(sp, 0) + 1

    for a in labs:
        same = [x for x in labs if x.id != a.id and (x.get("specialty") == a.get("specialty"))][:4]
        write(SITE / "lab" / "n" / a.id / "index.html", build_news_page(a, specs_by_id, same, layout, fmt_date))

    for s in specs:
        items = [a for a in labs if s["id"] in {a.get("specialty"), *a.get("specialties", [])}]
        grid = "".join(lab_card(a, specs_by_id, "../../../", fmt_date) for a in items) or \
            '<p class="empty">لا توجد أخبار في هذا التخصص بعد، وستُضاف مع التحديثات القادمة.</p>'
        body = f"""
<section class="hero small">
  <p class="kicker"><a href="../../">أخبار المختبرات الطبية العالمية</a></p>
  <h1>{e(s['icon'])} {e(s['ar'])}</h1>
  <p class="lead muted" dir="ltr">{e(s['en'])}</p>
  <p class="muted">{len(items)} خبر · <a href="../../?spec={s['id']}">تصفية متقدمة ←</a></p>
</section>
<div class="grid">{grid}</div>"""
        write(SITE / "lab" / "s" / s["id"] / "index.html",
              layout(title=f"{s['ar']} — أخبار المختبرات", body=body, depth=3, page="lab-spec", canonical=f"lab/s/{s['id']}/"))

    write(SITE / "lab" / "index.html",
          layout(title="أخبار المختبرات الطبية العالمية", body=hub_html(labs, specs, counts, fmt_date), depth=1,
                 page="lab", canonical="lab/",
                 description="أخبار وأبحاث وإرشادات طب المختبرات العالمية بالعربية، مع المصدر الأصلي وتقدير جودة الدليل.",
                 head='<script src="../assets/lab.js" defer></script>'))

    index = {"generated": max((a.get("added") for a in labs), default=""), "total": len(labs),
             "repo": REPO, "workflow": WORKFLOW,
             "specialties": [{"id": s["id"], "ar": s["ar"], "en": s["en"], "icon": s["icon"], "group": s["group"]} for s in specs],
             "classes": {k: v[0] for k, v in LAB_CLASS.items()}, "kinds": LAB_KIND,
             "evidence": {k: list(v) for k, v in LAB_EVIDENCE.items()},
             "items": [record(a, specs_by_id) for a in labs]}
    write(SITE / "data" / "lab" / "index.json", json.dumps(index, ensure_ascii=False, separators=(",", ":")))
    return labs


def home_teaser(labs, specs, fmt_date) -> str:
    if not labs:
        return ""
    specs_by_id = {s["id"]: s for s in specs}
    cards = "".join(lab_card(a, specs_by_id, "", fmt_date) for a in labs[:4])
    return f"""
<section class="lab-teaser">
  <h2 class="sec-title">🧪 أخبار المختبرات الطبية العالمية <a class="more" href="lab/">الأرشيف كاملاً ({len(labs)}) ←</a></h2>
  <div class="grid">{cards}</div>
</section>"""
