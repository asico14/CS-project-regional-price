// The public website: a price catalogue for shoppers, served by the Worker
// at "/" and opened as the bot's mini app inside Telegram. Read-only: the
// data is the bot's price list (/data.json). The browser code is siteMain();
// the Worker sends siteMain.toString(), so it is written as plain browser
// JavaScript and must not use anything from this module.

export const PAGE_HTML = `<!doctype html>
<html lang="uz">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Regional Price & Deals — Farg'ona vodiysi narxlari</title>
<meta name="description" content="Farg'ona vodiysi do'konlaridagi narxlar: qayerda arzon, aksiyalar, 5 shahar.">
<meta name="theme-color" content="#0b7590">
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<script>
  (function () {
    var tg = window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData ? window.Telegram.WebApp : null;
    var saved = null;
    try { saved = localStorage.getItem("theme"); } catch (e) {}
    var dark = saved ? saved === "dark" : tg ? tg.colorScheme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
  })();
</script>
<style>
:root {
  color-scheme: light;
  --bg: #f2f7f5; --surface: #fdfefd; --text: #1b2a2a; --muted: #586a69; --border: #d9e5e1;
  --primary: #0b7590; --primary-text: #fff; --primary-soft: #e1f1f5;
  --accent: #1d8a3e; --accent-soft: #e3f3e7; --sale: #c8102e; --sale-text: #fff;
  --photo-bg: #fff; --photo-filter: none; --shadow: rgba(16, 42, 38, .10); --radius: 16px;
  --flag: linear-gradient(to bottom, #0099b5 0 33%, #ce1126 33% 36%, #fdfefd 36% 64%, #ce1126 64% 67%, #1eb53a 67% 100%);
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; font-size: 15px; color: var(--text);
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --bg: #0c1714; --surface: #13221e; --text: #f1ebdd; --muted: #b3ab98; --border: #2a3a33;
  --primary: #d9b872; --primary-text: #1a1406; --primary-soft: #2b2a1d;
  --accent: #a9d4a6; --accent-soft: #1d3127; --sale: #e9cf8c; --sale-text: #1a1406;
  --photo-bg: #e3e0d6; --photo-filter: brightness(.9); --shadow: rgba(0, 0, 0, .45);
  --flag: linear-gradient(to right, transparent, #d9b872 20%, #f3dfa6 50%, #d9b872 80%, transparent);
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); }
:root[data-theme="dark"] body { background: radial-gradient(1200px 600px at 50% -200px, #18302a 0%, var(--bg) 60%) fixed; }
a { color: var(--primary); text-decoration: none; }
button, input, select { font: inherit; color: inherit; }
header { position: sticky; top: 0; z-index: 10; background: var(--surface); border-bottom: 1px solid var(--border); }
header::before { content: ""; display: block; height: 4px; background: var(--flag); }
.bar { max-width: 1200px; margin: 0 auto; padding: .6rem 1rem; display: flex; align-items: center; gap: .75rem; flex-wrap: wrap; }
.logo { display: flex; align-items: center; gap: .55rem; color: var(--text); font-weight: 700; margin-right: auto; }
.logo svg { width: 32px; height: 32px; }
.logo small { display: block; font-weight: 400; color: var(--muted); font-size: .78rem; }
:root[data-theme="dark"] .logo b { font-family: Georgia, serif; color: var(--primary); letter-spacing: .03em; }
select, .icon-btn { background: var(--surface); border: 1px solid var(--border); border-radius: 999px; padding: .4rem .7rem; cursor: pointer; }
.search { max-width: 1200px; margin: 0 auto; padding: 0 1rem .7rem; }
.search input { width: 100%; padding: .75rem 1.1rem; border-radius: 999px; border: 2px solid var(--primary); background: var(--surface); font-size: 1rem; }
main { max-width: 1200px; margin: 0 auto; padding: 1rem; }
.chips { display: flex; gap: .5rem; overflow-x: auto; padding-bottom: .4rem; scrollbar-width: none; }
.chips::-webkit-scrollbar { display: none; }
.chip { flex: 0 0 auto; padding: .45rem .9rem; border-radius: 999px; border: 1px solid var(--border); background: var(--surface); cursor: pointer; white-space: nowrap; }
.chip.on { background: var(--primary); border-color: var(--primary); color: var(--primary-text); }
.chip.hot { border-color: var(--sale); }
.tools { display: flex; justify-content: space-between; align-items: center; gap: .75rem; margin: .8rem 0; flex-wrap: wrap; color: var(--muted); font-size: .9rem; }
.grid { display: grid; gap: 1rem; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; cursor: pointer; display: flex; flex-direction: column; transition: transform .15s, box-shadow .15s; text-align: left; padding: 0; }
.card:hover { transform: translateY(-2px); box-shadow: 0 8px 24px var(--shadow); }
:root[data-theme="dark"] .card { border-color: rgba(217, 184, 114, .18); }
.photo { position: relative; aspect-ratio: 1; background: var(--photo-bg); overflow: hidden; }
.photo img { position: absolute; inset: .6rem; width: calc(100% - 1.2rem); height: calc(100% - 1.2rem); object-fit: contain; filter: var(--photo-filter); }
.tile { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: .3rem; background: linear-gradient(160deg, var(--primary-soft), var(--accent-soft)); padding: .8rem; text-align: center; }
:root[data-theme="dark"] .tile { background: linear-gradient(160deg, #1b2f29, #24311f); }
.tile i { font-style: normal; font-size: 2.6rem; }
.tile b { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.badge { position: absolute; top: .55rem; left: .55rem; background: var(--sale); color: var(--sale-text); font-weight: 700; font-size: .8rem; padding: .15rem .45rem; border-radius: 8px; }
.body { padding: .7rem .8rem .9rem; display: flex; flex-direction: column; gap: .15rem; }
.price { font-size: 1.15rem; font-weight: 800; }
:root[data-theme="dark"] .price { color: var(--primary); }
.price small { font-size: .78rem; font-weight: 600; }
.old { color: var(--muted); text-decoration: line-through; font-size: .85rem; margin-left: .3rem; font-weight: 400; }
.name { line-height: 1.3; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.meta { color: var(--muted); font-size: .8rem; }
.more { display: block; margin: 1.2rem auto; padding: .7rem 1.6rem; border-radius: 999px; border: 0; background: var(--primary); color: var(--primary-text); cursor: pointer; font-weight: 600; }
.empty { text-align: center; color: var(--muted); padding: 3rem 1rem; }
.sheet-bg { position: fixed; inset: 0; background: rgba(0, 0, 0, .45); z-index: 20; display: none; align-items: flex-end; justify-content: center; }
.sheet-bg.open { display: flex; }
.sheet { background: var(--surface); width: min(720px, 100%); max-height: 92vh; overflow: auto; border-radius: 20px 20px 0 0; padding: 1.2rem 1.2rem 2rem; position: relative; }
@media (min-width: 760px) { .sheet-bg { align-items: center; } .sheet { border-radius: 20px; } }
.close { position: absolute; top: .7rem; right: .7rem; border: 0; background: var(--primary-soft); border-radius: 999px; width: 2.2rem; height: 2.2rem; cursor: pointer; font-size: 1.2rem; }
.detail-top { display: flex; gap: 1rem; align-items: flex-start; }
.detail-top .photo { width: 140px; flex: 0 0 auto; border-radius: 14px; }
.detail-top h2 { margin: .2rem 0; font-size: 1.25rem; }
:root[data-theme="dark"] .detail-top h2 { font-family: Georgia, serif; }
.offers { width: 100%; border-collapse: collapse; margin-top: 1rem; }
.offers td { padding: .55rem .3rem; border-bottom: 1px solid var(--border); }
.offers td:last-child { text-align: right; font-weight: 700; white-space: nowrap; }
.offers tr.best td { background: var(--accent-soft); }
.offers .tag { font-size: .75rem; color: var(--sale-text); background: var(--sale); border-radius: 6px; padding: .05rem .35rem; margin-left: .3rem; font-weight: 700; }
.save { margin-top: .8rem; padding: .7rem .9rem; border-radius: 12px; background: var(--accent-soft); }
footer { max-width: 1200px; margin: 1rem auto 0; padding: 1.2rem 1rem 2.5rem; color: var(--muted); font-size: .82rem; display: flex; flex-wrap: wrap; gap: .5rem 1.5rem; justify-content: space-between; border-top: 1px solid var(--border); }
@media (max-width: 600px) { .grid { grid-template-columns: repeat(2, 1fr); gap: .6rem; } .logo small { display: none; } .price { font-size: 1rem; } }
</style>
</head>
<body>
<header>
  <div class="bar">
    <a class="logo" href="#">
      <svg viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="9" fill="var(--primary)"/><path d="M9 10h8l7 7-7 7-8-8z" fill="none" stroke="var(--primary-text)" stroke-width="2.2" stroke-linejoin="round"/><circle cx="13" cy="14" r="1.8" fill="var(--primary-text)"/></svg>
      <span><b>Regional Price &amp; Deals</b><small>Farg'ona vodiysi do'konlaridagi narxlar</small></span>
    </a>
    <select id="city" aria-label="Shahar"><option value="">📍 Barcha shaharlar</option></select>
    <button class="icon-btn" id="theme" type="button" aria-label="Yorug' yoki qorong'i mavzu">🌓</button>
  </div>
  <div class="search"><input id="q" type="search" placeholder="🔎 Mahsulot qidirish: sut, non, kofe, coca-cola…" autocomplete="off" aria-label="Qidirish"></div>
</header>
<main>
  <nav class="chips" id="chips" aria-label="Toifalar"></nav>
  <div class="tools"><span id="count">Yuklanmoqda…</span>
    <select id="sort" aria-label="Tartib">
      <option value="rec">Tavsiya etilgan</option><option value="cheap">Avval arzonlari</option>
      <option value="discount">Eng katta chegirma</option><option value="name">Nomi bo'yicha</option>
    </select>
  </div>
  <div class="grid" id="grid"></div>
  <button class="more" id="more" type="button" hidden>Yana ko'rsatish</button>
</main>
<footer>
  <span>📣 <a href="{{CHANNEL_URL}}">Telegram kanal</a> · 🤖 <a href="{{BOT_URL}}">Telegram bot</a></span>
  <span>Mahsulot ma'lumotlari va rasmlar: <a href="https://world.openfoodfacts.org" rel="noopener">Open Food Facts</a> (ODbL, CC BY-SA). Narxlar namuna.</span>
</footer>
<div class="sheet-bg" id="sheet-bg"><div class="sheet" role="dialog" aria-modal="true"><button class="close" id="close" type="button" aria-label="Yopish">×</button><div id="detail"></div></div></div>
<script src="/app.js"></script>
</body>
</html>`;

/** The website's script: the bot's search code plus siteMain(). */
export function appScript(searchSource, photoBase) {
  // Wrangler's bundler may add __name(fn, "name") calls inside functions;
  // the browser needs a stand-in for that helper.
  return `var __name = function (target) { return target; };\n` +
    `(${siteMain.toString()})((${searchSource})(), ${JSON.stringify(photoBase)});`;
}

function siteMain(S, PHOTO_BASE) {
  const UNITS = { kg: "kg", l: "litr", pc: "dona", pack: "qadoq" };
  const STEP = 24;
  const $ = (id) => document.getElementById(id);
  const tg = window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData ? window.Telegram.WebApp : null;
  const state = { data: null, city: "", cat: null, promo: false, q: "", sort: "rec", shown: STEP };
  try { state.city = localStorage.getItem("city") || ""; } catch (e) {}

  const today = new Date(Date.now() + 5 * 3600 * 1000).toISOString().slice(0, 10);
  const som = (v) => String(Math.round(v)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  const running = (o) => o[1] !== null && (!o[2] || o[2] >= today);
  const pay = (o) => (o[1] !== null && !running(o) ? o[1] : o[0]);
  const size = (p) => String(Number(p.s)).replace(".", ",") + " " + (UNITS[p.u] || p.u);
  const dd = (iso) => iso.split("-").reverse().join(".");

  function offers(p) {
    const city = state.city === "" ? null : Number(state.city);
    return p.o.filter((o) => city === null || state.data.stores[o[3]][1] === city)
      .sort((a, b) => pay(a) - pay(b));
  }
  function discount(o) { return Math.round((100 * (o[1] - o[0])) / o[1]); }
  function bestPromo(p) {
    let best = 0;
    for (const o of offers(p)) if (running(o)) best = Math.max(best, discount(o));
    return best;
  }

  function photo(p, big) {
    const cat = state.data.categories[p.c] || ["", "🛒"];
    if (p.ph && PHOTO_BASE) {
      return `<img src="${PHOTO_BASE}${encodeURIComponent(p.ph)}.jpg" alt="${esc(p.n)}" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'tile',innerHTML:'<i>${cat[1]}</i>'}))">`;
    }
    return `<div class="tile"><i>${cat[1]}</i>${p.b ? `<b>${esc(p.b)}</b>` : ""}<span class="meta">${size(p)}</span></div>`;
  }

  function list() {
    const d = state.data;
    let items;
    if (state.q) items = S.search(d, state.q).products;
    else items = d.products.slice();
    if (state.cat !== null) items = items.filter((p) => p.c === state.cat);
    if (state.promo) items = items.filter((p) => bestPromo(p) > 0);
    const price = (p) => { const o = offers(p); return o.length ? pay(o[0]) : Infinity; };
    if (state.sort === "cheap") items.sort((a, b) => price(a) - price(b));
    else if (state.sort === "discount") items.sort((a, b) => bestPromo(b) - bestPromo(a) || price(a) - price(b));
    else if (state.sort === "name") items.sort((a, b) => a.n.localeCompare(b.n));
    else if (!state.q) items.sort((a, b) => (!!b.ph - !!a.ph) || (offers(b).length > 0) - (offers(a).length > 0) || bestPromo(b) - bestPromo(a) || a.n.localeCompare(b.n));
    return items;
  }

  function card(p) {
    const o = offers(p);
    const promo = bestPromo(p);
    const first = o[0];
    const priceHtml = first
      ? `<span class="price">${som(pay(first))} <small>so'm</small>${running(first) ? `<span class="old">${som(first[1])}</span>` : ""}</span>`
      : `<span class="meta">Narx yo'q</span>`;
    return `<button class="card" data-id="${p.i}" type="button"><div class="photo">${photo(p)}${promo ? `<span class="badge">−${promo}%</span>` : ""}</div>
      <div class="body">${priceHtml}<span class="name">${p.b ? `<b>${esc(p.b)}</b> ` : ""}${esc(p.n)}</span>
      <span class="meta">${size(p)}${o.length ? ` · ${o.length} ta do'kon` : ""}</span></div></button>`;
  }

  function render() {
    const items = list();
    const where = state.city === "" ? "barcha shaharlar" : state.data.cities[Number(state.city)];
    $("count").textContent = `${items.length} ta mahsulot · ${where}`;
    $("grid").innerHTML = items.length
      ? items.slice(0, state.shown).map(card).join("")
      : `<div class="empty">😕 Hech narsa topilmadi.<br>Boshqacha yozib ko'ring: masalan, “sut”, “kofe”, “shokolad”.</div>`;
    $("more").hidden = items.length <= state.shown;
    renderChips();
  }

  function renderChips() {
    const d = state.data;
    const counts = d.categories.map(() => 0);
    d.products.forEach((p) => { counts[p.c] += 1; });
    const chip = (label, on, attrs, extra) => `<button class="chip${on ? " on" : ""}${extra ? " " + extra : ""}" type="button" ${attrs}>${label}</button>`;
    $("chips").innerHTML =
      chip("Barchasi", state.cat === null && !state.promo, 'data-cat=""') +
      chip("🔥 Aksiyalar", state.promo, 'data-promo="1"', "hot") +
      d.categories.map((c, i) => (counts[i] ? chip(`${c[1]} ${esc(c[0])}`, state.cat === i, `data-cat="${i}"`) : "")).join("");
  }

  function openDetail(id) {
    const d = state.data;
    const p = d.products.find((x) => x.i === Number(id));
    if (!p) return;
    const cat = d.categories[p.c] || ["", "🛒"];
    let o = offers(p);
    let note = "";
    if (!o.length && state.city !== "") { note = `<p class="meta">📍 Bu shaharda narx yo'q — boshqa shaharlar:</p>`; o = p.o.slice().sort((a, b) => pay(a) - pay(b)); }
    const rows = o.map((x, k) => {
      const [store, c] = d.stores[x[3]];
      return `<tr class="${k === 0 ? "best" : ""}"><td>${k === 0 ? "🏆 " : ""}${esc(store)} <span class="meta">(${esc(d.cities[c])})</span>${running(x) ? `<span class="tag">−${discount(x)}%${x[2] ? " · " + dd(x[2]).slice(0, 5) + " gacha" : ""}</span>` : ""}</td><td>${som(pay(x))} so'm</td></tr>`;
    }).join("");
    const saving = o.length > 1 ? pay(o[o.length - 1]) - pay(o[0]) : 0;
    $("detail").innerHTML = `<div class="detail-top"><div class="photo">${photo(p, true)}</div><div>
        <div class="meta">${cat[1]} ${esc(cat[0])}</div><h2>${esc(p.n)}</h2>
        <div class="meta">${p.b ? esc(p.b) + " · " : ""}${size(p)}</div></div></div>
      ${note}${o.length ? `<table class="offers">${rows}</table>` : `<p class="empty">Hozircha narx kiritilmagan.</p>`}
      ${saving > 0 ? `<div class="save">✅ Eng arzonini tanlab <b>${som(saving)} so'm</b> tejaysiz.</div>` : ""}
      ${o.length ? `<p class="meta">🗓 Narxlar ${dd(o.map((x) => x[4]).sort().pop())} holatiga.</p>` : ""}`;
    $("sheet-bg").classList.add("open");
    if (tg) { tg.BackButton.show(); tg.HapticFeedback && tg.HapticFeedback.selectionChanged(); }
    if (location.hash !== `#p=${p.i}`) history.pushState(null, "", `#p=${p.i}`);
  }

  function closeDetail(fromHistory) {
    $("sheet-bg").classList.remove("open");
    if (tg) tg.BackButton.hide();
    if (!fromHistory && location.hash.startsWith("#p=")) history.back();
  }

  function applyHash() {
    const h = decodeURIComponent(location.hash.slice(1));
    if (h.startsWith("p=")) return openDetail(h.slice(2));
    closeDetail(true);
    if (h.startsWith("q=")) { state.q = h.slice(2); $("q").value = state.q; }
    else if (h.startsWith("c=")) { state.cat = Number(h.slice(2)); state.promo = false; }
    else if (h === "aksiya") { state.promo = true; state.cat = null; state.sort = "discount"; $("sort").value = "discount"; }
    render();
  }

  // --- events -------------------------------------------------------------------
  let timer = null;
  $("q").addEventListener("input", (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => { state.q = e.target.value.trim(); state.shown = STEP; render(); }, 180);
  });
  $("city").addEventListener("change", (e) => {
    state.city = e.target.value; state.shown = STEP;
    try { localStorage.setItem("city", state.city); } catch (err) {}
    render();
  });
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; render(); });
  $("more").addEventListener("click", () => { state.shown += STEP; render(); });
  $("chips").addEventListener("click", (e) => {
    const b = e.target.closest(".chip");
    if (!b) return;
    if (b.dataset.promo) { state.promo = !state.promo; state.cat = null; }
    else { state.promo = false; state.cat = b.dataset.cat === "" ? null : Number(b.dataset.cat); }
    state.shown = STEP; render(); window.scrollTo({ top: 0, behavior: "smooth" });
  });
  $("grid").addEventListener("click", (e) => { const c = e.target.closest(".card"); if (c) openDetail(c.dataset.id); });
  $("close").addEventListener("click", () => closeDetail(false));
  $("sheet-bg").addEventListener("click", (e) => { if (e.target.id === "sheet-bg") closeDetail(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDetail(false); });
  window.addEventListener("popstate", applyHash);
  $("theme").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("theme", next); } catch (e) {}
  });
  if (tg) {
    tg.ready(); tg.expand();
    tg.BackButton.onClick(() => closeDetail(false));
  }

  fetch("/data.json").then((r) => r.json()).then((raw) => {
    state.data = S.upgrade(raw);
    $("city").innerHTML += state.data.cities.map((c, i) => `<option value="${i}">📍 ${esc(c)}</option>`).join("");
    $("city").value = state.city;
    applyHash();
  }).catch(() => { $("count").textContent = "Narxlarni yuklab bo'lmadi. Sahifani yangilang."; });
}
