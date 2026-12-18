/* الموسوعة الحية — discovery layer.
   Data comes from sharded indexes (data/lib/meta.json + 50-article chunks), so the page never
   downloads every article at once. Article bodies are separate static pages, loaded only on click. */
(() => {
  "use strict";
  const ROOT = document.body.dataset.root || "";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s = "") => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage full/blocked */ } },
  };
  const toast = (msg, ms = 2200) => {
    const t = document.createElement("div"); t.className = "toast"; t.setAttribute("role", "status"); t.textContent = msg;
    document.body.appendChild(t); setTimeout(() => t.remove(), ms);
  };
  const norm = (s = "") => s.replace(/[ً-ْٰ]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي").replace(/ـ/g, "").toLowerCase();
  const pad = (i) => String(i).padStart(4, "0");

  // ── data layer (cached per page load; HTTP cache does the rest) ──
  let metaP = null; const chunkP = new Map();
  const meta = () => (metaP ||= fetch(ROOT + "data/lib/meta.json").then((r) => r.json()));
  const getJSON = (url) => { if (!chunkP.has(url)) chunkP.set(url, fetch(url).then((r) => (r.ok ? r.json() : []))); return chunkP.get(url); };
  const chunk = (i) => getJSON(`${ROOT}data/lib/all-${pad(i)}.json`);
  const catChunk = (c, i) => getJSON(`${ROOT}data/lib/cat/${c}-${pad(i)}.json`);

  const relCls = { established: "ok", mixed: "mixed", disputed: "warn", tradition: "warn", legend: "legend", unsupported: "bad" };
  const cardHTML = (a, M, extra = "") => {
    const c = M.categories.find((x) => x.id === a.c) || {};
    const ink = [...String(a.c || "")].reduce((n, ch) => n + ch.charCodeAt(0), 0) % 6;
    return `<a class="acard${extra}" data-ink="${ink}" href="${ROOT}a/${a.id}/" data-id="${esc(a.id)}"><span class="acard-cat">${esc(c.icon || "")} ${esc(c.name || "")}</span>
      <h3>${esc(a.t)}</h3><p>${esc(a.s || "")}</p>
      <span class="acard-meta"><span class="rel rel-${relCls[a.r] || "warn"}">${esc(M.reliability[a.r] || "")}</span><span>${a.m || 1} د قراءة</span></span></a>`;
  };

  // ── on phones the article contents start folded so the text comes first ──
  if (matchMedia("(max-width: 900px)").matches) $$("details.toc-box").forEach((d) => { d.open = false; });
  $$("details.toc-box a").forEach((a) => a.addEventListener("click", () => { const d = a.closest("details"); if (matchMedia("(max-width: 900px)").matches) d.open = false; }));

  // ── theme ──
  $$("[data-theme-toggle]").forEach((b) => b.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("enc-theme", next); } catch { /* ignore */ }
  }));
  const page = document.body.className.replace("page-", "");
  $$(".topnav [data-nav]").forEach((a) => a.classList.toggle("on", a.dataset.nav === page));

  // ── random article (whole inventory: random chunk → random item) ──
  const randomPicks = async (n, exclude = new Set()) => {
    const M = await meta(); const out = []; const tried = new Set();
    let guard = 0;
    while (out.length < n && guard++ < n * 6 && tried.size < M.total) {
      const ch = await chunk(Math.floor(Math.random() * M.chunks));
      const a = ch[Math.floor(Math.random() * ch.length)];
      if (!a || tried.has(a.id)) continue;
      tried.add(a.id);
      if (!exclude.has(a.id)) out.push(a);
    }
    return out;
  };
  const goRandom = async (ev) => {
    if (ev) ev.preventDefault();
    try {
      const read = new Set(store.get("enc-history", []).map((h) => h.id));
      const [a] = (await randomPicks(1, read)).concat(await randomPicks(1));
      if (a) location.href = ROOT + "a/" + a.id + "/";
    } catch { location.href = ROOT + "library/"; }
  };
  $$("[data-random]").forEach((a) => a.addEventListener("click", goRandom));
  if (page === "random") goRandom();

  // ── article page: progress, history, bookmark, share ──
  const art = $("[data-article-id]");
  if (art) {
    const rec = JSON.parse(art.dataset.rec || "{}"); const id = rec.id || art.dataset.articleId;
    const bar = $(".progress span");
    const onScroll = () => { const h = document.documentElement; const max = h.scrollHeight - h.clientHeight; if (bar) bar.style.width = (max > 0 ? (h.scrollTop / max) * 100 : 0) + "%"; };
    addEventListener("scroll", onScroll, { passive: true }); onScroll();
    const hist = store.get("enc-history", []).filter((h) => h.id !== id);
    hist.unshift({ ...rec, at: Date.now() }); store.set("enc-history", hist.slice(0, 300));
    const counts = store.get("enc-reads", {}); counts[id] = (counts[id] || 0) + 1; store.set("enc-reads", counts);
    const bm = $("[data-bookmark]");
    const list = () => store.get("enc-bm", []);
    const isBm = () => list().some((x) => x.id === id);
    const paint = () => { bm.textContent = isBm() ? "★ محفوظ في مكتبتي" : "☆ احفظ في مكتبتي"; bm.classList.toggle("on", isBm()); };
    if (bm) {
      paint();
      bm.addEventListener("click", () => {
        const b = isBm() ? list().filter((x) => x.id !== id) : [rec, ...list()];
        store.set("enc-bm", b); paint(); toast(isBm() ? "حُفظ في مكتبتك" : "أُزيل من المحفوظات");
      });
    }
    const sh = $("[data-share]");
    if (sh) sh.addEventListener("click", async () => {
      try { if (navigator.share) await navigator.share({ title: rec.t, url: location.href }); else { await navigator.clipboard.writeText(location.href); toast("نُسخ الرابط"); } } catch { /* cancelled */ }
    });
  }

  // ── home: continue reading (records stored at visit time, no lookup needed) ──
  const cont = $("#continue");
  if (cont) {
    const hist = store.get("enc-history", []).filter((h) => h.t).slice(0, 4);
    if (hist.length) meta().then((M) => { $("[data-history-cards]", cont).innerHTML = hist.map((a) => cardHTML(a, M)).join(""); cont.hidden = false; }).catch(() => {});
  }

  // ── me page ──
  if (page === "me") meta().then((M) => {
    const fill = (sel, items, empty) => { $(sel).innerHTML = items.length ? items.map((a) => cardHTML(a, M)).join("") : `<p class="empty">${empty}</p>`; };
    const draw = () => {
      const hist = store.get("enc-history", []).filter((h) => h.t);
      fill("[data-bookmarks]", store.get("enc-bm", []), "لم تحفظ أي مقال بعد. اضغط «احفظ في مكتبتي» في أي مقال.");
      const reads = store.get("enc-reads", {}); const byId = new Map(hist.map((h) => [h.id, h]));
      fill("[data-most]", Object.keys(reads).sort((a, b) => reads[b] - reads[a]).map((i) => byId.get(i)).filter(Boolean).slice(0, 8), "ابدأ القراءة لتظهر هنا المقالات التي تعود إليها أكثر.");
      fill("[data-history]", hist.slice(0, 60), "سجل القراءة فارغ.");
    };
    draw();
    $("[data-clear-history]").addEventListener("click", () => { store.set("enc-history", []); store.set("enc-reads", {}); draw(); });
  });

  /* ── THE LIBRARY STREAM: «تحديث المكتبة وجلب المزيد» ──
     Each click appends up to 50 articles this visitor has not been shown yet, taken from the
     permanent inventory (newest first, then older). Nothing already shown is removed or replaced.
     State is kept per browser: which articles were shown (and from which chunk), plus scroll position. */
  const stream = $("[data-stream]");
  if (stream) (async () => {
    const M = await meta();
    const grid = $("[data-stream-grid]", stream), status = $("[data-stream-status]", stream), counters = $("[data-stream-counters]", stream);
    const KEY = "enc-stream-v1";
    const st = Object.assign({ shown: [], known: 0, cursor: null, y: 0 }, store.get(KEY, {}));
    // shown: [[chunkIndex, id], ...]  known: chunk count at last refresh  cursor: next older chunk to scan
    const shownSet = new Set(st.shown.map((x) => x[1]));
    const loaded = [];   // records currently rendered (also the local search index)
    const save = () => store.set(KEY, st);

    const paintCounters = () => {
      const per = {}; loaded.forEach((a) => (per[a.c] = (per[a.c] || 0) + 1));
      counters.innerHTML = M.categories.filter((c) => per[c.id]).map((c) =>
        `<a class="chip" href="${ROOT}c/${c.id}/">${esc(c.icon)} ${esc(c.name)} <b>${per[c.id]}</b><small>/${M.cats[c.id] || 0}</small></a>`).join("");
      status.innerHTML = `تصفّحتَ <b>${loaded.length}</b> من أصل <b>${M.total}</b> مقالاً في المكتبة` +
        (loaded.length >= M.total ? " · رأيت المكتبة كلها، وتُضاف إليها مقالات جديدة باستمرار." : "");
    };
    const render = (items, fresh) => {
      const html = items.map((a) => cardHTML(a, M, fresh ? " fresh" : "")).join("");
      grid.insertAdjacentHTML("beforeend", html);
      loaded.push(...items); paintCounters();
    };

    // restore what this visitor already pulled in, in the same order
    if (st.shown.length) {
      const need = [...new Set(st.shown.map((x) => x[0]))];
      const maps = new Map(await Promise.all(need.map(async (i) => [i, new Map((await chunk(i)).map((a) => [a.id, a]))])));
      render(st.shown.map(([i, id]) => maps.get(i)?.get(id)).filter(Boolean), false);
      if (st.y) requestAnimationFrame(() => scrollTo(0, st.y));
    } else {
      paintCounters();
    }

    let busy = false;
    const fetchMore = async (want = 50) => {
      const read = new Set(store.get("enc-history", []).map((h) => h.id));
      const picked = [];
      const take = (i, items) => {
        for (let k = items.length - 1; k >= 0 && picked.length < want; k--) {  // newest first inside a chunk
          const a = items[k];
          if (!shownSet.has(a.id) && !read.has(a.id)) { picked.push([i, a]); shownSet.add(a.id); }
        }
      };
      // 1) chunks that are new (or grew) since this visitor's last refresh
      const from = Math.max(0, (st.known || 0) - 1);
      for (let i = M.chunks - 1; i >= from && picked.length < want; i--) take(i, await chunk(i));
      if (st.cursor === null) st.cursor = Math.max(0, from - 1);
      // 2) then continue backwards through older chunks
      while (picked.length < want && st.cursor >= 0 && st.cursor < from) { take(st.cursor, await chunk(st.cursor)); if (picked.length < want) st.cursor--; }
      // 3) finally, articles the visitor read elsewhere but never saw in this stream
      if (picked.length < want) for (let i = M.chunks - 1; i >= 0 && picked.length < want; i--) {
        for (const a of (await chunk(i)).slice().reverse()) if (!shownSet.has(a.id) && picked.length < want) { picked.push([i, a]); shownSet.add(a.id); }
      }
      st.known = M.chunks;
      return picked;
    };

    const refreshBtn = $("[data-refresh]", stream), discoverBtn = $("[data-discover]", stream);
    refreshBtn.addEventListener("click", async () => {
      if (busy) return; busy = true; refreshBtn.disabled = true; refreshBtn.textContent = "جارٍ الجلب…";
      try {
        const picked = await fetchMore(50);
        if (picked.length) {
          const firstNew = grid.children.length;
          st.shown.push(...picked.map(([i, a]) => [i, a.id])); save();
          render(picked.map((x) => x[1]), true);
          toast(`✓ أُضيفت إلى مكتبتك مقالات جديدة: ${picked.length}`);
          grid.children[firstNew]?.scrollIntoView({ behavior: "smooth", block: "start" });
        } else {
          toast("رأيت كل مقالات المكتبة حتى الآن. تُضاف إليها مقالات جديدة باستمرار، فعُد لاحقاً.", 3500);
        }
      } catch { toast("تعذّر جلب المقالات، تحقق من الاتصال وحاول مجدداً."); }
      busy = false; refreshBtn.disabled = false; refreshBtn.textContent = "⟳ تحديث المكتبة وجلب المزيد";
    });
    discoverBtn.addEventListener("click", async () => {
      if (busy) return; busy = true; discoverBtn.disabled = true;
      try {
        const picks = await randomPicks(12, shownSet);
        if (picks.length) {
          const firstNew = grid.children.length;
          const idx = new Map(); // remember the chunk of each pick for restore
          for (let i = 0; i < M.chunks; i++) { const ch = await chunk(i); ch.forEach((a) => idx.set(a.id, i)); if (picks.every((p) => idx.has(p.id))) break; }
          picks.forEach((a) => { shownSet.add(a.id); st.shown.push([idx.get(a.id) ?? 0, a.id]); }); save();
          render(picks, true); toast(`✦ مقالات عشوائية من أنحاء المكتبة: ${picks.length}`);
          grid.children[firstNew]?.scrollIntoView({ behavior: "smooth", block: "start" });
        } else toast("لم يبقَ مقال لم تره. أحسنت!");
      } catch { toast("تعذّر الاكتشاف الآن."); }
      busy = false; discoverBtn.disabled = false;
    });
    $("[data-stream-reset]", stream)?.addEventListener("click", () => {
      if (!confirm("مسح ما تصفّحته في هذا القسم والبدء من جديد؟")) return;
      store.set(KEY, {}); location.reload();
    });
    let t; addEventListener("scroll", () => { clearTimeout(t); t = setTimeout(() => { st.y = scrollY; save(); }, 300); }, { passive: true });
    if (!st.shown.length) refreshBtn.click();   // first visit: show the first 50 straight away
  })();

  // ── library browser: filters + infinite scroll over chunk files ──
  const libBox = $("[data-library]");
  if (libBox) meta().then((M) => {
    const q = new URLSearchParams(location.search);
    const st = { cat: q.get("cat") || "", sub: q.get("sub") || "", rel: q.get("rel") || "", sort: q.get("sort") || "new", text: q.get("q") || "" };
    const chips = $("[data-cat-chips]"), subSel = $("[data-sub]"), relSel = $("[data-rel]"), sortSel = $("[data-sort]"), txt = $("[data-filter]");
    const results = $("[data-results]"), more = $("[data-more]"), count = $("[data-count]");
    chips.innerHTML = `<button class="chip" data-c="">الكل <b>${M.total}</b></button>` +
      M.categories.map((c) => `<button class="chip" data-c="${c.id}">${esc(c.icon || "")} ${esc(c.name)} <b>${M.cats[c.id] || 0}</b></button>`).join("");
    relSel.innerHTML += Object.entries(M.reliability).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    const fillSubs = () => {
      const c = M.categories.find((x) => x.id === st.cat);
      subSel.innerHTML = `<option value="">كل الفروع</option>` + (c ? c.subcategories.map((s) => `<option value="${s.id}">${esc(s.name)} (${M.subs[c.id + "/" + s.id] || 0})</option>`).join("") : "");
      subSel.disabled = !c; subSel.value = st.sub;
    };
    let gen = 0, srcList = [], srcPos = 0, buf = [], shown = 0, done = false;
    const sources = () => {
      const n = st.cat ? (M.catChunks[st.cat] || 0) : M.chunks;
      const list = [...Array(n).keys()].map((i) => () => (st.cat ? catChunk(st.cat, i) : chunk(i)));
      return st.sort === "old" ? list : list.reverse();
    };
    const match = (a) => (!st.sub || a.sc === st.sub) && (!st.rel || a.r === st.rel) &&
      (!st.text || norm(a.t + " " + a.s + " " + a.k.join(" ")).includes(norm(st.text.trim())));
    const page24 = async (g) => {
      const out = [];
      while (out.length < 24) {
        if (buf.length) { const a = buf.shift(); if (match(a)) out.push(a); continue; }
        if (srcPos >= srcList.length) { done = true; break; }
        const items = await srcList[srcPos++](); if (g !== gen) return null;
        buf = st.sort === "old" ? items.slice() : items.slice().reverse();
      }
      return out;
    };
    const loadMore = async () => {
      const g = gen; more.disabled = true;
      const items = await page24(g); if (items === null) return;
      if (st.sort === "az") items.sort((a, b) => a.t.localeCompare(b.t, "ar"));
      results.insertAdjacentHTML("beforeend", items.map((a) => cardHTML(a, M)).join(""));
      shown += items.length;
      if (!shown && done) results.innerHTML = `<p class="empty">لا توجد مقالات تطابق هذا الاختيار.</p>`;
      const total = st.cat ? (st.sub ? M.subs[st.cat + "/" + st.sub] : M.cats[st.cat]) : M.total;
      count.textContent = (st.rel || st.text) ? `يُعرض ${shown} مقال مطابق` : `يُعرض ${shown} من ${total || 0} مقال`;
      more.hidden = done; more.disabled = false;
    };
    const reset = () => {
      gen++; srcList = sources(); srcPos = 0; buf = []; shown = 0; done = false; results.innerHTML = "";
      $$(".chip", chips).forEach((b) => b.classList.toggle("on", b.dataset.c === st.cat));
      const p = new URLSearchParams(); ["cat", "sub", "rel"].forEach((k) => st[k] && p.set(k, st[k])); if (st.sort !== "new") p.set("sort", st.sort); if (st.text) p.set("q", st.text);
      history.replaceState(null, "", "?" + p.toString());
      loadMore();
    };
    chips.addEventListener("click", (ev) => { const b = ev.target.closest("[data-c]"); if (!b) return; st.cat = b.dataset.c; st.sub = ""; fillSubs(); reset(); });
    subSel.addEventListener("change", () => { st.sub = subSel.value; reset(); });
    relSel.addEventListener("change", () => { st.rel = relSel.value; reset(); });
    sortSel.addEventListener("change", () => { st.sort = sortSel.value; reset(); });
    let tt; txt.addEventListener("input", () => { clearTimeout(tt); tt = setTimeout(() => { st.text = txt.value; reset(); }, 250); });
    more.addEventListener("click", loadMore);
    if ("IntersectionObserver" in window) new IntersectionObserver((es) => { if (es[0].isIntersecting && !more.hidden && !more.disabled) loadMore(); }, { rootMargin: "600px" }).observe(more);
    relSel.value = st.rel; sortSel.value = st.sort; txt.value = st.text; fillSubs(); reset();
  });

  // ── search: Pagefind full-text index, with a chunk-scan fallback ──
  const sBox = $("[data-search-results]");
  if (sBox) {
    const form = $("[data-search-form]"), input = $("input", form), status = $("[data-search-status]");
    let pf = null;
    const loadPF = async () => {
      if (pf !== null) return pf;
      try { pf = await import(ROOT + "pagefind/pagefind.js"); await pf.options({ excerptLength: 26 }); } catch { pf = false; }
      return pf;
    };
    let runId = 0;
    const run = async (q) => {
      const my = ++runId; q = q.trim();
      history.replaceState(null, "", q ? "?q=" + encodeURIComponent(q) : location.pathname);
      if (!q) { sBox.innerHTML = ""; status.textContent = ""; return; }
      status.textContent = "جارٍ البحث…";
      const P = await loadPF();
      if (P) {
        const res = await P.debouncedSearch(q, {}, 150); if (!res || my !== runId) return;
        const data = await Promise.all(res.results.slice(0, 40).map((r) => r.data())); if (my !== runId) return;
        status.textContent = `${res.results.length} نتيجة في النص الكامل لكل المقالات`;
        sBox.innerHTML = data.map((d) => `<a class="sresult" href="${d.url}"><h3>${esc(d.meta.title || "")}</h3><p>${d.excerpt}</p></a>`).join("") ||
          `<p class="empty">لا نتائج لـ «${esc(q)}». جرّب كلمة أخرى أو <a href="${ROOT}random/" data-random>مقالاً عشوائياً</a>.</p>`;
      } else {
        const M = await meta(); const terms = norm(q).split(/\s+/).filter(Boolean); const hits = [];
        for (let i = 0; i < M.chunks; i++) {
          for (const a of await chunk(i)) {
            const T = norm(a.t), S = norm(a.s), K = norm(a.k.join(" ")); let sc = 0;
            let all = true;
            for (const t of terms) { const h = (T.includes(t) ? 5 : 0) + (K.includes(t) ? 3 : 0) + (S.includes(t) ? 1 : 0); if (!h) all = false; sc += h; }
            if (sc && all) hits.push({ a, sc });
          }
          if (my !== runId) return;
        }
        hits.sort((x, y) => y.sc - x.sc);
        status.textContent = `${hits.length} نتيجة (في العناوين والملخصات)`;
        sBox.innerHTML = hits.slice(0, 60).map(({ a }) => `<a class="sresult" href="${ROOT}a/${a.id}/"><h3>${esc(a.t)}</h3><p>${esc(a.s)}</p></a>`).join("") || `<p class="empty">لا نتائج لـ «${esc(q)}».</p>`;
      }
    };
    let timer;
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => run(input.value), 200); });
    form.addEventListener("submit", (ev) => { ev.preventDefault(); run(input.value); });
    const q0 = new URLSearchParams(location.search).get("q") || ""; input.value = q0; if (q0) run(q0);
  }
})();
