# Regional Price & Deals — Fergana Valley Channel Platform

Course project (CS Python, TTPU 2026-27).

A Django-managed Telegram channel platform for the Fergana Valley region
(Qo'qon, Farg'ona, Andijon, Namangan, Marg'ilon). It helps subscribers save
money with promotions, price tracking, price comparison, product reviews,
life hacks, and store news.

Editors record prices in a small back office. The platform compares stores
and baskets, writes channel posts in Uzbek or Russian, and a Telegram bot
worker publishes the scheduled posts to the channel.

**Status:** Complete (Parts 1–30), plus production mode and full Uzbek/Russian
translation of the back office.

## Features
- **Locations and catalog:** cities, districts, stores, categories and
  products, managed in the back office and in the Django admin.
- **Price history:** an append-only `Price` table (each row is one price of a
  product in a store on a day). Promotions are prices that have a regular
  price and an optional end date.
- **Fast daily price entry:** pick a store and a day, then type the prices
  of all products on one page. Enter jumps to the next product and the last
  known price is shown.
- **Product photos:** every product can have a photo, shown in the product
  list and on its page and attached to generated price and promotion posts.
  Products without a good photo show a designed tile (category icon,
  brand, size) instead of a poor snapshot.
- **Demo catalogue:** 360 real branded products sold in Uzbekistan (Lactel,
  PureMilky, Dobroe, Makfa, UzRice, Hydrolife, Coca-Cola, Roshen, Persil
  and more) in 13 categories, from the Open Food Facts database
  (`web/catalog/demo_catalog/catalog.json`, with real barcodes). 110 of
  them have a hand-picked pack photo (CC BY-SA 3.0, credited on the page).
  Their prices are generated demo data. `seed_demo --replace-catalog`
  swaps the catalogue into an existing database.
- **Two themes:** light in the colours of the flag of Uzbekistan, and a
  dark "premium" theme in emerald, champagne gold and ivory; the 🌓 button
  switches, otherwise the device setting decides. Text contrast meets WCAG
  AA in both.
- **Product page:** the current price in every store, with the cheapest one
  highlighted, the price per kg/litre, and a Chart.js price history over 30,
  90 or 365 days.
- **Baskets:** a shopping list compared across stores. Stores that miss
  products get an estimated total and are ranked after complete ones.
- **Posts:** rubric, language, optional photo, city, hashtags, schedule and
  comments on/off. The editor shows a live Telegram-style preview and
  enforces Telegram's length limits.
- **Generators:** create a draft post from a promotion, a product's prices,
  a basket comparison or a new store.
- **Dashboard:** counts, upcoming posts, recent failures, and stores without
  fresh prices.
- **Worker:** publishes due posts, never sends a post twice, and can switch
  comments off for a single post.
- **Bot on its own:** anyone can ask the bot for prices without the back
  office: `/narx sut` (cheapest stores), `/narx kartoshka Andijon` (one
  city), `/aksiya` (running promotions), or just the product name in a
  private chat. It answers at once, day and night, from a free Cloudflare
  Worker (`bot-worker/`, webhook) that reads the public price list the
  GitHub publisher keeps on the `bot-data` branch; the same answers as
  `worker/prices.py`. Optionally it also posts the running promotions to
  the channel once a day by itself (`DAILY_POST=1`).
- **i18n:** every back-office page, form, message and channel post is in
  Uzbek by default, with Russian as the second language.

## Stack
- Python 3.12, Django 5.2, Pillow
- gunicorn + WhiteNoise (web server and static files, no debug mode needed)
- SQLite (one file on a shared Docker volume)
- python-telegram-bot 21.x
- Chart.js 4 (bundled in `catalog/static`, product page only)
- Docker Compose (web + worker services)

## Setup
Requirements: Docker with Docker Compose. To publish, you also need a
Telegram bot token from [@BotFather](https://t.me/BotFather) and a channel
where the bot is an administrator.

1. Create your local settings file:
   ```bash
   cp .env.example .env
   ```
   Fill in `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHANNEL_ID` (`@channel_name` or
   `-100…`). For per-post comment switching, also fill in
   `TELEGRAM_DISCUSSION_GROUP_ID`; see [Comments](#comments).
2. Build and start both services:
   ```bash
   docker compose up --build
   ```
3. Create an admin user, then load the demo data (5 cities, 14 stores,
   360 products, 60 days of prices with promotions and a weekly basket):
   ```bash
   docker compose exec web python manage.py createsuperuser
   docker compose exec web python manage.py seed_demo
   ```
4. Open http://localhost:8000/ and log in. In Telegram, send `/start`,
   `/ping` or `/status` to the bot.

Without a bot token the worker stops with an error message in its log and is
not restarted; the web app works without it. After a crash, Docker restarts
the worker, and it keeps trying if Telegram cannot be reached at start.

Useful commands:
```bash
docker compose exec web python manage.py test        # web tests
docker compose run --rm worker python -m unittest discover -s tests -t .   # worker tests
docker compose logs -f worker                        # follow the bot logs
docker compose down                                  # stop (add -v to delete the database)
```

### Environment variables
| Variable | Service | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` | web | Django settings |
| `DJANGO_DEBUG` | web | `0` for normal use (default in `.env.example`), `1` for detailed error pages |
| `DATABASE_PATH` | both | SQLite file, `/data/db.sqlite3` in Docker |
| `MEDIA_ROOT` | both | uploaded post photos, `/data/media` in Docker |
| `TELEGRAM_BOT_TOKEN` | worker | bot token from @BotFather |
| `TELEGRAM_CHANNEL_ID` | worker | channel the posts are published to |
| `TELEGRAM_DISCUSSION_GROUP_ID` | worker | optional: linked discussion group |
| `SCHEDULER_INTERVAL_SECONDS` | worker | how often due posts are checked (default 30) |
| `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_HTTPS` | web | only when the site runs behind an HTTPS proxy |
| `DATA_KEY` | worker | laptop + GitHub mode: key that encrypts the data saved to GitHub |
| `PUBLISH_WITH_GITHUB` | worker | `1`: GitHub Actions publishes, the worker does not run here |

## Running without a server (laptop + GitHub)
The back office runs on a laptop only while someone works in it:
double-click `office.cmd`, and it downloads the latest data from GitHub
and opens the site. Pressing Enter saves the data back, encrypted with
`DATA_KEY`, to the `data` branch. A GitHub Actions job
(`.github/workflows/publish.yml`) publishes the due posts every 10 minutes
and records the results on the `publish-log` branch, which the laptop
reads back. The laptop can be off in between. Step-by-step guide:
[LAPTOP_AND_GITHUB.md](LAPTOP_AND_GITHUB.md).

Double publishing is still prevented: before a post is sent, the job
pushes "publishing" for it to the publish log, and a published post stays
published even if the laptop saved an older copy (`worker/ledger.py`).

## Using the platform
1. **Enter prices** (menu → *Narx kiritish*): choose a store and a day,
   type the prices you saw and save. For a promotion, also fill in the
   regular price and the end date.
2. **Compare:** open a product to see its cheapest store and price history,
   or build a basket under *Savatlar* to rank the stores by its total.
3. **Write or generate a post** under *Postlar*. Check the preview, untick
   *comments* if needed, then click **Save and schedule**. If you leave the
   time empty, the post goes out on the worker's next check.
4. **Watch** the dashboard for upcoming posts and failures. A failed post
   shows the reason and can be fixed and scheduled again.

## Architecture

```mermaid
flowchart LR
    editor([Editor's browser]) -- HTTP --> web
    subgraph docker[Docker Compose]
        web["web<br/>Django back office<br/>(admin, pages, generators)"]
        worker["worker<br/>python-telegram-bot<br/>(scheduler + comments)"]
        vol[("data volume<br/>db.sqlite3 + media/")]
        web -- "Django ORM<br/>(owns the schema)" --> vol
        worker -- "sqlite3<br/>(posts_post only)" --> vol
    end
    worker -- "Bot API<br/>sendMessage / sendPhoto" --> channel([Telegram channel])
    channel -- "automatic forward" --> group([Discussion group])
    group -- "updates (long polling)" --> worker
```

- **web** (`web/`) is the Django project. It applies migrations on start
  and serves the back office on port 8000 with gunicorn. WhiteNoise serves
  the static files; uploaded photos are served to logged-in staff only. The apps are:
  - `locations` (cities, districts, stores)
  - `catalog` (categories, products, prices, price entry, product page)
  - `baskets` (baskets and the comparison logic)
  - `posts` (posts, hashtags, the editor, generators and Telegram formatting)
  - `core` (dashboard, login, `seed_demo`, shared helpers)
- **worker** (`worker/`) is the bot, with no Django inside:
  - `bot.py` is the entry point and commands
  - `scheduler.py` is the publishing loop
  - `publisher.py` handles message format, limits and Telegram errors
  - `comments.py` switches comments off per post
  - `db.py` is plain SQL on the shared database
- The two services share **one SQLite file**. Django owns the schema. The
  worker only reads posts and updates their publishing fields
  (`db.POST_COLUMNS`). A web test (`posts/tests_worker_schema.py`) fails if
  a migration removes a column the worker needs.

### Data model

```mermaid
erDiagram
    City ||--o{ District : has
    City ||--o{ Store : has
    District |o--o{ Store : "located in"
    Category ||--o{ Product : groups
    Product ||--o{ Price : "priced"
    Store ||--o{ Price : "sells at"
    Basket ||--o{ BasketItem : contains
    Product ||--o{ BasketItem : "listed in"
    City |o--o{ Post : "about"
    User |o--o{ Price : "entered by"
    User |o--o{ Post : "created by"

    Price {
        int price "so'm, > 0"
        int regular_price "promo only, > price"
        date promo_until
        date observed_on
    }
    BasketItem {
        decimal quantity "> 0"
    }
    Post {
        string rubric "promotion, price, comparison, review, lifehack, store_news"
        string language "uz or ru"
        string status "draft, scheduled, publishing, published, failed"
        datetime scheduled_at
        string hashtags "built on save"
        bool comments_enabled
        bigint telegram_message_id
        text last_error
    }
```

The database enforces these rules (not only the forms):
- a price is positive, and a regular price is above the price;
- a product name, brand and size combination is unique;
- a store name and address are unique within the city;
- a basket lists each product only once;
- a scheduled post has a publication time.

Deleting a city, store or category that still has data is blocked
(`PROTECT`).

**The "current price"** of a product in a store is the newest `Price` row.
Rows are never edited, and a correction is a new row. Once a promotion has
ended, the product counts at its regular price (`Price.effective_price`).

### Post life cycle and the no-double-publish rule

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> scheduled: editor schedules
    scheduled --> draft: editor unschedules
    scheduled --> publishing: worker claims (atomic UPDATE)
    publishing --> published: Telegram accepted
    publishing --> scheduled: flood control (nothing was sent)
    publishing --> failed: error / timeout / worker crash
    failed --> scheduled: editor reschedules
    failed --> draft
    published --> [*]
```

1. Every `SCHEDULER_INTERVAL_SECONDS`, the worker selects the posts with
   `status = 'scheduled' AND scheduled_at <= now`.
2. It claims each post with
   `UPDATE … SET status='publishing' WHERE id=? AND status='scheduled'`.
   SQLite performs one write at a time, so only one worker, or one pass of
   the loop, can claim a given post. The others see `rowcount = 0` and skip
   it.
3. The result is written only if the post is still `publishing`.
4. A post is never retried after an unknown outcome. Telegram may have
   posted a message even when the request timed out. So timeouts, network
   errors and posts stuck in `publishing` after a crash (10 minutes) become
   `failed`, with a note to check the channel. Only flood control
   (`RetryAfter`), where Telegram says nothing was sent, puts the post back
   in the queue.

### Message format and limits
The editor's text is plain text. It is HTML-escaped and sent with
`parse_mode=HTML` as `<b>title</b>`, then the body, then the hashtags.

Lengths are counted the way Telegram counts them: UTF-16 code units, after
the HTML is parsed. The limits are 4096 for a text message and 1024 for a
photo caption. The editor rejects longer posts, and the worker checks the
limits again before sending.

Hashtags are built from:
1. the rubric, in the post's language;
2. the city;
3. the editor's extra tags.

Uzbek apostrophes are removed, so `Qo'qon` becomes `#Qoqon`. Without this,
Telegram would end the tag at the apostrophe.

### Comments
When a channel has a linked discussion group, Telegram copies each new
channel post into that group, and the comments are replies to that copy.
If the editor unticks **comments** on a post, the worker deletes that copy
in the group, which removes the comment thread for that post only.

To set this up:
1. Link a discussion group to the channel.
2. Make the bot an administrator of the group with *Delete messages*.
3. Set `TELEGRAM_DISCUSSION_GROUP_ID`.

### Languages
- `LANGUAGE_CODE = "uz"`, `LANGUAGES = uz, ru`. The language switcher is in
  the top bar.
- All pages, form labels, errors and messages are translated. A test
  (`core/tests_i18n.py`) opens every page in both languages and fails if
  English text is left.
- Generators run entirely in the post's language, so product units are
  translated too (`1 litr` / `1 литр`).
- Translations live in `web/locale/{uz,ru}/LC_MESSAGES/`. The compiled
  `.mo` files are committed, so the image does not need gettext.
- The generator templates (`web/posts/templates/posts/generators/*.txt`)
  are rendered in the post's language, not the editor's.

To update the translations (needs GNU gettext):
```bash
cd web && python manage.py makemessages -l uz -l ru && python manage.py compilemessages
```

## Project structure
```
docker-compose.yml   web + worker services and the shared "data" volume
office.cmd, office.ps1  laptop + GitHub mode: open the back office, save to GitHub
.github/workflows/   tests.yml: tests on every push; publish.yml: publishes every 10 min
.env.example         template for the local .env file
web/
  config/            settings, URLs
  core/              dashboard, login, permissions, seed_demo, base templates and CSS
  locations/         City, District, Store + store pages
  catalog/           Category, Product, Price + product pages, price entry, chart data
  baskets/           Basket, BasketItem + comparison logic and pages
  posts/             Post, hashtags, editor and preview, generators, Telegram formatting
  locale/            uz and ru translations
worker/
  bot.py             entry point: commands, scheduler start, comments handler
  scheduler.py       due-post loop and status changes
  publisher.py       message building, limits, Telegram error handling
  comments.py        comments on/off through the discussion group
  db.py              SQL on the shared database
  datasync.py        laptop + GitHub mode: encrypted data file, GitHub publish run
  ledger.py          the publish log that keeps laptop and GitHub in step
  prices.py          the bot's own price answers and daily promotions post
  tests/             worker unit tests (unittest)
```

## Tests
- **web:** 123 Django tests (98% line coverage). They cover models and
  constraints, permissions, every page and form, price history, basket
  ranking, hashtags, length limits, i18n (every page in both languages),
  staff-only photos, generators, admin, and the worker-schema check.
- **worker:** 71 unittest tests. They cover due-post selection, the
  atomic claim with two connections, stale recovery, publishing (photo or
  text, limits, escaping, every Telegram error), comments, the bot
  commands, and the laptop + GitHub mode: encryption, the publish log
  (no double publish from a stale laptop copy, interrupted runs, failed
  and rescheduled posts) and pushing the log with git.

The final check was a fresh clone run with `cp .env.example .env` and
`docker compose up --build`. In that run:
- the web service became healthy and served the pages and static files;
- the migrations, `seed_demo` and all tests passed inside the containers;
- a post scheduled in Django was claimed and marked published by the
  worker loop on the shared volume.

The production-mode and translation changes were checked again in Docker:
the images built, the web service became healthy, `seed_demo` ran and all
tests passed inside the containers.

The laptop + GitHub mode was tried end to end against a local copy of the
repository: `office.cmd start` and `save` in Docker, the workflow's steps
decrypting the data, a publishing run with a stand-in for Telegram pushing
the publish log, the laptop reading the result back, a fresh download, and
the refusal to overwrite a newer save from another laptop.

## Limitations
- **SQLite** suits one small team. Many editors writing at the same time
  would need PostgreSQL. The worker's claim would then also need
  `SELECT … FOR UPDATE SKIP LOCKED` or the same conditional `UPDATE`.
- **Laptop + GitHub mode:** posts go out at the next 10-minute check,
  which GitHub can delay when it is busy; the bot answers commands at that
  check too. One laptop at a time can edit. The back office is only
  reachable while a laptop runs it.
- **Backups:** the `data` branch holds the last two saves. Losing
  `DATA_KEY` makes them unreadable, so keep the key safe.
- **Django admin:** the admin pages use Django's own translations; model and
  field names there are still in English.
- **Editing published posts:** a published post is not edited or deleted in
  Telegram when it changes in the back office. The worker only sends new
  messages.
- **Message format:** one photo per post, no albums, buttons or polls.
  Formatting is limited to the bold title, because the editor's text is
  escaped.
- **Charts:** the chart shows prices as they were recorded. When a
  promotion ends, its line returns to the regular price only once a new
  price is entered.
- **Comments:** comments can only be switched off at publication time, and
  only if the bot is an administrator of the linked group. Switching them
  on or off later is not supported.

## License
Educational project — TTPU CS 2026-27.
