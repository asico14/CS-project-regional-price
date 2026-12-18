import asyncio
import unittest
from datetime import date, datetime
from types import SimpleNamespace

from tests.helpers import make_db

import bot
import datasync
import ledger as ledger_mod
import prices

DAY = date(2026, 12, 10)

SCHEMA = """
CREATE TABLE locations_city (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE locations_store (id INTEGER PRIMARY KEY, name TEXT, city_id INTEGER,
                              is_active BOOL DEFAULT 1);
CREATE TABLE catalog_product (id INTEGER PRIMARY KEY, name TEXT, brand TEXT DEFAULT '',
                              unit TEXT, unit_size DECIMAL, is_active BOOL DEFAULT 1);
CREATE TABLE catalog_price (id INTEGER PRIMARY KEY AUTOINCREMENT, product_id INTEGER,
                            store_id INTEGER, price INTEGER, regular_price INTEGER,
                            promo_until DATE, observed_on DATE, created_at DATETIME);
INSERT INTO locations_city VALUES (1, 'Andijon'), (2, 'Farg''ona');
INSERT INTO locations_store VALUES (1, 'Korzinka', 1, 1), (2, 'Makro', 2, 1),
                                   (3, 'Havas', 2, 1), (4, 'Yopiq', 1, 0);
INSERT INTO catalog_product VALUES (1, 'Sut 3.2%', 'Nestle', 'l', '0.900', 1),
                                   (2, 'Mol go''shti', '', 'kg', '1.000', 1),
                                   (3, 'Eski choy', '', 'pack', '1', 0);
"""


def make_prices_db():
    conn = make_db()
    conn.executescript(SCHEMA)
    return conn


def add_price(conn, product, store, price, regular=None, until=None, day="2026-12-09"):
    conn.execute(
        "INSERT INTO catalog_price (product_id, store_id, price, regular_price, "
        "promo_until, observed_on, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (product, store, price, regular, until, day, day + " 10:00:00"),
    )


class PriceAnswerTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_prices_db()
        add_price(self.conn, 1, 1, 15000, day="2026-11-01")  # older row, ignored
        add_price(self.conn, 1, 1, 12000)
        add_price(self.conn, 1, 2, 9800, regular=12900, until="2026-12-20")
        add_price(self.conn, 1, 3, 11000, regular=14000, until="2026-12-01")  # ended
        add_price(self.conn, 1, 4, 1000)  # closed store

    def test_cheapest_first_with_promotion_mark(self):
        text = prices.price_answer(self.conn, ["sut"], DAY)
        lines = text.splitlines()
        self.assertEqual(lines[0], "🛒 Sut 3.2%, Nestle, 0,9 litr")
        self.assertEqual(lines[1], "1. Makro (Farg'ona) — 9 800 so'm 🔥 aksiya")
        self.assertEqual(lines[2], "2. Korzinka (Andijon) — 12 000 so'm")
        # The promotion at Havas has ended: the regular price counts.
        self.assertEqual(lines[3], "3. Havas (Farg'ona) — 14 000 so'm")
        self.assertIn("09.12.2026", text)
        self.assertNotIn("Yopiq", text)

    def test_city_and_apostrophes(self):
        text = prices.price_answer(self.conn, ["SUT", "farg‘ona"], DAY)
        self.assertIn("1. Makro — 9 800 so'm", text)
        self.assertNotIn("Korzinka", text)
        add_price(self.conn, 2, 1, 105000)
        self.assertIn("Korzinka (Andijon) — 105 000 so'm",
                      prices.price_answer(self.conn, ["go‘sht"], DAY))

    def test_no_prices_unknown_and_empty(self):
        self.assertIn("Hozircha narx yo'q", prices.price_answer(self.conn, ["go'sht"], DAY))
        unknown = prices.price_answer(self.conn, ["banan"], DAY)
        self.assertIn("“banan” topilmadi", unknown)
        self.assertNotIn("Eski choy", unknown)  # inactive products are hidden
        self.assertEqual(prices.price_answer(self.conn, [], DAY), prices.HELP)

    def test_promotions(self):
        text = prices.promotions_answer(self.conn, DAY)
        self.assertIn("Sut 3.2%, Nestle, 0,9 litr — Makro (Farg'ona): 9 800 so'm "
                      "(12 900 so'm o'rniga, −24%), 20.12.2026 gacha", text)
        self.assertNotIn("Havas", text)
        self.assertEqual(prices.promotions_answer(make_prices_db(), DAY),
                         "Hozir aksiyalar yo'q.")

    def test_daily_digest_leaves_out_old_data(self):
        text, fingerprint = prices.daily_digest(self.conn, DAY)
        self.assertTrue(text.startswith("🔥 Bugungi aksiyalar — 10.12.2026"))
        self.assertIn("Makro", text)
        self.assertEqual(fingerprint, prices.daily_digest(self.conn, DAY)[1])
        # 14+ days without new prices: nothing to post.
        self.assertIsNone(prices.daily_digest(self.conn, date(2027, 1, 5)))


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text):
        self.sent.append((chat_id, text))


class DailyPostTests(unittest.TestCase):
    def setUp(self):
        self.conn = make_prices_db()
        add_price(self.conn, 1, 2, 9800, regular=12900, until="2026-12-20")
        self.ledger = ledger_mod.new("x")
        self.saves = 0
        self.bot = FakeBot()

    def save(self):
        self.saves += 1

    def run_at(self, day, hour):
        now = datetime(day.year, day.month, day.day, hour, tzinfo=prices.TASHKENT)
        return asyncio.run(datasync.post_daily_digest(
            self.bot, self.conn, self.ledger, self.save, "@channel", now))

    def test_once_a_day_after_nine_and_only_when_changed(self):
        self.assertEqual(self.run_at(DAY, 8), "not yet time")
        self.assertEqual(self.run_at(DAY, 9), "posted")
        self.assertEqual(self.run_at(DAY, 15), "already done today")
        self.assertEqual(len(self.bot.sent), 1)
        self.assertEqual(self.bot.sent[0][0], "@channel")
        next_day = date(2026, 12, 11)
        self.assertEqual(self.run_at(next_day, 9), "promotions unchanged")
        add_price(self.conn, 2, 1, 90000, regular=105000, day="2026-12-11")
        self.assertEqual(self.run_at(date(2026, 12, 12), 9), "posted")
        self.assertEqual(len(self.bot.sent), 2)

    def test_nothing_to_post(self):
        self.conn.execute("DELETE FROM catalog_price")
        self.assertEqual(self.run_at(DAY, 10), "no promotions")
        self.assertEqual(self.bot.sent, [])
        self.assertEqual(self.ledger["digest"]["date"], "2026-12-10")


class FakeMessage:
    def __init__(self, text=""):
        self.text = text
        self.replies = []

    async def reply_text(self, text):
        self.replies.append(text)


class BotCommandTests(unittest.TestCase):
    def call(self, handler, conn, args=None, text=""):
        message = FakeMessage(text)
        update = SimpleNamespace(message=message)
        context = SimpleNamespace(
            args=args, application=SimpleNamespace(bot_data={"db": conn} if conn else {}))
        asyncio.run(handler(update, context))
        return message.replies

    def test_narx_aksiya_and_plain_text(self):
        conn = make_prices_db()
        add_price(conn, 1, 2, 9800, regular=12900)
        (reply,) = self.call(bot.narx, conn, args=["sut"])
        self.assertIn("Makro", reply)
        (reply,) = self.call(bot.narx_text, conn, text="sut")
        self.assertIn("Makro", reply)
        (reply,) = self.call(bot.aksiya, conn)
        self.assertIn("Hozirgi aksiyalar", reply)

    def test_without_database(self):
        (reply,) = self.call(bot.narx, None, args=["sut"])
        self.assertIn("mavjud emas", reply)

    def test_database_error(self):
        conn = make_db()  # no catalog tables
        with self.assertLogs("worker", "ERROR"):
            (reply,) = self.call(bot.aksiya, conn)
        self.assertIn("o'qib bo'lmadi", reply)


if __name__ == "__main__":
    unittest.main()


class SnapshotTests(unittest.TestCase):
    def test_price_list_for_the_always_on_bot(self):
        conn = make_prices_db()
        conn.executescript("""
            CREATE TABLE catalog_category (id INTEGER PRIMARY KEY, name TEXT, icon TEXT);
            INSERT INTO catalog_category VALUES (1, 'Sut mahsulotlari', '🥛');
            ALTER TABLE catalog_product ADD COLUMN category_id INTEGER DEFAULT 1;
            ALTER TABLE catalog_product ADD COLUMN barcode TEXT DEFAULT '';
            ALTER TABLE catalog_product ADD COLUMN image TEXT DEFAULT '';
            UPDATE catalog_product SET barcode = '4780042470011', image = 'products/x.jpg' WHERE id = 1;
        """)
        add_price(conn, 1, 1, 12000)
        add_price(conn, 1, 2, 9800, regular=12900, until="2026-12-20")
        add_price(conn, 1, 4, 100)  # closed store: left out
        post_id = conn.execute(
            "INSERT INTO posts_post (body, status, telegram_message_id, comments_enabled, "
            "published_at) VALUES ('x', 'published', 77, 0, ?)",
            (datasync_now := "2026-12-10 08:00:00.000000",)).lastrowid
        import datasync
        from datetime import datetime, timezone
        import tempfile, os
        photos = tempfile.mkdtemp()
        open(os.path.join(photos, "4780042470011.jpg"), "wb").close()
        snap = datasync.build_snapshot(conn, now=datetime(2026, 12, 10, 9, tzinfo=timezone.utc),
                                       photo_dir=photos)
        self.assertEqual(snap["v"], 2)
        self.assertEqual(snap["cities"], ["Andijon", "Farg'ona"])
        self.assertEqual(snap["categories"], [["Sut mahsulotlari", "🥛"]])
        milk = next(p for p in snap["products"] if p["n"] == "Sut 3.2%")
        self.assertEqual((milk["i"], milk["b"], milk["u"], milk["s"], milk["c"]),
                         (1, "Nestle", "l", 0.9, 0))
        self.assertEqual(milk["ph"], "4780042470011")
        self.assertEqual([o[0] for o in milk["o"]], [9800, 12000])  # cheapest first
        self.assertEqual(milk["o"][0][1:3], [12900, "2026-12-20"])
        meat = next(p for p in snap["products"] if p["n"] == "Mol go'shti")
        self.assertNotIn("ph", meat)
        self.assertNotIn("Eski choy", [p["n"] for p in snap["products"]])  # inactive
        self.assertEqual(snap["comments"], {"77": 0})
        self.assertTrue(post_id)
