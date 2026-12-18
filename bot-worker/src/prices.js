// What the always-on bot says, with its buttons. Pure functions: no
// network here (src/index.js talks to Telegram). Texts in Uzbek.
//
// Every screen is { text, keyboard } where keyboard is a Telegram
// inline_keyboard (rows of buttons) or null. Button presses come back as
// callback data (max 64 bytes):
//   p:<id>            a product with its prices
//   s:<page>:<text>   search results
//   c:<cat>:<page>    products of a category
//   a:<page>          running promotions
//   cats / cities     the category and city pickers
//   city:<index>      choose a city (-1 = all cities)

import { searchLib } from "./search.js";

const S = searchLib();
// Plain comparison: localeCompare is too slow for the 10 ms CPU budget.
const byText = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
export const { fold } = S;

export const UNITS = { kg: "kg", l: "litr", pc: "dona", pack: "qadoq" };
export const PAGE = 8;
export const MAX_OFFERS = 8;

export const MENU = {
  search: "🔎 Mahsulot qidirish",
  promotions: "🔥 Aksiyalar",
  categories: "📂 Toifalar",
  city: "📍 Shahar",
  site: "🛒 Saytni ochish",
};

/** Today in Tashkent (UTC+5, no daylight saving), as YYYY-MM-DD. */
export function today(now = Date.now()) {
  return new Date(now + 5 * 3600 * 1000).toISOString().slice(0, 10);
}

export function som(value) {
  return String(Math.round(value)).replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " so'm";
}

function date(iso) {
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
}

function shortDate(iso) {
  const [, m, d] = iso.split("-");
  return `${d}.${m}`;
}

export function prepare(raw) {
  return S.upgrade(raw);
}

export function sizeLabel(p) {
  return `${String(Number(p.s)).replace(".", ",")} ${UNITS[p.u] || p.u}`;
}

export function productLabel(p) {
  return [p.n, p.b, sizeLabel(p)].filter(Boolean).join(", ");
}

export function promotionRunning(offer, day) {
  return offer[1] !== null && (!offer[2] || offer[2] >= day);
}

export function effectivePrice(offer, day) {
  return offer[1] !== null && !promotionRunning(offer, day) ? offer[1] : offer[0];
}

/** Offers in a city (or all), cheapest first, ties by store name. */
export function offersFor(snapshot, product, city, day) {
  return product.o
    .filter((o) => city === null || city === undefined || snapshot.stores[o[3]][1] === city)
    .sort((a, b) => effectivePrice(a, day) - effectivePrice(b, day) ||
      (snapshot.stores[a[3]][0] < snapshot.stores[b[3]][0] ? -1 :
        snapshot.stores[a[3]][0] > snapshot.stores[b[3]][0] ? 1 : 0));
}

const byId = new WeakMap();
export function productById(snapshot, id) {
  let map = byId.get(snapshot);
  if (!map) {
    map = new Map(snapshot.products.map((p) => [p.i, p]));
    byId.set(snapshot, map);
  }
  return map.get(Number(id)) || null;
}

function cityName(snapshot, city) {
  return city === null || city === undefined ? "barcha shaharlar" : snapshot.cities[city];
}

function fit(text, maxBytes) {
  // Keep callback data within Telegram's 64 bytes.
  let out = text;
  while (new TextEncoder().encode(out).length > maxBytes) out = out.slice(0, -1);
  return out;
}

function siteRow(siteUrl, hash = "") {
  return siteUrl ? [{ text: "🌐 Saytda ko'rish", url: siteUrl + hash }] : null;
}

/** A page of products as buttons, with ◀️ ▶️ to move between pages. */
function productPage(snapshot, products, page, city, day, navData, siteUrl, siteHash) {
  const pages = Math.max(1, Math.ceil(products.length / PAGE));
  const current = Math.min(Math.max(0, page), pages - 1);
  const shown = products.slice(current * PAGE, current * PAGE + PAGE);
  const rows = shown.map((p, k) => {
    const offers = offersFor(snapshot, p, city, day);
    const price = offers.length ? ` — ${som(effectivePrice(offers[0], day))}` : "";
    const hot = offers.some((o) => promotionRunning(o, day)) ? "🔥 " : "";
    return [{ text: fit(`${hot}${p.b ? p.b + " " : ""}${p.n}${price}`, 120), callback_data: `p:${p.i}` }];
  });
  if (pages > 1) {
    const nav = [];
    if (current > 0) nav.push({ text: "◀️", callback_data: navData(current - 1) });
    nav.push({ text: `${current + 1} / ${pages}`, callback_data: navData(current) });
    if (current < pages - 1) nav.push({ text: "▶️", callback_data: navData(current + 1) });
    rows.push(nav);
  }
  rows.push([{ text: MENU.categories, callback_data: "cats" }, { text: MENU.city, callback_data: "cities" }]);
  const site = siteRow(siteUrl, siteHash);
  if (site) rows.push(site);
  return rows;
}

export function startScreen(snapshot) {
  return {
    text: "Assalomu alaykum! 👋\nBu Farg'ona vodiysi (" + snapshot.cities.join(", ") + ") " +
      "do'konlaridagi narxlar boti.\n\n" +
      "Mahsulot nomini yozing — masalan: sut, non, kofe, coca-cola — yoki pastdagi " +
      "tugmalardan foydalaning.",
    keyboard: null,
  };
}

/** The persistent menu under the message box (private chats only). */
export function mainMenu(siteUrl) {
  const rows = [
    [{ text: MENU.search }, { text: MENU.promotions }],
    [{ text: MENU.categories }, { text: MENU.city }],
  ];
  if (siteUrl) rows.push([{ text: MENU.site, web_app: { url: siteUrl } }]);
  return { keyboard: rows, resize_keyboard: true, is_persistent: true };
}

export function searchPrompt() {
  return { text: "🔎 Mahsulot nomini yozing.\nMasalan: sut, non, choy, kofe, shokolad, coca-cola, Lactel.", keyboard: null };
}

export function searchScreen(snapshot, text, page, city, day, siteUrl) {
  const query = String(text || "").trim();
  if (!query) return searchPrompt();
  const { products, partial } = S.search(snapshot, query);
  if (!products.length) {
    return {
      text: `“${query}” topilmadi 😕\nBoshqacha yozib ko'ring yoki toifani tanlang:`,
      keyboard: categoryButtons(snapshot),
    };
  }
  const head = partial
    ? `🔎 “${query}” aniq topilmadi, o'xshashlari (${products.length} ta):`
    : `🔎 “${query}” — ${products.length} ta mahsulot (${cityName(snapshot, city)}):`;
  const q = fit(query, 40);
  return {
    text: `${head}\nNarxini ko'rish uchun mahsulotni tanlang.`,
    keyboard: productPage(snapshot, products, page, city, day, (n) => `s:${n}:${q}`,
      siteUrl, `#q=${encodeURIComponent(query)}`),
  };
}

export function productScreen(snapshot, product, city, day, siteUrl) {
  const category = snapshot.categories[product.c] || ["", "🛒"];
  const lines = [`${category[1]} ${product.n}`, [product.b, sizeLabel(product), category[0]].filter(Boolean).join(" · "), ""];
  let offers = offersFor(snapshot, product, city, day);
  if (!offers.length && city !== null && city !== undefined) {
    lines.push(`📍 ${snapshot.cities[city]}da hozircha narx yo'q. Boshqa shaharlarda:`);
    offers = offersFor(snapshot, product, null, day);
  }
  if (!offers.length) {
    lines.push("Hozircha narx kiritilmagan.");
  } else {
    lines.push(`💰 Narxlar (${offers.length} ta do'kon), arzonidan:`);
    offers.slice(0, MAX_OFFERS).forEach((o, k) => {
      const [store, c] = snapshot.stores[o[3]];
      let line = `${k + 1}. ${store} (${snapshot.cities[c]}) — ${som(effectivePrice(o, day))}`;
      if (promotionRunning(o, day)) {
        const discount = Math.round((100 * (o[1] - o[0])) / o[1]);
        line += ` 🔥 −${discount}%${o[2] ? ` (${shortDate(o[2])} gacha)` : ""}`;
      }
      lines.push(line);
    });
    if (offers.length > MAX_OFFERS) {
      lines.push(`… eng qimmati: ${som(effectivePrice(offers[offers.length - 1], day))}`);
    }
    const cheapest = effectivePrice(offers[0], day);
    const dearest = effectivePrice(offers[offers.length - 1], day);
    if (dearest > cheapest) lines.push("", `✅ Eng arzonini tanlab ${som(dearest - cheapest)} tejaysiz.`);
    lines.push(`🗓 Narxlar ${date(offers.map((o) => o[4]).sort().pop())} holatiga.`);
  }
  const rows = [
    [{ text: "⬅️ " + category[0], callback_data: `c:${product.c}:0` }],
    [{ text: MENU.city, callback_data: "cities" }, { text: MENU.promotions, callback_data: "a:0" }],
  ];
  const site = siteRow(siteUrl, `#p=${product.i}`);
  if (site) rows.push(site);
  return { text: lines.join("\n"), keyboard: rows };
}

function categoryButtons(snapshot) {
  const counts = snapshot.categories.map(() => 0);
  snapshot.products.forEach((p) => { counts[p.c] += 1; });
  const buttons = snapshot.categories
    .map((c, i) => ({ text: `${c[1]} ${c[0]} (${counts[i]})`, callback_data: `c:${i}:0` }))
    .filter((_, i) => counts[i] > 0);
  const rows = [];
  for (let i = 0; i < buttons.length; i += 2) rows.push(buttons.slice(i, i + 2));
  rows.push([{ text: MENU.promotions, callback_data: "a:0" }]);
  return rows;
}

export function categoriesScreen(snapshot) {
  return { text: "📂 Toifani tanlang:", keyboard: categoryButtons(snapshot) };
}

export function categoryScreen(snapshot, index, page, city, day, siteUrl) {
  const category = snapshot.categories[index];
  if (!category) return categoriesScreen(snapshot);
  const products = snapshot.products
    .filter((p) => p.c === Number(index))
    .sort((a, b) => (b.o.length > 0) - (a.o.length > 0) || byText(a.n, b.n));
  return {
    text: `${category[1]} ${category[0]} — ${products.length} ta mahsulot (${cityName(snapshot, city)}).\nNarxini ko'rish uchun tanlang:`,
    keyboard: productPage(snapshot, products, page, city, day, (n) => `c:${index}:${n}`, siteUrl, `#c=${index}`),
  };
}

const promotionMemo = new WeakMap();

/** Running promotions (best one per product), computed once per list,
 *  city and day. */
function promotionItems(snapshot, city, day) {
  let memo = promotionMemo.get(snapshot);
  if (!memo) { memo = new Map(); promotionMemo.set(snapshot, memo); }
  const key = `${city}|${day}`;
  if (memo.has(key)) return memo.get(key);
  const items = [];
  for (const p of snapshot.products) {
    let best = null;
    for (const o of p.o) {
      if (city !== null && city !== undefined && snapshot.stores[o[3]][1] !== city) continue;
      if (!promotionRunning(o, day)) continue;
      const discount = Math.round((100 * (o[1] - o[0])) / o[1]);
      if (!best || discount > best.discount) best = { discount, offer: o };
    }
    if (best) items.push({ p, ...best });
  }
  items.sort((a, b) => b.discount - a.discount || byText(a.p.n, b.p.n));
  memo.set(key, items);
  return items;
}

export function promotionsScreen(snapshot, page, city, day, siteUrl) {
  const items = promotionItems(snapshot, city, day);
  if (!items.length) {
    return { text: `🔥 ${cityName(snapshot, city)}: hozir aksiyalar yo'q.`, keyboard: [[{ text: MENU.city, callback_data: "cities" }]] };
  }
  const pages = Math.ceil(items.length / PAGE);
  const current = Math.min(Math.max(0, page), pages - 1);
  const lines = [`🔥 Aksiyalar (${cityName(snapshot, city)}) — ${items.length} ta:`, ""];
  const rows = [];
  items.slice(current * PAGE, current * PAGE + PAGE).forEach((item, k) => {
    const [store, c] = snapshot.stores[item.offer[3]];
    lines.push(`${current * PAGE + k + 1}. ${productLabel(item.p)}\n   ${store} (${snapshot.cities[c]}): ` +
      `${som(item.offer[0])} (${som(item.offer[1])} o'rniga, −${item.discount}%)` +
      (item.offer[2] ? `, ${shortDate(item.offer[2])} gacha` : ""));
    rows.push([{ text: fit(`−${item.discount}% ${item.p.b ? item.p.b + " " : ""}${item.p.n}`, 120), callback_data: `p:${item.p.i}` }]);
  });
  if (pages > 1) {
    const nav = [];
    if (current > 0) nav.push({ text: "◀️", callback_data: `a:${current - 1}` });
    nav.push({ text: `${current + 1} / ${pages}`, callback_data: `a:${current}` });
    if (current < pages - 1) nav.push({ text: "▶️", callback_data: `a:${current + 1}` });
    rows.push(nav);
  }
  rows.push([{ text: MENU.city, callback_data: "cities" }, { text: MENU.categories, callback_data: "cats" }]);
  const site = siteRow(siteUrl, "#aksiya");
  if (site) rows.push(site);
  return { text: lines.join("\n"), keyboard: rows };
}

export function citiesScreen(snapshot, city) {
  const mark = (on) => (on ? "✅ " : "");
  const rows = [[{ text: `${mark(city === null || city === undefined)}📍 Barcha shaharlar`, callback_data: "city:-1" }]];
  const buttons = snapshot.cities.map((name, i) => ({ text: `${mark(city === i)}${name}`, callback_data: `city:${i}` }));
  for (let i = 0; i < buttons.length; i += 2) rows.push(buttons.slice(i, i + 2));
  return { text: "📍 Qaysi shahar narxlarini ko'rsatay?", keyboard: rows };
}

export function statusScreen(snapshot) {
  return {
    text: `✅ Bot ishlayapti. ${snapshot.products.length} ta mahsulot, ${snapshot.stores.length} ta do'kon.\n` +
      `Narxlar ro'yxati: ${String(snapshot.generated || "").replace("T", " ").slice(0, 16)} (UTC).`,
    keyboard: null,
  };
}

/**
 * The screen for a message text. `isPrivate`: in groups the bot only reacts
 * to commands. Returns null when it should stay quiet.
 */
export function screenForText(snapshot, text, isPrivate, city, day, siteUrl) {
  const trimmed = String(text || "").trim();
  if (!trimmed) return null;
  if (trimmed === MENU.search) return searchPrompt();
  if (trimmed === MENU.promotions) return promotionsScreen(snapshot, 0, city, day, siteUrl);
  if (trimmed === MENU.categories) return categoriesScreen(snapshot);
  if (trimmed === MENU.city) return citiesScreen(snapshot, city);
  const [first, ...rest] = trimmed.split(/\s+/);
  if (first.startsWith("/")) {
    const command = first.slice(1).split("@")[0].toLowerCase();
    switch (command) {
      case "start":
      case "help":
      case "menu":
        return { ...startScreen(snapshot), menu: true };
      case "ping":
        return { text: "pong", keyboard: null };
      case "narx":
      case "qidir":
        return searchScreen(snapshot, rest.join(" "), 0, city, day, siteUrl);
      case "aksiya":
        return promotionsScreen(snapshot, 0, city, day, siteUrl);
      case "toifalar":
        return categoriesScreen(snapshot);
      case "shahar":
        return citiesScreen(snapshot, city);
      case "status":
        return statusScreen(snapshot);
      default:
        return isPrivate ? searchPrompt() : null;
    }
  }
  return isPrivate ? searchScreen(snapshot, trimmed, 0, city, day, siteUrl) : null;
}

/** The screen for a button press (callback data). `city` may change. */
export function screenForButton(snapshot, data, city, day, siteUrl) {
  const [kind, a, ...rest] = String(data || "").split(":");
  switch (kind) {
    case "p": {
      const product = productById(snapshot, a);
      return product ? productScreen(snapshot, product, city, day, siteUrl)
        : { text: "Bu mahsulot endi ro'yxatda yo'q.", keyboard: categoryButtons(snapshot) };
    }
    case "s":
      return searchScreen(snapshot, rest.join(":"), Number(a) || 0, city, day, siteUrl);
    case "c":
      return categoryScreen(snapshot, Number(a), Number(rest[0]) || 0, city, day, siteUrl);
    case "a":
      return promotionsScreen(snapshot, Number(a) || 0, city, day, siteUrl);
    case "cats":
      return categoriesScreen(snapshot);
    case "cities":
      return citiesScreen(snapshot, city);
    default:
      return null;
  }
}
