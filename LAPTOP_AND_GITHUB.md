# Running without a server: laptop + GitHub

No server and no subscription. Your laptop runs the back office only while
you work in it. GitHub keeps the data and publishes the scheduled posts to
Telegram, even while the laptop is off.

```
laptop (office.cmd)                      GitHub
 back office at localhost:8000  ──save──> "data" branch (encrypted database + photos)
        ^                                      │ every 10 minutes
        └──── results ── "publish-log" <── GitHub Actions: publish due posts
                         branch                │
                                               v
                                    @narxlarimbot ──> @RegionalPrice
```

**Good to know:**
- **Posts go out on time.** Saving in `office.cmd` starts the publisher on
  GitHub; it waits for each scheduled post and sends it at its minute (for
  far-away posts it starts a fresh run by itself).
- **The bot answers at once, day and night**, through a free Cloudflare
  Worker (`bot-worker/`): `/narx sut` (where a product is cheapest),
  `/narx kartoshka Andijon` (in one city), `/aksiya` (running promotions),
  or just a product name in a private chat. It uses the prices from your
  last save (the publisher puts a public price list on the `bot-data`
  branch), so it works while the laptop is off.
- **Daily promotions post (optional):** the bot can post the running
  promotions to the channel by itself, once a day after 09:00. Switch it on
  under Settings → Secrets and variables → Actions → **Variables** → New
  repository variable: name `DAILY_POST`, value `1`. Do this once your
  prices are real, not demo data. It skips days when nothing changed.
- Work on one laptop at a time. If another laptop saved in between,
  `office.cmd` refuses to overwrite it instead of losing data.
- The data on GitHub is encrypted with your `DATA_KEY`, so it stays private
  even though the repository is public. **Keep the key safe:** without it the
  saved data cannot be opened.
- A post is never published twice. Before sending, GitHub writes the post
  into the publish log. If a run stops half-way, the post is marked
  *failed* with a note to check the channel; it is not retried by itself.

## Setup (once)

### 1. Telegram
1. Channel **@RegionalPrice** → Administrators → Add admin → `@narxlarimbot`
   → turn on **Post messages**.
2. Optional, to switch comments off for single posts: link the group
   **@narlarimiz** under Channel → Edit → Discussion. Then add `@narxlarimbot`
   to the group as an admin with **Delete messages**. To get the group's
   number, open this link in your browser, with your token in place of
   `<TOKEN>`, and copy the `-100…` number after `"id":`:
   `https://api.telegram.org/bot<TOKEN>/getChat?chat_id=@narlarimiz`

### 2. First start on the laptop
Start Docker Desktop, then double-click **`office.cmd`** in the project
folder. The first time it:
- creates the `.env` file with a new **`DATA_KEY`**;
- builds the containers (a few minutes);
- opens the back office at <http://localhost:8000>.

If you have no login yet, create one in a terminal in the project folder:
```powershell
docker compose exec web python manage.py createsuperuser
```

### 3. GitHub secrets
On GitHub open **asico14/CS-project-regional-price → Settings → Secrets and
variables → Actions → New repository secret** and add:

| Name | Value |
|---|---|
| `DATA_KEY` | the `DATA_KEY=` value from the `.env` file in the project folder (everything after `=`) |
| `TELEGRAM_BOT_TOKEN` | the bot token from @BotFather |
| `TELEGRAM_CHANNEL_ID` | `@RegionalPrice` |
| `TELEGRAM_DISCUSSION_GROUP_ID` | optional: the group's `-100…` number from step 1 |

Also write the `DATA_KEY` down somewhere safe, such as a password manager.

### 4. Save once and test
1. In the `office.cmd` window press **Enter**. It uploads the data to GitHub
   and closes the back office.
2. On GitHub open **Actions → Publish scheduled posts → Run workflow**. It
   should finish green.
3. Send `/ping` to @narxlarimbot. It answers `pong` at the next check.

## Everyday use
1. Double-click **`office.cmd`**. It downloads the latest data, including
   which posts were published, and opens the back office.
2. Enter prices, write and schedule posts.
3. Press **Enter** in the `office.cmd` window. It saves to GitHub, and you can
   turn the laptop off. Scheduled posts go out from GitHub.

From a terminal you can also run `.\office.cmd start`, `.\office.cmd save`
(uploads but keeps the back office open) and `.\office.cmd stop`.

**Another laptop:** clone the repository, install Docker Desktop, run
`office.cmd` once, then put the same `DATA_KEY=` line into its `.env` and
run `office.cmd` again.

## If something goes wrong
- **"Newer data was saved to GitHub…":** someone saved from another laptop
  after you opened the back office. Nothing was overwritten. Ask for help
  before going on: the two sets of changes have to be combined by hand.
- **"DATA_KEY does not match":** the `.env` file has a different key from
  the one the data was saved with. Put the right key into `.env`.
- **A post is marked failed:** open it in the back office to see why, fix it
  and schedule it again. Then save.
- **The publish job stopped running:** GitHub pauses scheduled jobs in
  public repositories after 60 days without activity. Open **Actions →
  Publish scheduled posts** and click **Enable workflow**.
- **Undo the last save:** the `data` branch also keeps the save before it
  (`bundle.previous.enc`).
- The laptop's copy of the data before each download is kept in the
  container, in `/data/previous`.

## The website and the bot's buttons
- **Website for shoppers:** <https://narxlarim-bot.narxlarim-bot.workers.dev/>
  — search (Uzbek, Russian or English), categories, promotions, city,
  sorting, and each product's price in every store. Inside Telegram the
  bot's **🛒 Narxlar** button opens the same site as a mini app. Every
  channel post has a **🛒 Narxlarni ko'rish** button that opens it, and
  the back office links to it (🌐 tab).
- **The bot works with buttons:** a menu under the message box
  (🔎 Mahsulot qidirish, 🔥 Aksiyalar, 📂 Toifalar, 📍 Shahar, 🛒 Saytni
  ochish); results, categories and promotions are tap-buttons with ◀️ ▶️
  pages; each person's city is remembered. Typing a product name still
  works, in any language.

## The always-on bot (Cloudflare)
Already set up: the Worker `narxlarim-bot` runs on the free Cloudflare plan
at `https://narxlarim-bot.narxlarim-bot.workers.dev` and Telegram sends the
bot's messages there. Its settings are in `bot-worker/wrangler.toml`; the bot
token and the webhook secret are stored as Cloudflare secrets.

- **Change the Worker:** edit `bot-worker/src/`, run `npm test` and
  `npx wrangler deploy` in `bot-worker/` (after `npx wrangler login`).
- **New bot token:** `npx wrangler secret put TELEGRAM_BOT_TOKEN`, and
  update the GitHub secret too.
- **Settings sent to Telegram again** (webhook, menu, mini-app button):
  open `https://narxlarim-bot.narxlarim-bot.workers.dev/setup?key=<WEBHOOK_SECRET>`
  with the secret from `bot-worker/.dev.vars` (kept on this laptop only).
- **Back to the old way** (GitHub answering the bot every few minutes):
  delete the webhook with
  `https://api.telegram.org/bot<TOKEN>/deleteWebhook` in your browser.

