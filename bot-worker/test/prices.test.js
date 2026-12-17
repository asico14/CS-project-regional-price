import { test } from "node:test";
import assert from "node:assert/strict";
import { priceAnswer, promotionsAnswer, reply, today, som } from "../src/prices.js";

const DAY = "2026-12-10";
const snapshot = {
  generated: "2026-12-10T08:00:00Z",
  cities: ["Andijon", "Farg'ona"],
  stores: [["Korzinka", 0], ["Makro", 1], ["Havas", 1]],
  products: [
    ["Sut 3.2%", "Lactel", "l", 0.9, "Sut", [
      [12000, null, null, 0, "2026-12-09"],
      [9800, 12900, "2026-12-20", 1, "2026-12-09"],
      [11000, 14000, "2026-12-01", 2, "2026-12-08"], // promotion ended
    ]],
    ["Mol go'shti", "", "kg", 1, "Go'sht", []],
  ],
  comments: { "77": 0 },
};

test("cheapest first, promotion mark, ended promotion at its regular price", () => {
  const lines = priceAnswer(snapshot, ["sut"], DAY).split("\n");
  assert.equal(lines[0], "🛒 Sut 3.2%, Lactel, 0,9 litr");
  assert.equal(lines[1], "1. Makro (Farg'ona) — 9 800 so'm 🔥 aksiya");
  assert.equal(lines[2], "2. Korzinka (Andijon) — 12 000 so'm");
  assert.equal(lines[3], "3. Havas (Farg'ona) — 14 000 so'm");
  assert.match(lines[4], /09\.12\.2026/);
});

test("city filter and apostrophes", () => {
  assert.match(priceAnswer(snapshot, ["SUT", "farg‘ona"], DAY), /1\. Makro — 9 800 so'm/);
  assert.match(priceAnswer(snapshot, ["go‘sht"], DAY), /Hozircha narx yo'q/);
  assert.match(priceAnswer(snapshot, ["banan"], DAY), /“banan” topilmadi/);
});

test("promotions list", () => {
  assert.match(promotionsAnswer(snapshot, DAY), /Makro \(Farg'ona\): 9 800 so'm \(12 900 so'm o'rniga, −24%\), 20\.12\.2026 gacha/);
  assert.doesNotMatch(promotionsAnswer(snapshot, DAY), /Havas/);
});

test("commands and plain text", () => {
  assert.equal(reply(snapshot, "/ping", true), "pong");
  assert.match(reply(snapshot, "/start@narxlarimbot", false), /Farg'ona vodiysi/);
  assert.match(reply(snapshot, "/status", true), /2 ta mahsulot/);
  assert.match(reply(snapshot, "sut", true), /Lactel/);
  assert.equal(reply(snapshot, "sut", false), null); // groups: only commands
  assert.equal(reply(snapshot, "/unknown", false), null);
});

test("helpers", () => {
  assert.equal(som(1234567), "1 234 567 so'm");
  assert.equal(today(Date.UTC(2026, 11, 31, 20, 0)), "2027-01-01"); // Tashkent is UTC+5
});
