/* الموسوعة الحية — discovery layer: theme, bookmarks, history, random, library browser, search. */
(() => {
  "use strict";
  const ROOT = document.body.dataset.root || "";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s = "") => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // ── storage (safe: may be unavailable) ──
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* ignore */ } },
  };
  const toast = (msg) => {
    const t = document.createElement("div"); t.className = "toast"; t.textContent = msg;
    document.body.appendChild(t); setTimeout(() => t.remove(), 1800);
  };

  // ── Arabic normalisation for fallback search ──
  const norm = (s = "") => s.replace(/[ً-ْٰ]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه")
    .replace(/ى/g, "ي").replace(/ـ/g, "").toLowerCase();

  // ── data ──
  let libP = null, catsP = null;
  const lib = () => (libP ||= fetch(ROOT + "data/library.json").then((r) => r.json()));
  const cats = () => (catsP ||= fetch(ROOT + "data/categories.json").then((r) => r.json()));

  const relCls = { established: "ok", mixed: "mixed", disputed: "warn", tradition: "warn", legend: "legend", unsupported: "bad" };
  const cardHTML = (a, C) => {
    const c = C.categories.find((x) => x.id === a.c) || {};
    return `<a class="acard" href="${ROOT}a/${a.id}/"><span class="acard-cat">${esc(c.icon || "")} ${esc(c.name || "")}</span>
      <h3>${esc(a.t)}</h3><p>${esc(a.s)}</p>
      <span class="acard-meta"><span class="rel rel-${relCls[a.r] || "warn"}">${esc(C.reliability[a.r] || "")}</span><span>${a.m} د قراءة</span></span></a>`;
  };

  // ── theme ──
  $$("[data-theme-toggle]").forEach((b) => b.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "light" ? "dark" : "light";
    document.documentElement.dataset.theme = next; store.set("enc-theme-v", 1);
    try { localStorage.setItem("enc-theme", next); } catch { /* ignore */ }
  }));

  // ── active nav ──
  const page = document.body.className.replace("page-", "");
  $$(".topnav [data-nav]").forEach((a) => a.classList.toggle("on", a.dataset.nav === page));

  // ── random article ──
  const goRandom = async (ev) => {
    if (ev) ev.preventDefault();
    try {
      const L = await lib(); const seen = new Set(store.get("enc-history", []).map((h) => h.id));
      const pool = L.articles.filter((a) => !seen.has(a.id)); const list = pool.length ? pool : L.articles;
      const pick = list[Math.floor(Math.random() * list.length)];
      if (pick) location.href = ROOT + "a/" + pick.id + "/";
    } catch { location.href = ROOT + "library/"; }
  };
  $$("[data-random]").forEach((a) => a.addEventListener("click", goRandom));
  if (page === "random") goRandom();

  // ── article page: progress, history, bookmark, share ──
  const art = $("[data-article-id]");
  if (art) {
    const id = art.dataset.articleId, title = art.dataset.articleTitle;
    const bar = $(".progress span");
    const onScroll = () => {
      const h = document.documentElement; const max = h.scrollHeight - h.clientHeight;
      if (bar) bar.style.width = (max > 0 ? (h.scrollTop / max) * 100 : 0) + "%";
    };
    addEventListener("scroll", onScroll, { passive: true }); onScroll();

    const hist = store.get("enc-history", []).filter((h) => h.id !== id);
    hist.unshift({ id, t: title, at: Date.now() }); store.set("enc-history", hist.slice(0, 200));
    const counts = store.get("enc-reads", {}); counts[id] = (counts[id] || 0) + 1; store.set("enc-reads", counts);

    const bm = $("[data-bookmark]");
    const isBm = () => store.get("enc-bookmarks", []).includes(id);
    const paint = () => { bm.textContent = isBm() ? "★ محفوظ في مكتبتي" : "☆ احفظ في مكتبتي"; bm.classList.toggle("on", isBm()); };
    if (bm) {
      paint();
      bm.addEventListener("click", () => {
        let b = store.get("enc-bookmarks", []);
        b = isBm() ? b.filter((x) => x !== id) : [id, ...b];
        store.set("enc-bookmarks", b); paint(); toast(isBm() ? "حُفظ في مكتبتك" : "أُزيل من المحفوظات");
      });
    }
    const sh = $("[data-share]");
    if (sh) sh.addEventListener("click", async () => {
      try {
        if (navigator.share) await navigator.share({ title, url: location.href });
        else { await navigator.clipboard.writeText(location.href); toast("نُسخ الرابط"); }
      } catch { /* cancelled */ }
    });
  }

  // ── home: continue reading ──
  const cont = $("#continue");
  if (cont) {
    const hist = store.get("enc-history", []).slice(0, 4);
    if (hist.length) Promise.all([lib(), cats()]).then(([L, C]) => {
      const m = new Map(L.articles.map((a) => [a.id, a]));
      const items = hist.map((h) => m.get(h.id)).filter(Boolean);
      if (items.length) { $("[data-history-cards]", cont).innerHTML = items.map((a) => cardHTML(a, C)).join(""); cont.hidden = false; }
    }).catch(() => {});
  }

  // ── me page ──
  if (page === "me") Promise.all([lib(), cats()]).then(([L, C]) => {
    const m = new Map(L.articles.map((a) => [a.id, a]));
    const fill = (sel, ids, empty) => {
      const items = ids.map((i) => m.get(i)).filter(Boolean);
      $(sel).innerHTML = items.length ? items.map((a) => cardHTML(a, C)).join("") : `<p class="empty">${empty}</p>`;
    };
    const draw = () => {
      fill("[data-bookmarks]", store.get("enc-bookmarks", []), "لم تحفظ أي مقال بعد. اضغط «احفظ في مكتبتي» في أي مقال.");
      const reads = store.get("enc-reads", {});
      fill("[data-most]", Object.keys(reads).sort((a, b) => reads[b] - reads[a]).slice(0, 8), "ابدأ القراءة لتظهر هنا المقالات التي تعود إليها أكثر.");
      fill("[data-history]", store.get("enc-history", []).map((h) => h.id).slice(0, 40), "سجل القراءة فارغ.");
    };
    draw();
    $("[data-clear-history]").addEventListener("click", () => { store.set("enc-history", []); store.set("enc-reads", {}); draw(); });
  });

  // ── library browser ──
  const libBox = $("[data-library]");
  if (libBox) Promise.all([lib(), cats()]).then(([L, C]) => {
    const q = new URLSearchParams(location.search);
    const st = { cat: q.get("cat") || "", sub: q.get("sub") || "", rel: q.get("rel") || "", sort: q.get("sort") || "new", text: q.get("q") || "", shown: 24 };
    const counts = {}; L.articles.forEach((a) => (counts[a.c] = (counts[a.c] || 0) + 1));
    const chips = $("[data-cat-chips]"), subSel = $("[data-sub]"), relSel = $("[data-rel]"), sortSel = $("[data-sort]"), txt = $("[data-filter]");
    chips.innerHTML = `<button class="chip" data-c="">الكل <b>${L.count}</b></button>` +
      C.categories.map((c) => `<button class="chip" data-c="${c.id}">${esc(c.icon || "")} ${esc(c.name)} <b>${counts[c.id] || 0}</b></button>`).join("");
    relSel.innerHTML += Object.entries(C.reliability).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    const fillSubs = () => {
      const c = C.categories.find((x) => x.id === st.cat);
      subSel.innerHTML = `<option value="">كل الفروع</option>` + (c ? c.subcategories.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join("") : "");
      subSel.disabled = !c; subSel.value = st.sub;
    };
    const apply = () => {
      const t = norm(st.text.trim());
      let list = L.articles.filter((a) => (!st.cat || a.c === st.cat) && (!st.sub || a.sc === st.sub) && (!st.rel || a.r === st.rel) &&
        (!t || norm(a.t + " " + a.s + " " + a.k.join(" ")).includes(t)));
      if (st.sort === "old") list = list.slice().reverse();
      if (st.sort === "az") list = list.slice().sort((a, b) => a.t.localeCompare(b.t, "ar"));
      $$(".chip", chips).forEach((b) => b.classList.toggle("on", b.dataset.c === st.cat));
      $("[data-count]").textContent = `${list.length} مقال`;
      $("[data-results]").innerHTML = list.slice(0, st.shown).map((a) => cardHTML(a, C)).join("") || `<p class="empty">لا توجد مقالات تطابق هذا الاختيار.</p>`;
      $("[data-more]").hidden = list.length <= st.shown;
      const p = new URLSearchParams(); ["cat", "sub", "rel"].forEach((k) => st[k] && p.set(k, st[k])); if (st.sort !== "new") p.set("sort", st.sort); if (st.text) p.set("q", st.text);
      history.replaceState(null, "", "?" + p.toString());
    };
    chips.addEventListener("click", (ev) => { const b = ev.target.closest("[data-c]"); if (!b) return; st.cat = b.dataset.c; st.sub = ""; st.shown = 24; fillSubs(); apply(); });
    subSel.addEventListener("change", () => { st.sub = subSel.value; st.shown = 24; apply(); });
    relSel.addEventListener("change", () => { st.rel = relSel.value; st.shown = 24; apply(); });
    sortSel.addEventListener("change", () => { st.sort = sortSel.value; apply(); });
    txt.addEventListener("input", () => { st.text = txt.value; st.shown = 24; apply(); });
    $("[data-more]").addEventListener("click", () => { st.shown += 24; apply(); });
    relSel.value = st.rel; sortSel.value = st.sort; txt.value = st.text; fillSubs(); apply();
  });

  // ── search: Pagefind full-text, with JSON fallback ──
  const sBox = $("[data-search-results]");
  if (sBox) {
    const form = $("[data-search-form]"), input = $("input", form), status = $("[data-search-status]");
    let pf = null;
    const loadPF = async () => {
      if (pf !== null) return pf;
      try { pf = await import(ROOT + "pagefind/pagefind.js"); await pf.options({ excerptLength: 26 }); } catch { pf = false; }
      return pf;
    };
    const run = async (q) => {
      q = q.trim(); history.replaceState(null, "", q ? "?q=" + encodeURIComponent(q) : location.pathname);
      if (!q) { sBox.innerHTML = ""; status.textContent = ""; return; }
      status.textContent = "جارٍ البحث…";
      const P = await loadPF();
      if (P) {
        const res = await P.search(q);
        const data = await Promise.all(res.results.slice(0, 30).map((r) => r.data()));
        status.textContent = `${res.results.length} نتيجة (بحث في النص الكامل)`;
        sBox.innerHTML = data.map((d) => `<a class="sresult" href="${d.url}"><h3>${esc(d.meta.title || "")}</h3><p>${d.excerpt}</p></a>`).join("") ||
          `<p class="empty">لا نتائج لـ «${esc(q)}». جرّب كلمة أخرى أو <a href="${ROOT}random/" data-random>مقالاً عشوائياً</a>.</p>`;
      } else {
        const [L] = await Promise.all([lib()]);
        const terms = norm(q).split(/\s+/).filter(Boolean);
        const scored = L.articles.map((a) => {
          const T = norm(a.t), S = norm(a.s), K = norm(a.k.join(" "));
          let sc = 0; for (const t of terms) { if (T.includes(t)) sc += 5; if (K.includes(t)) sc += 3; if (S.includes(t)) sc += 1; }
          return { a, sc };
        }).filter((x) => x.sc > 0).sort((x, y) => y.sc - x.sc);
        status.textContent = `${scored.length} نتيجة (بحث في العناوين والملخصات)`;
        sBox.innerHTML = scored.map(({ a }) => `<a class="sresult" href="${ROOT}a/${a.id}/"><h3>${esc(a.t)}</h3><p>${esc(a.s)}</p></a>`).join("") ||
          `<p class="empty">لا نتائج لـ «${esc(q)}».</p>`;
      }
    };
    let timer;
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => run(input.value), 250); });
    form.addEventListener("submit", (ev) => { ev.preventDefault(); run(input.value); });
    const q0 = new URLSearchParams(location.search).get("q") || ""; input.value = q0; if (q0) run(q0);
  }
})();
