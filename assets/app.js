(() => {
  "use strict";
  const ROOT = window.ENC_ROOT || "";
  const $ = (s) => document.querySelector(s);
  const esc = (s = "") => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const ICONS = {
    culture: "✦", history: "⏳", religion: "☪", science: "⚛", literature: "✒",
    custom: "🎭", folk: "📜", geography: "🧭", quiz: "❓", impress: "💡"
  };

  let index = [];        // newest first
  let current = -1;

  const fmtDate = (iso) => {
    try {
      return new Date(iso + "T12:00:00").toLocaleDateString("ar-JO", { weekday: "long", year: "numeric", month: "long", day: "numeric" });
    } catch { return iso; }
  };

  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(url + " " + r.status);
    return r.json();
  }

  function sourcesHTML(list) {
    if (!list || !list.length) return "";
    return `<details class="sources"><summary>المصادر (${list.length})</summary><ul>${
      list.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a></li>`).join("")
    }</ul></details>`;
  }

  function sectionHTML(s, i) {
    const id = "s" + (i + 1);
    const body = (s.body || []).map((p) => `<p>${esc(p)}</p>`).join("");
    const quote = s.quote ? `<blockquote class="quote">${esc(s.quote)}</blockquote>` : "";
    const surprise = s.surprise ? `<div class="callout surprise"><b>المفاجأة</b>${esc(s.surprise)}</div>` : "";
    const why = s.why ? `<div class="callout why"><b>لماذا تستحق أن تعرفها؟</b>${esc(s.why)}</div>` : "";
    const more = s.article ? `<a class="read-more" href="${ROOT}a/${esc(s.article)}/">اقرأ المقال الكامل في المكتبة ←</a>` : "";
    const take = s.takeaway ? `<div class="takeaway"><span class="ic">🗝</span><p>${esc(s.takeaway)}</p><button class="copy" data-copy="${esc(s.takeaway)}">نسخ</button></div>` : "";
    const status = s.status ? `<span class="status">${esc(s.status)}</span>` : "";

    let quiz = "";
    if (s.type === "quiz" && s.options) {
      quiz = `<div class="quiz-options" data-answer="${Number(s.answer)}">${
        s.options.map((o, k) => `<button data-k="${k}">${esc(o)}</button>`).join("")
      }</div><div class="quiz-result"><div class="callout why"><b>الشرح</b>${esc(s.explanation || "")}</div></div>`;
    }

    return `<article class="card" id="${id}">
      <div class="card-top"><span class="badge">${ICONS[s.type] || "✦"} ${esc(s.label || "")}</span>${status}</div>
      <h2>${esc(s.title)}</h2>
      ${body}${quote}${quiz}${surprise}${why}${take}${more}
      ${sourcesHTML(s.sources)}
    </article>`;
  }

  function render(dose) {
    $("#kicker").textContent = `الجرعة رقم ${dose.number}`;
    $("#doseTitle").textContent = dose.title;
    $("#doseIntro").textContent = dose.intro || "";
    $("#doseDate").textContent = fmtDate(dose.date) + (dose.edition ? " · " + dose.edition : "");
    document.title = `${dose.title} — الموسوعة الحية`;

    $("#toc").innerHTML = dose.sections.map((s, i) =>
      `<li><a href="#s${i + 1}">${ICONS[s.type] || "✦"} ${esc(s.label)}</a></li>`).join("");
    $("#sections").innerHTML = dose.sections.map(sectionHTML).join("");

    $("#prevBtn").disabled = current >= index.length - 1;
    $("#nextBtn").disabled = current <= 0;
    document.querySelectorAll(".archive-list button").forEach((b) => b.classList.toggle("on", b.dataset.date === (index[current].id || index[current].date)));
    reveal();
  }

  function reveal() {
    const cards = document.querySelectorAll(".card");
    if (!("IntersectionObserver" in window)) { cards.forEach((c) => c.classList.add("in")); return; }
    const io = new IntersectionObserver((es) => es.forEach((e) => {
      if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
    }), { threshold: 0.08 });
    cards.forEach((c) => io.observe(c));
  }

  async function open(i, push = true) {
    if (i < 0 || i >= index.length) return;
    current = i;
    const entry = index[i];
    try {
      const dose = await getJSON(`${ROOT}data/doses/${entry.file || entry.date + ".json"}`);
      render(dose);
      if (push) history.replaceState(null, "", i === 0 ? "./" : `?d=${entry.id || entry.date}`);
      window.scrollTo({ top: 0 });
    } catch (e) {
      $("#sections").innerHTML = `<p class="empty">تعذّر تحميل هذه الجرعة.</p>`;
    }
  }

  function buildArchive() {
    $("#archiveCount").textContent = index.length;
    const draw = (q = "") => {
      const term = q.trim();
      $("#archiveList").innerHTML = index
        .map((d, i) => ({ d, i }))
        .filter(({ d }) => !term || (d.title + " " + (d.topics || []).join(" ")).includes(term))
        .map(({ d, i }) => `<li><button data-i="${i}" data-date="${d.id || d.date}"><span class="n">#${d.number}</span>${esc(d.title)}<small>${fmtDate(d.date)}</small></button></li>`)
        .join("") || `<li class="muted">لا نتائج</li>`;
    };
    draw();
    $("#archiveSearch").addEventListener("input", (e) => draw(e.target.value));
    $("#archiveList").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-i]");
      if (b) { toggleArchive(false); open(Number(b.dataset.i)); }
    });
  }

  function toggleArchive(show) {
    $("#archive").hidden = !show;
    $("#archiveBtn").setAttribute("aria-expanded", String(show));
    if (show) $("#archiveSearch").focus();
  }

  document.addEventListener("click", (e) => {
    const opt = e.target.closest(".quiz-options button");
    if (opt) {
      const box = opt.parentElement, ans = Number(box.dataset.answer);
      box.querySelectorAll("button").forEach((b) => {
        b.disabled = true;
        if (Number(b.dataset.k) === ans) b.classList.add("right");
      });
      if (Number(opt.dataset.k) !== ans) opt.classList.add("wrong");
      box.nextElementSibling.classList.add("show");
    }
    const cp = e.target.closest(".copy");
    if (cp && navigator.clipboard) {
      navigator.clipboard.writeText(cp.dataset.copy).then(() => { cp.textContent = "✓ نُسخت"; setTimeout(() => (cp.textContent = "نسخ"), 1500); });
    }
  });

  $("#archiveBtn").addEventListener("click", () => toggleArchive(true));
  $("#archiveClose").addEventListener("click", () => toggleArchive(false));
  $("#archive").addEventListener("click", (e) => { if (e.target.id === "archive") toggleArchive(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggleArchive(false); });
  $("#prevBtn").addEventListener("click", () => open(current + 1));
  $("#nextBtn").addEventListener("click", () => open(current - 1));

  (async () => {
    try {
      index = (await getJSON(ROOT + "data/index.json")).doses || [];
      index.sort((a, b) => (b.number || 0) - (a.number || 0));
      if (!index.length) { $("#doseTitle").textContent = "لا توجد جرعات بعد"; return; }
      buildArchive();
      const want = new URLSearchParams(location.search).get("d");
      const i = want ? Math.max(0, index.findIndex((d) => (d.id || d.date) === want)) : 0;
      open(i, false);
    } catch (e) {
      $("#doseTitle").textContent = "تعذّر تحميل الموسوعة";
    }
  })();
})();
