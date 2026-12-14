# Regional Price & Deals Channel Platform

A platform for a read-only Telegram channel about prices and deals in the **Fergana Valley** (Qo'qon, Farg'ona, Andijon, Namangan, Marg'ilon).
One operator does all the work in a **Django web app**: entering prices, comparing baskets, writing and scheduling posts.
A **worker** with a Telegram bot publishes the posts on time and controls comments.

| | |
|---|---|
| Stack | Python 3.12, Django 5.2, aiogram 3, SQLite, Docker Compose |
| Services | `web` (Django + admin), `worker` (Telegram publisher) |
| UI language | Uzbek (Latin), ready for Russian |
| Tests | `python manage.py test` (61 tests) |
| Telegram | channel [@RegionalPrice](https://t.me/RegionalPrice), bot [@narxlarimbot](https://t.me/narxlarimbot), linked discussion group `-1005928683220` |

---

## 1. Quick start

**One click:** put the `.env` file (with the bot token) next to `start.cmd`, then double-click **`start.cmd`** on Windows, or run `./start.sh` on macOS/Linux.
The script uses Docker if Docker Desktop is running. Otherwise it creates a Python virtualenv, installs the requirements, migrates, loads demo data, creates the admin from `.env`, and starts the web app and the worker.

**Manually with Docker:**

```bash
git clone <this repo> && cd regional-price
cp .env.example .env          # then paste the bot token into TELEGRAM_BOT_TOKEN (channel and group ids are prefilled)
docker compose up --build
```

Open <http://localhost:8000> and log in with `DJANGO_SUPERUSER_USERNAME` / `DJANGO_SUPERUSER_PASSWORD` from `.env`
(default `admin` / `admin12345`; **change them**).

On every start, `web` automatically:
1. applies migrations, which also create the six rubrics;
2. creates the superuser from `.env` if it does not exist yet;
3. loads demo data if `SEED_DEMO_ON_START=1` and the database is empty.

Without a bot token the whole web app works, and the worker waits with the message `Worker idle: set TELEGRAM_BOT_TOKEN...`.

Useful commands:

```bash
docker compose exec web python manage.py seed_demo --reset   # reload demo data
docker compose exec web python manage.py test                # run the tests
docker compose logs -f worker                                # watch publishing
docker compose down -v                                       # stop and DELETE the database volume
```

### Run without Docker (development)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate && python manage.py createsuperuser && python manage.py seed_demo
python manage.py runserver            # terminal 1
python manage.py run_worker           # terminal 2
```

## 2. Telegram setup (use your own TEST channel)

1. Create a bot with **@BotFather** and copy the token into `TELEGRAM_BOT_TOKEN`.
2. Create a test **channel**. Add the bot as an **admin** with "Post messages".
   Put `@channel_username` (or the numeric id `-100…`) into `TELEGRAM_CHANNEL_ID`.
3. Create a test **group**. In the channel settings, use *Discussion → Add group* to link it.
   Add the bot to the group as an **admin** with "Delete messages".
   As an admin, the bot receives every group message, so privacy mode doesn't matter.
4. Put the group's numeric id (`-100…`) into `TELEGRAM_DISCUSSION_CHAT_ID`.
   To find it, write any message in the group and open `https://api.telegram.org/bot<TOKEN>/getUpdates` while the worker is stopped.
5. Optional (for "Send test"): send `/start` to your bot and put your own user id into `TELEGRAM_TEST_CHAT_ID`.
6. Run `docker compose up -d --force-recreate worker` (a plain restart doesn't re-read `.env`).

## 3. Architecture

```mermaid
flowchart LR
    OP[Operator<br/>browser] -->|HTTP| WEB
    subgraph docker compose
      WEB["web<br/>Django + gunicorn<br/>custom pages, admin"]
      WK["worker<br/>manage.py run_worker<br/>aiogram + scheduler loop"]
      VOL[("app_data volume<br/>db.sqlite3 + media/")]
      WEB --- VOL
      WK --- VOL
    end
    WK -->|sendMessage / sendPhoto| CH[Telegram channel]
    CH -->|automatic copy of each post| GR[Linked discussion group]
    GR -->|updates: copies + comments| WK
    WK -->|deleteMessage = comments off| GR
```

Django apps:

| App | Responsibility |
|---|---|
| `core` | login, dashboard, shared helpers (`StaffRequiredMixin`, hashtag normalisation, `som` filter) |
| `catalog` | City, Store, Category, Product, Price; product, store and price pages; CSV import; `seed_demo` |
| `baskets` | Basket, BasketItem; comparison logic (`baskets/comparison.py`) |
| `posts` | Rubric, Post, PostComment; post editor and preview; hashtags; Telegram HTML; generators; chart images |
| `publisher` | everything Telegram: `telegram.py` (sending), `services.py` (DB state machine), `worker.py` (loop + handlers) |

Every custom page requires a logged-in **staff** user. Anonymous visitors are sent to the login page, and non-staff users get 403.
The Django admin is configured for every model, for the superuser.

## 4. Data model

```mermaid
erDiagram
    City ||--o{ Store : has
    Category ||--o{ Product : groups
    Product ||--o{ Price : "price history"
    Store ||--o{ Price : "price history"
    Basket ||--o{ BasketItem : contains
    Product ||--o{ BasketItem : "is in"
    Rubric ||--o{ Post : classifies
    Post }o--o{ Product : mentions
    Post }o--o{ Store : mentions
    Post }o--o{ City : "targets"
    Post ||--o{ PostComment : receives

    City { string name string name_ru string hashtag UK }
    Store { string name FK city string address url map_url decimal latitude decimal longitude date opened_on bool is_new bool is_active }
    Category { string name UK string name_ru }
    Product { int id PK string name string name_ru FK category string unit string brand text description image photo }
    Price { FK product FK store int price datetime recorded_at bool is_promotion int old_price date promo_start date promo_end FK created_by }
    Basket { string name UK text description }
    BasketItem { FK basket FK product decimal quantity }
    Rubric { slug code UK string name string hashtag int order }
    Post { FK rubric string language text text image photo string extra_hashtags datetime scheduled_at bool comments_enabled string status bigint telegram_message_id bigint discussion_message_id datetime published_at text error_message }
    PostComment { FK post bigint telegram_message_id string author_name text text datetime created_at }
```

Key decisions:

* **Price history is append-only.** A changed price creates a new `Price` row and never updates an old one.
  The current price of a product in a store is the newest row for that (product, store) pair (`PriceQuerySet.latest_per_store`, a correlated subquery).
  With `as_of=`, the same query answers "what was the price a week ago?", which the price-change alerts use.
  An index on `(product, store, -recorded_at)` keeps this fast.
* **Prices are whole so'm** (`PositiveIntegerField` plus a `price > 0` check constraint). Money never goes through floats.
* **A promotion is a price row with `is_promotion=True`**, plus `old_price` (which must be higher) and an optional validity period. It's "active" while it's the newest price for that store **and** today is inside the period.
  A newer normal price ends a promotion early.
* **Stores are never deleted**, only made inactive (`is_active=False`), so their price history stays.
  `PROTECT` on `City → Store` and `Category → Product` prevents accidental mass deletion.
* **Product unique ID** is the primary key (shown in lists and used by the CSV import). Name + brand + unit is unique too, so duplicates can't be created.
* **Rubric is a table, not a hard-coded list.** A new rubric is a new row (admin), and generators find theirs by the stable `code`.
* **Uzbek name required, Russian optional** (`name` / `name_ru`). `Product.display_name(language)` falls back to Uzbek.

## 5. Price comparison (`baskets/comparison.py`)

`compare()` is a pure function (plain data in, plain data out), which makes it easy to test.

1. For every active store (optionally only in one city), it takes the **latest** price of each basket product.
2. Line cost = unit price × quantity (quantity may be 1.5 kg), rounded to whole so'm.
3. A product without a price in a store is **missing**. It's shown as missing and **never counted as 0**.
4. Ranking: stores with the **complete** basket come first, cheapest first.
   Incomplete stores come after them (fewer missing products first, then by partial total), so a store can't "win" because it lacks products.

The product page shows the current price in every store (the cheapest is highlighted with 🏆), the full history and a Chart.js chart (one line per store).

## 6. Posts

* **Rubrics and hashtags.** A post gets its rubric's hashtag, then the hashtags of its cities **and** of the cities of its linked stores, then the operator's extra hashtags.
  Every tag is normalised (`Qo'qon` → `#qoqon`, all Uzbek apostrophe variants removed) and de-duplicated (`posts/hashtags.py`).
* **Telegram HTML.** The operator may use `<b> <i> <u> <s> <code> <pre> <blockquote> <a href="https://…">`.
  `telegram_html.sanitize()` keeps exactly these tags and escapes everything else, so `Narx < 10 000 & arzon` is sent correctly.
  Links must be `http(s)://` or `tg://`, so a `javascript:` link can't reach the preview. Unclosed or misnested tags are rejected by the form.
* **Length limits.** 4096 characters for a text message and 1024 for a photo caption.
  They're counted **after HTML parsing, with the hashtags included, in UTF-16 units** (like Telegram counts, so an emoji counts as 2).
  The form refuses to save a post that is too long, and the preview shows a live counter.
* **Preview.** The editor sends the form to `/posts/preview/`. The server builds the **same** HTML that the worker will send (`compose_message`), and the page shows it in a Telegram-like bubble.
* **Generators** create **drafts** from data, which the operator then edits and schedules:
  promotions (city or store), product prices (all stores, cheapest first, with a chart image), basket comparison (per city), and new store.
  Reviews, life hacks and news are written by hand.
* **Statuses:** `draft → scheduled → publishing → published`, or `→ failed` (the operator edits and reschedules).
  A published post can't be edited, because Telegram is already the source of truth.

### Language and future Russian support

* All UI text goes through gettext (`{% trans %}`, `gettext_lazy`). `LANGUAGE_CODE="uz"`, `LANGUAGES` has `uz` and `ru`, and a language switcher is in the navbar.
* Generator texts live in `templates/posts/generators/*.html` with `{% blocktrans %}` and are rendered inside `translation.override(post.language)`. No wording is hard-coded in Python.
* Products, categories, cities and rubrics have optional Russian names, and posts have a `language` field (default `uz`).
* Adding Russian later needs no code changes:
  `python manage.py makemessages -l ru` → translate `locale/ru/LC_MESSAGES/django.po` → `python manage.py compilemessages` (needs GNU gettext) → commit both files.

## 7. Scheduling (worker)

`python manage.py run_worker` runs **one asyncio event loop** with two tasks:

1. **Scheduler loop:** every `WORKER_POLL_INTERVAL` seconds (default 15) it publishes due posts and applies "comments off" to published posts.
2. **aiogram polling:** it receives messages from the discussion group (post copies and comments).

**Why our own loop and not Celery?** There is exactly one periodic job and one SQLite database.
Celery would need a broker (Redis/RabbitMQ) and extra containers for no gain.
All state is in the database, so the loop survives restarts. A post goes out at most ~15 s after its time, which is fine for a news channel.

**Why aiogram 3?** It is asyncio-native, so polling the discussion group and the scheduler share one process and one event loop with very little code.
Database work runs in `sync_to_async`, because the Django ORM is synchronous.

**Time zone:** `TIME_ZONE="Asia/Tashkent"` with `USE_TZ=True`. The form takes Tashkent local time, and the database stores UTC.

### How a post is never published twice

```
UPDATE post SET status='publishing' WHERE id=? AND status='scheduled'   -- claim
   → only the caller that changed 1 row continues
send to Telegram
UPDATE post SET status='published', telegram_message_id=?               -- record
```

* The **claim** is one atomic SQL statement. Two loop iterations, two workers, or an operator saving the form at the same moment can't all own the post.
* The operator's edit form checks the status **inside a transaction that already holds the SQLite write lock** (`transaction_mode="IMMEDIATE"`).
  So "edit" and "claim" can't interleave, and a post that is being sent can't be rescheduled.
* **Crash between send and record:** the post stays `publishing`. At the next start, `recover_interrupted()` turns it into `failed` with the message "check the channel; reschedule if missing". It is **never** resent automatically.
* **Network timeout / Telegram 5xx:** the message *may* have been delivered → `failed` (uncertain), with no automatic retry.
* **Telegram answered with an error** (bad HTML, no rights, chat not found): certainly not sent → `failed` with Telegram's error text.
* **Flood limit (429 RetryAfter):** certainly not sent → back to `scheduled`, and the worker waits `retry_after` seconds.

This is a deliberate **at-most-once** design. A missing post is fixed with one click, but a duplicate in a channel with a big audience can't be undone.
(Run exactly one worker. The claim still prevents duplicates if two run, but startup recovery from one worker could mark the other's in-flight post as failed.)

## 8. Comments on / off

The Bot API has **no "disable comments for this post" setting**. Comments exist because Telegram copies every channel post into the linked discussion group.
That copy (`is_automatic_forward=True`) is the root of the post's comment thread. Our mechanism:

| Situation | What happens |
|---|---|
| Post published with comments **ON** | The worker sees the group copy, saves its id in `discussion_message_id`, and stores incoming comments in `PostComment` (shown on the post page). |
| Post published with comments **OFF** | The worker sees the group copy and **deletes it**. With no thread root, the channel post has no "Comment" button. |
| Comments switched **OFF after** publishing | The "Izohlarni o'chirish" button sets `comments_enabled=False`. Within one loop the worker deletes the thread root. **Existing comments disappear** with it, and the operator confirms this first. |
| A comment sneaks in during the gap | Fallback: replies in a thread of a comments-off post are deleted. |

Limitations:

* **Before publishing**, the setting can be changed freely. It's just a field.
* **After publishing**, comments can only be turned **off**, never back **on**. The Bot API can't recreate the link between a post and a new thread, so the UI doesn't offer it.
* The setting is applied **right after publishing** (seconds). For a moment the Comment button can be visible.
* The bot must be an admin of the group with **Delete messages**, and `TELEGRAM_DISCUSSION_CHAT_ID` must be set. Otherwise every post keeps comments, and the worker logs a warning.
* Posts sent to the channel manually (not by this platform) are ignored.
* If the worker is down when a post is copied, Telegram keeps the update for up to 24 h and the worker handles it when it comes back.

## 9. Error handling summary

| Where | Problem | Behaviour |
|---|---|---|
| Post form | text too long, broken tags, time in the past | form error, nothing saved |
| Price form / sheet / CSV | non-number, promo without a higher old price, unknown product | field errors. CSV: **nothing** saved, line-numbered report |
| Worker | see §7 | every post ends in `published` or `failed` with a reason. Failed posts are listed on the dashboard |
| Worker loop | unexpected exception | logged, and the next iteration runs normally |
| Comments off | Telegram API error | retried in the next loop. "Already deleted" counts as done |
| Missing config | no bot token / channel | worker waits and logs which variables are missing (no restart loop) |
| SQLite | two processes writing | WAL mode, 20 s busy timeout, IMMEDIATE transactions |

## 10. Bonus features

1. **Chart image in price posts.** The price generator attaches a matplotlib step chart (8 weeks, one line per store), but only if the caption still fits in 1024 characters.
2. **Comment collection.** The worker stores comments, and the post page shows "Obunachilar fikrlari".
3. **"Send test" button.** It sends the exact post to the operator's private chat (`TELEGRAM_TEST_CHAT_ID`).
4. **Bulk CSV import.** Upload prices from a CSV (Excel → "CSV UTF-8"). It's all-or-nothing, with an error report and a template download.
5. **Price change alerts.** The dashboard lists products whose price moved more than `PRICE_ALERT_THRESHOLD_PERCENT` (default 10) against one week ago.
6. **CI.** GitHub Actions runs migrations check, `manage.py check`, the tests and a `docker compose` smoke test on every push.

Usability extras for daily price entry: the last store is remembered, the current price is shown as a hint, the last 15 entries are listed, and dropdowns are searchable.
There's also a **per-store price sheet**: all products of one store on one page, where you type only the prices that changed.

## 11. Tests

```bash
python manage.py test        # or: docker compose exec web python manage.py test
```

| Area | File |
|---|---|
| Basket comparison: ranking, missing ≠ 0, rounding, latest price, city filter | `baskets/tests.py` |
| Hashtag building and normalisation | `posts/tests/test_hashtags.py` |
| Telegram HTML escaping, length counting, tag checks | `posts/tests/test_telegram_html.py` |
| Length validation (4096 / 1024 incl. hashtags), scheduling rules | `posts/tests/test_forms.py` |
| Selecting due posts, claim-once, crash recovery, every worker error path | `publisher/tests.py` |
| Generators | `posts/tests/test_generators.py` |
| Price history queries, promotions, price alerts, CSV import | `catalog/tests.py` |
| Every page opens for staff, 302 for anonymous, 403 for non-staff, main operator flows | `core/tests.py` |

## 12. Known limitations

* SQLite and the at-most-once design assume **one** worker and a small team. For more operators, move to PostgreSQL. The code doesn't change, only `DATABASES`.
* Photos are served by Django itself (fine for one operator). A public deployment should put nginx or object storage in front and use HTTPS.
* Comments can't be re-enabled after publishing (Bot API limitation, §8).
* Albums (several photos in one post) and editing already published messages aren't supported.
* Only the Uzbek translation exists today. Russian is configured but not translated (§6).
* Bootstrap, Tom Select and Chart.js load from a CDN, so the operator's browser needs internet (it does anyway, for Telegram).
