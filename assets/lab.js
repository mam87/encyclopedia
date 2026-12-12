/* أخبار المختبرات الطبية العالمية — archive filters + the «تحديث أخبار المختبرات العالمية» button.
   The button never holds a secret in the page: it uses a GitHub token that the repository owner pastes once
   (kept in this browser's localStorage only) to start the labnews.yml workflow, waits for the run to finish,
   then reads the run's own report from data/lab/runs.json and shows exactly what was stored. */
(() => {
  "use strict";
  const ROOT = document.body.dataset.root || "";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = (s = "") => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
    set(k, v) { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch { /* blocked */ } },
  };
  const norm = (s = "") => String(s).replace(/[ً-ْٰ]/g, "").replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي").toLowerCase();
  const months = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"];
  const fmt = (iso = "") => { const [y, m, d] = iso.split("-").map(Number); return y ? `${d} ${months[m - 1]} ${y}` : iso; };

  const box = $("[data-lab-results]");
  if (!box) return;
  let D = null, list = [], shown = 0;
  const PAGE = 30;
  const st = { kind: "", spec: "", src: "", group: "", period: "", sort: "new", q: "" };

  const card = (a) => {
    const sp = D.specialties.find((s) => s.id === a.sp) || {};
    const ev = D.evidence[a.ev] || ["", "warn"];
    return `<a class="acard lcard" href="${ROOT}lab/n/${esc(a.id)}/">
      <span class="acard-cat">${esc(sp.icon || "")} ${esc(sp.ar || "")}</span>
      <h3>${esc(a.t)}</h3><p class="en" dir="ltr" lang="en">${esc(a.te)}</p>
      <span class="acard-meta"><span class="lbadge k-${esc(a.k)}">${esc(D.classes[a.cl] || "")}</span><span class="rel rel-${esc(ev[1])}">${esc(ev[0])}</span></span>
      <span class="lmeta">${esc(a.src)} · ${fmt(a.p)}</span></a>`;
  };

  const apply = () => {
    const q = norm(st.q.trim());
    const since = st.period ? new Date(Date.now() - Number(st.period) * 864e5).toISOString().slice(0, 10) : "";
    list = D.items.filter((a) =>
      (!st.kind || a.k === st.kind) &&
      (!st.spec || a.sp === st.spec || (a.sps || []).includes(st.spec)) &&
      (!st.src || a.src === st.src) &&
      (!st.group || (a.g || []).includes(st.group)) &&
      (!since || a.p >= since) &&
      (!q || norm([a.t, a.te, a.s, a.src, a.doi, a.pmid, ...(a.kw || [])].join(" ")).includes(q)));
    const key = st.sort === "added" ? "a" : "p";
    list.sort((x, y) => (st.sort === "old" ? x.p.localeCompare(y.p) : (y[key] || "").localeCompare(x[key] || "")) || x.id.localeCompare(y.id));
    shown = 0; box.innerHTML = ""; more();
    $("[data-f-count]").textContent = `${list.length} من أصل ${D.items.length} سجلاً`;
    const u = new URL(location.href);
    ["spec", "kind", "src", "group", "period", "q"].forEach((k) => (st[k] ? u.searchParams.set(k, st[k]) : u.searchParams.delete(k)));
    history.replaceState(null, "", u);
  };
  const more = () => {
    const next = list.slice(shown, shown + PAGE);
    box.insertAdjacentHTML("beforeend", next.map(card).join("") || (shown ? "" : '<p class="empty">لا توجد سجلات تطابق هذه المرشحات.</p>'));
    shown += next.length;
    $("[data-lab-more]").hidden = shown >= list.length;
  };

  const init = async () => {
    try { D = await (await fetch(`${ROOT}data/lab/index.json?v=${Date.now()}`, { cache: "no-store" })).json(); }
    catch { box.innerHTML = '<p class="empty">تعذّر تحميل الأرشيف. تحقق من الاتصال ثم أعد تحميل الصفحة.</p>'; return; }
    const srcSel = $("[data-f-src]");
    [...new Set(D.items.map((a) => a.src))].sort().forEach((s) => srcSel.insertAdjacentHTML("beforeend", `<option>${esc(s)}</option>`));
    const p = new URLSearchParams(location.search);
    Object.keys(st).forEach((k) => { if (p.get(k)) st[k] = p.get(k); });
    $("[data-f-spec]").value = st.spec; srcSel.value = st.src; $("[data-f-group]").value = st.group;
    $("[data-f-period]").value = st.period; $("[data-f-sort]").value = st.sort; $("[data-f-q]").value = st.q;
    $$("[data-kind]").forEach((b) => b.classList.toggle("on", b.dataset.kind === st.kind));
    apply();
  };
  $$("[data-kind]").forEach((b) => b.addEventListener("click", () => {
    st.kind = b.dataset.kind; $$("[data-kind]").forEach((x) => x.classList.toggle("on", x === b)); apply();
  }));
  const bind = (sel, key, ev = "change") => $(sel).addEventListener(ev, (e) => { st[key] = e.target.value; apply(); });
  bind("[data-f-spec]", "spec"); bind("[data-f-src]", "src"); bind("[data-f-group]", "group");
  bind("[data-f-period]", "period"); bind("[data-f-sort]", "sort"); bind("[data-f-q]", "q", "input");
  $("[data-lab-more]").addEventListener("click", more);
  init();

  /* ───────── update button (GitHub Actions workflow_dispatch) ───────── */
  const REPO = "mam87/encyclopedia", WF = "labnews.yml", API = "https://api.github.com";
  const TOKEN_KEY = "enc-lab-token", RUN_KEY = "enc-lab-run";
  const status = $("[data-lab-status]"), runBtn = $("[data-lab-run]");
  const say = (html, cls = "") => { status.className = "lab-status " + cls; status.innerHTML = html; };
  const gh = async (path, opt = {}) => {
    const r = await fetch(API + path, { ...opt, headers: { Accept: "application/vnd.github+json", Authorization: `Bearer ${store.get(TOKEN_KEY, "")}`, "X-GitHub-Api-Version": "2022-11-28", ...(opt.headers || {}) } });
    if (r.status === 401 || r.status === 403) throw new Error(r.status === 401 ? "الرمز غير صالح أو منتهي الصلاحية." : "الرمز لا يملك صلاحية Actions (Read and write) على هذا المستودع.");
    if (!r.ok && r.status !== 204) throw new Error(`GitHub أعاد الرمز ${r.status}`);
    return r.status === 204 ? null : r.json();
  };
  const askToken = () => {
    const cur = store.get(TOKEN_KEY, "");
    const v = prompt(cur ? "رمز الوصول محفوظ في هذا المتصفح. الصق رمزاً جديداً لاستبداله، أو امسح الحقل واضغط موافق لحذفه:" :
      "الصق رمز وصول GitHub دقيقاً (fine-grained) خاصاً بالمستودع mam87/encyclopedia، بصلاحية Actions: Read and write و Contents: Read-only. يُحفظ في هذا المتصفح فقط.", cur ? "" : "");
    if (v === null) return !!cur;
    store.set(TOKEN_KEY, v.trim() || null);
    say(v.trim() ? "✓ حُفظ الرمز في هذا المتصفح." : "حُذف الرمز من هذا المتصفح.");
    return !!v.trim();
  };
  $("[data-lab-settings]").addEventListener("click", askToken);

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const describe = (rep) => {
    const okSrc = rep.sources.filter((s) => s.ok).length, badSrc = rep.sources.filter((s) => !s.ok);
    let h = rep.added > 0
      ? `<strong>✓ أُضيف ${rep.added} خبراً جديداً وحُفظ في الأرشيف.</strong> سيظهر في هذه الصفحة بعد اكتمال النشر (عادة خلال دقائق).`
      : `<strong>لم يُضف أي خبر جديد في هذا التشغيل.</strong>`;
    h += `<ul><li>مرشحات جديدة جُمعت: ${rep.collected} · مكررات استُبعدت: ${rep.duplicates} · في قائمة الانتظار الآن: ${rep.queue_size ?? "—"}</li>`;
    h += `<li>مصادر استُعلمت بنجاح: ${okSrc} من ${rep.sources.length}${badSrc.length ? ` (تعذّر: ${badSrc.map((s) => esc(s.source)).join("، ")})` : ""}</li>`;
    if (/^skipped/.test(rep.translation)) h += `<li>⚠ الترجمة والتلخيص لم يعملا لأن السر <code dir="ltr">ANTHROPIC_API_KEY</code> غير مضبوط في المستودع، فحُفظت المرشحات في قائمة الانتظار فقط.</li>`;
    else if (rep.translation) h += `<li>الترجمة: ${esc(rep.translation)}</li>`;
    if (rep.rejected?.length) h += `<li>رُفض ${rep.rejected.length} مرشحاً لم يجتز الفحص.</li>`;
    return h + "</ul>";
  };
  const follow = async (runId) => {
    store.set(RUN_KEY, { id: runId, t: Date.now() });
    runBtn.disabled = true;
    for (let i = 0; i < 400; i++) {
      const run = await gh(`/repos/${REPO}/actions/runs/${runId}`);
      if (run.status === "completed") {
        store.set(RUN_KEY, null); runBtn.disabled = false;
        if (run.conclusion !== "success") { say(`✗ انتهى التشغيل بحالة «${esc(run.conclusion)}» ولم يُحفظ شيء جديد. <a href="${esc(run.html_url)}" target="_blank" rel="noopener">تفاصيل التشغيل</a>`, "bad"); return; }
        let rep = null;
        for (let j = 0; j < 6 && !rep; j++) {
          try {
            const raw = await gh(`/repos/${REPO}/contents/data/lab/runs.json?ref=main&t=${Date.now()}`, { headers: { Accept: "application/vnd.github.raw+json" } });
            rep = (raw || []).reverse().find((x) => String(x.run_id) === String(runId));
          } catch { /* retry */ }
          if (!rep) await sleep(5000);
        }
        say(rep ? describe(rep) + ` <a href="${esc(run.html_url)}" target="_blank" rel="noopener">سجل التشغيل</a>`
                : `اكتمل التشغيل، لكن لم يُعثر على تقريره في data/lab/runs.json، فلا يمكن تأكيد عدد ما أُضيف. <a href="${esc(run.html_url)}" target="_blank" rel="noopener">افتح سجل التشغيل</a>`, rep && rep.added > 0 ? "ok" : "");
        return;
      }
      say(`⏳ التشغيل ${run.status === "queued" ? "في الانتظار" : "قيد العمل"}… (${Math.round((Date.now() - Date.parse(run.created_at)) / 1000)} ث) <a href="${esc(run.html_url)}" target="_blank" rel="noopener">تابِعه على GitHub</a>`);
      await sleep(10000);
    }
    runBtn.disabled = false;
    say("انتهت مدة المتابعة دون اكتمال التشغيل. افتح صفحة Actions في المستودع لمعرفة حالته.", "bad");
  };

  runBtn.addEventListener("click", async () => {
    if (!store.get(TOKEN_KEY, "") && !askToken()) {
      say(`لتشغيل التحديث يلزم رمز وصول من مالك المستودع (اضغط «⚙ مفتاح التشغيل»). ويمكن أيضاً تشغيله يدوياً من <a href="https://github.com/${REPO}/actions/workflows/${WF}" target="_blank" rel="noopener">صفحة سير العمل على GitHub</a>.`);
      return;
    }
    runBtn.disabled = true;
    const t0 = new Date(Date.now() - 30000).toISOString();
    try {
      say("⏳ جارٍ تشغيل سير العمل على GitHub…");
      await gh(`/repos/${REPO}/actions/workflows/${WF}/dispatches`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ref: "main", inputs: { batch_size: $("[data-lab-batch]").value, mode: $("[data-lab-mode]").value } }) });
      let run = null;
      for (let i = 0; i < 12 && !run; i++) {
        await sleep(5000);
        const r = await gh(`/repos/${REPO}/actions/workflows/${WF}/runs?event=workflow_dispatch&per_page=5`);
        run = (r.workflow_runs || []).find((x) => x.created_at >= t0);
      }
      if (!run) throw new Error("بدأ الطلب لكن لم يظهر التشغيل بعد. راجع صفحة Actions.");
      await follow(run.id);
    } catch (e) { say("✗ " + esc(e.message), "bad"); runBtn.disabled = false; }
  });
  const pending = store.get(RUN_KEY, null);
  if (pending && Date.now() - pending.t < 3 * 3600e3 && store.get(TOKEN_KEY, "")) follow(pending.id).catch((e) => { say("✗ " + esc(e.message), "bad"); runBtn.disabled = false; });
})();
