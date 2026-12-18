import { test } from "node:test";
import assert from "node:assert/strict";
import {
  prepare, screenForText, screenForButton, productScreen, mainMenu, MENU, today, som,
} from "../src/prices.js";
import { searchLib } from "../src/search.js";
import { appScript } from "../src/site.js";

const S = searchLib();
const DAY = "2026-12-10";
const SITE = "https://example.workers.dev/";
const snapshot = prepare({
  v: 2,
  generated: "2026-12-10T08:00:00Z",
  cities: ["Andijon", "Farg'ona"],
  stores: [["Korzinka", 0], ["Makro", 1], ["Havas", 1]],
  categories: [["Sut mahsulotlari", "🥛"], ["Choy va qahva", "☕"], ["Sneklar", "🍿"], ["Go'sht", "🥩"]],
  products: [
    { i: 11, n: "Молоко ультрапастеризованное Lactel 2%", b: "Lactel", u: "l", s: 1, c: 0, o: [
      [12000, null, null, 0, "2026-12-09"],
      [9800, 12900, "2026-12-20", 1, "2026-12-09"],
      [11000, 14000, "2026-12-01", 2, "2026-12-08"], // promotion ended
    ] },
    { i: 12, n: "Кефир", b: "Dobroe", u: "l", s: 0.9, c: 0, o: [[8000, null, null, 0, "2026-12-09"]] },
    { i: 21, n: "Jacobs Monarch", b: "Jacobs", u: "pc", s: 1, c: 1, o: [[23900, 33900, null, 1, "2026-12-09"]] },
    { i: 22, n: "Чай зелёный", b: "Shoh", u: "kg", s: 0.1, c: 1, o: [] },
    { i: 31, n: "Чипсы (Сметана и зелень)", b: "Lay's", u: "kg", s: 0.081, c: 2, o: [[9000, null, null, 0, "2026-12-09"]] },
    { i: 41, n: "Колбаса Докторская", b: "Toxtaniyoz Ota", u: "pc", s: 1, c: 3, o: [[42000, null, null, 2, "2026-12-09"]] },
  ],
  comments: { "77": 0 },
});

const names = (text) => S.search(snapshot, text).products.map((p) => p.i);

test("Uzbek words find Russian names", () => {
  assert.deepEqual(names("sut"), [11, 12]); // the milk first, then other dairy
  assert.deepEqual(names("kofe"), [21]);
  assert.deepEqual(names("qahva"), [21, 22]); // coffee, then its category
  assert.deepEqual(names("choy"), [22, 21]); // tea first, then the tea & coffee category
  assert.deepEqual(names("chips"), [31]);
  assert.deepEqual(names("kolbasa"), [41]);
  assert.deepEqual(names("go'sht"), [41]);
  assert.deepEqual(names("qatiq"), [12]);
});

test("Cyrillic, endings, brands and several words", () => {
  assert.deepEqual(names("молоко"), [11]);
  assert.deepEqual(names("sutli"), [11, 12]);
  assert.deepEqual(names("lactel"), [11]);
  assert.deepEqual(names("LAYS"), [31]);
  assert.deepEqual(names("sut lactel"), [11]);
  assert.equal(S.search(snapshot, "banan").products.length, 0);
});

test("short words do not match inside other words", () => {
  assert.deepEqual(names("un"), []); // "un" is flour, not the letters in "ultrapasterizovannoe"
});

test("product screen: cheapest first, promotion, savings, buttons", () => {
  const screen = productScreen(snapshot, snapshot.products[0], null, DAY, SITE);
  const lines = screen.text.split("\n");
  assert.equal(lines[0], "🥛 Молоко ультрапастеризованное Lactel 2%");
  assert.match(screen.text, /1\. Makro \(Farg'ona\) — 9 800 so'm 🔥 −24% \(20\.12 gacha\)/);
  assert.match(screen.text, /3\. Havas \(Farg'ona\) — 14 000 so'm/);
  assert.match(screen.text, /tejaysiz/);
  const flat = screen.keyboard.flat();
  assert.ok(flat.some((b) => b.url === SITE + "#p=11"));
  assert.ok(flat.some((b) => b.callback_data === "cities"));
});

test("city filter", () => {
  const screen = productScreen(snapshot, snapshot.products[0], 0, DAY, SITE);
  assert.match(screen.text, /1\. Korzinka \(Andijon\) — 12 000 so'm/);
  assert.doesNotMatch(screen.text, /Makro/);
  const meat = productScreen(snapshot, snapshot.products[5], 0, DAY, SITE);
  assert.match(meat.text, /Andijonda hozircha narx yo'q/);
});

test("search screen lists products as buttons", () => {
  const screen = screenForText(snapshot, "sut", true, null, DAY, SITE);
  assert.match(screen.text, /“sut” — 2 ta mahsulot/);
  assert.deepEqual(screen.keyboard.slice(0, 2).map((r) => r[0].callback_data), ["p:11", "p:12"]);
  assert.match(screen.keyboard[0][0].text, /^🔥 Lactel/);
  const none = screenForText(snapshot, "banan", true, null, DAY, SITE);
  assert.match(none.text, /topilmadi/);
  assert.ok(none.keyboard.flat().some((b) => b.callback_data === "c:0:0"));
});

test("menu buttons, commands and groups", () => {
  assert.match(screenForText(snapshot, MENU.search, true, null, DAY, SITE).text, /Mahsulot nomini yozing/);
  assert.match(screenForText(snapshot, MENU.promotions, true, null, DAY, SITE).text, /Aksiyalar/);
  assert.match(screenForText(snapshot, MENU.categories, true, null, DAY, SITE).text, /Toifani tanlang/);
  assert.equal(screenForText(snapshot, "/start", true, null, DAY, SITE).menu, true);
  assert.equal(screenForText(snapshot, "/ping", false, null, DAY, SITE).text, "pong");
  assert.match(screenForText(snapshot, "/narx@narxlarimbot kofe", false, null, DAY, SITE).text, /kofe/);
  assert.equal(screenForText(snapshot, "sut", false, null, DAY, SITE), null); // groups: commands only
  const menu = mainMenu(SITE);
  assert.equal(menu.keyboard[2][0].web_app.url, SITE);
});

test("buttons: product, category, promotions, paging, cities", () => {
  assert.match(screenForButton(snapshot, "p:21", null, DAY, SITE).text, /Jacobs Monarch/);
  assert.match(screenForButton(snapshot, "c:1:0", null, DAY, SITE).text, /Choy va qahva — 2 ta/);
  const promo = screenForButton(snapshot, "a:0", null, DAY, SITE);
  assert.match(promo.text, /−29%/);
  assert.doesNotMatch(promo.text, /Havas/); // ended promotion
  assert.match(screenForButton(snapshot, "cities", 1, DAY, SITE).keyboard.flat().find((b) => b.callback_data === "city:1").text, /^✅/);
  assert.match(screenForButton(snapshot, "p:999", null, DAY, SITE).text, /endi ro'yxatda yo'q/);
  for (const row of screenForButton(snapshot, "s:0:sut", null, DAY, SITE).keyboard) {
    for (const b of row) if (b.callback_data) assert.ok(new TextEncoder().encode(b.callback_data).length <= 64);
  }
});

test("helpers and the website script", () => {
  assert.equal(som(1234567), "1 234 567 so'm");
  assert.equal(today(Date.UTC(2026, 11, 31, 20, 0)), "2027-01-01"); // Tashkent is UTC+5
  const js = appScript(searchLib.toString(), "https://photos/");
  assert.doesNotThrow(() => new Function(js)); // valid JavaScript for the browser
});
