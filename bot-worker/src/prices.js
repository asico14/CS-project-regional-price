// Price answers for the always-on bot, from the price list that GitHub
// Actions publishes (worker/datasync.py, build_snapshot). Same rules and
// texts as worker/prices.py, so the bot answers the same way everywhere.
//
// Snapshot format:
//   cities:   ["Andijon", ...]
//   stores:   [[name, cityIndex], ...]
//   products: [[name, brand, unit, size, category,
//               [[price, regularPrice|null, promoUntil|null, storeIndex, observedOn], ...]], ...]
//   comments: {"<channel message id>": 0|1}

export const UNITS = { kg: "kg", l: "litr", pc: "dona", pack: "qadoq" };
export const MAX_PRODUCTS = 3;
export const MAX_STORES = 3;
export const MAX_PROMOTIONS = 10;

export const HELP =
  "Mahsulot nomini yozing, masalan:\n" +
  "/narx sut\n" +
  "/narx kartoshka Andijon\n" +
  "Aksiyalar: /aksiya";

export const START = (cities) =>
  "Assalomu alaykum! Bu Farg'ona vodiysi (" + cities.join(", ") + ") narxlari boti.\n\n" +
  "/narx sut — mahsulot qayerda arzon\n" +
  "/narx kartoshka Andijon — bitta shaharda\n" +
  "/aksiya — hozirgi aksiyalar\n" +
  "Yoki shunchaki mahsulot nomini yozing.\n\n" +
  "/ping, /status — bot ishlayaptimi";

/** Today in Tashkent (UTC+5, no daylight saving), as YYYY-MM-DD. */
export function today(now = Date.now()) {
  return new Date(now + 5 * 3600 * 1000).toISOString().slice(0, 10);
}

export function fold(text) {
  return String(text || "").toLowerCase().replace(/[‘’ʻʼ`´]/g, "'").trim();
}

export function som(value) {
  return String(Math.round(value)).replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " so'm";
}

function date(iso) {
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
}

function sizeLabel(product) {
  const size = String(Number(product[3])).replace(".", ",");
  return `${size} ${UNITS[product[2]] || product[2]}`;
}

export function productLabel(product) {
  return [product[0], product[1], sizeLabel(product)].filter(Boolean).join(", ");
}

export function promotionRunning(offer, day) {
  return offer[1] !== null && (!offer[2] || offer[2] >= day);
}

export function effectivePrice(offer, day) {
  return offer[1] !== null && !promotionRunning(offer, day) ? offer[1] : offer[0];
}

export function findProducts(snapshot, words) {
  const wanted = words.map(fold).filter(Boolean);
  if (!wanted.length) return [];
  return snapshot.products.filter((p) => {
    const haystack = fold(`${p[0]} ${p[1]}`);
    return wanted.every((w) => haystack.includes(w));
  });
}

function splitCity(snapshot, words) {
  if (words.length > 1) {
    const last = fold(words[words.length - 1]);
    const index = snapshot.cities.findIndex((c) => fold(c) === last);
    if (index >= 0) return [words.slice(0, -1), index];
  }
  return [words, null];
}

export function priceAnswer(snapshot, rawWords, day = today()) {
  const [words, city] = splitCity(snapshot, rawWords);
  if (!words.length) return HELP;
  const products = findProducts(snapshot, words);
  if (!products.length) {
    const names = snapshot.products.slice(0, 8).map((p) => p[0]).join(", ");
    return `“${words.join(" ")}” topilmadi.\nBor mahsulotlar, masalan: ${names}.\n\n${HELP}`;
  }
  const blocks = [];
  for (const product of products.slice(0, MAX_PRODUCTS)) {
    const offers = product[5]
      .filter((o) => city === null || snapshot.stores[o[3]][1] === city)
      // Same order as worker/prices.py: price, then store name.
      .sort((a, b) => effectivePrice(a, day) - effectivePrice(b, day) ||
        (snapshot.stores[a[3]][0] < snapshot.stores[b[3]][0] ? -1 :
         snapshot.stores[a[3]][0] > snapshot.stores[b[3]][0] ? 1 : 0));
    const title = `🛒 ${productLabel(product)}`;
    if (!offers.length) {
      const where = city !== null ? ` ${snapshot.cities[city]}da` : "";
      blocks.push(`${title}\nHozircha${where} narx yo'q.`);
      continue;
    }
    const lines = [title];
    offers.slice(0, MAX_STORES).forEach((o, i) => {
      const [storeName, cityIndex] = snapshot.stores[o[3]];
      const store = city !== null ? storeName : `${storeName} (${snapshot.cities[cityIndex]})`;
      let line = `${i + 1}. ${store} — ${som(effectivePrice(o, day))}`;
      if (promotionRunning(o, day)) line += " 🔥 aksiya";
      lines.push(line);
    });
    if (offers.length > MAX_STORES) {
      const dearest = effectivePrice(offers[offers.length - 1], day);
      lines.push(`Eng qimmat: ${som(dearest)} (${offers.length} ta do'kon)`);
    }
    const newest = offers.map((o) => o[4]).sort().pop();
    lines.push(`Narxlar ${date(newest)} holatiga.`);
    blocks.push(lines.join("\n"));
  }
  if (products.length > MAX_PRODUCTS) {
    blocks.push(`Yana ${products.length - MAX_PRODUCTS} ta mahsulot topildi: aniqroq yozing.`);
  }
  return blocks.join("\n\n");
}

const promotionsMemo = new WeakMap();

/** Same answer for the same price list and day: computed once (the free
 *  plan allows only 10 ms of CPU per message). */
export function promotionsAnswer(snapshot, day = today()) {
  const memo = promotionsMemo.get(snapshot);
  if (memo && memo.day === day) return memo.text;
  const text = computePromotions(snapshot, day);
  promotionsMemo.set(snapshot, { day, text });
  return text;
}

function computePromotions(snapshot, day) {
  const promotions = [];
  for (const product of snapshot.products) {
    for (const offer of product[5]) {
      if (!promotionRunning(offer, day)) continue;
      const discount = Math.round((100 * (offer[1] - offer[0])) / offer[1]);
      promotions.push([discount, product, offer]);
    }
  }
  if (!promotions.length) return "Hozir aksiyalar yo'q.";
  promotions.sort((a, b) => b[0] - a[0] || a[1][0].localeCompare(b[1][0]));
  const lines = ["🔥 Hozirgi aksiyalar:"];
  for (const [discount, product, offer] of promotions.slice(0, MAX_PROMOTIONS)) {
    const [storeName, cityIndex] = snapshot.stores[offer[3]];
    let line = `• ${productLabel(product)} — ${storeName} (${snapshot.cities[cityIndex]}): ` +
      `${som(offer[0])} (${som(offer[1])} o'rniga, −${discount}%)`;
    if (offer[2]) line += `, ${date(offer[2])} gacha`;
    lines.push(line);
  }
  if (promotions.length > MAX_PROMOTIONS) {
    lines.push(`…va yana ${promotions.length - MAX_PROMOTIONS} ta.`);
  }
  return lines.join("\n");
}

/** The bot's reply to a message text, or null when it should stay quiet. */
export function reply(snapshot, text, isPrivate) {
  const trimmed = String(text || "").trim();
  if (!trimmed) return null;
  const [first, ...rest] = trimmed.split(/\s+/);
  if (first.startsWith("/")) {
    const command = first.slice(1).split("@")[0].toLowerCase();
    switch (command) {
      case "start":
      case "help":
        return START(snapshot.cities);
      case "ping":
        return "pong";
      case "narx":
        return priceAnswer(snapshot, rest);
      case "aksiya":
        return promotionsAnswer(snapshot);
      case "status":
        return `Bot ishlayapti. ${snapshot.products.length} ta mahsulot, ` +
          `narxlar ro'yxati ${String(snapshot.generated || "").replace("T", " ").slice(0, 16)} (UTC) holatiga.`;
      default:
        return isPrivate ? HELP : null;
    }
  }
  return isPrivate ? priceAnswer(snapshot, trimmed.split(/\s+/).slice(0, 6)) : null;
}
