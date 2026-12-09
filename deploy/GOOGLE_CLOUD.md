# Running the platform on Google Cloud for free

After this setup the site and the Telegram bot run on a free Google Cloud
server, around the clock. Your laptop can stay off. Every time you push to
`main` on GitHub, GitHub Actions runs all tests and, if they pass, updates
the server by itself.

```
you push to GitHub ──> GitHub Actions: tests ──> SSH ──> Google Cloud VM
                                                         ├─ Caddy  (HTTPS, free certificate)
                                                         ├─ web    (Django back office)
                                                         └─ worker (Telegram bot)
```

The site address is `https://<your-ip-with-dashes>.sslip.io`, for example
`https://34-56-78-90.sslip.io`. [sslip.io](https://sslip.io) is a free name
for any IP address, so you get HTTPS without buying a domain.

**Cost:** Google's *Always Free* tier includes one `e2-micro` VM with a 30 GB
standard disk in `us-central1`, `us-west1` or `us-east1`. This guide stays
inside those limits. Google asks for a card to confirm you are a person, and
does not charge it within the free limits.

---

## 1. Create the Google Cloud account (once)

1. Open <https://console.cloud.google.com> and sign in with your Google account.
2. Click **Start free** / **Activate**, choose your country and add the card.
   You get the 90-day trial ($300 credit) plus the Always Free tier.
3. **Important, before the 90 days end:** go to **Billing → Overview** and
   click **Upgrade** (to a paid account). If you do not, Google stops the
   server when the trial ends. After the upgrade the e2-micro server stays
   free; you only pay for things outside the free limits.
4. Recommended: **Billing → Budgets & alerts → Create budget** of `1 USD`
   with email alerts, so you hear about it at once if anything starts to cost money.

## 2. Create the server (once, about 3 minutes)

**Compute Engine → VM instances → Create instance** (enable the Compute
Engine API if asked). Set exactly these, and leave everything else as it is:

| Setting | Value |
|---|---|
| Name | `regional-price` |
| Region | `us-central1 (Iowa)` (any zone) |
| Machine type | **E2** → `e2-micro` |
| Boot disk → Change | **Debian GNU/Linux 12 (bookworm)**, disk type **Standard persistent disk**, size **30 GB** |
| Firewall | tick **Allow HTTP traffic** and **Allow HTTPS traffic** |

Click **Create**. The price estimate on that page does not subtract the free
tier, so it shows a few dollars a month; that is normal.

## 3. Install the platform on the server (once, about 10 minutes)

1. In the VM list, click **SSH** next to `regional-price`. A terminal opens
   in the browser.
2. Paste this line and press Enter:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/asico14/CS-project-regional-price/main/deploy/setup-server.sh | sudo bash
   ```

   It adds swap memory, installs Docker, downloads the code from GitHub,
   builds and starts everything, and gets the HTTPS certificate. At the end
   it prints the **site address** and three values for GitHub.
3. Create your login for the site (choose your own username and password):

   ```bash
   sudo bash /opt/regional-price/deploy/manage.sh createsuperuser
   ```

4. Optional, demo data (cities, stores, products, prices, a basket):

   ```bash
   sudo bash /opt/regional-price/deploy/manage.sh seed_demo
   ```

Open the site address and log in.

## 4. Connect GitHub to the server (once)

On GitHub: **asico14/CS-project-regional-price → Settings → Secrets and
variables → Actions → New repository secret**. Add the three values the
setup script printed:

| Name | Value |
|---|---|
| `SERVER_HOST` | the server's IP, e.g. `34.56.78.90` |
| `SERVER_USER` | `deploy` |
| `SERVER_SSH_KEY` | the whole key, from `-----BEGIN OPENSSH PRIVATE KEY-----` to `-----END OPENSSH PRIVATE KEY-----` |

Then **Actions → Test and deploy → Run workflow** to check it: both jobs
should turn green. From now on every push to `main` deploys by itself.

If you lose the key, show it again in the server's SSH window:
`sudo cat /home/deploy/.ssh/github_actions`

## 5. Connect the Telegram bot (when you are ready)

1. In Telegram, create a bot with [@BotFather](https://t.me/BotFather) and
   copy its token. Add the bot to your channel as an administrator.
2. Add these repository secrets on GitHub (same place as step 4):

   | Name | Value |
   |---|---|
   | `TELEGRAM_BOT_TOKEN` | the token from BotFather |
   | `TELEGRAM_CHANNEL_ID` | `@your_channel` or the `-100…` number |
   | `TELEGRAM_DISCUSSION_GROUP_ID` | optional, see *Comments* in the README |

3. **Actions → Test and deploy → Run workflow.** The deploy writes them into
   the server's `.env` and starts the bot. Send `/status` to the bot to check.

The secrets are passed to the server over SSH and never appear in the logs.

---

## Everyday use

- **Change the code:** push to `main`. Watch it in the **Actions** tab;
  the deploy takes 1–4 minutes. If a test fails, nothing is deployed.
- **See the logs** (server SSH window):
  `cd /opt/regional-price && sudo docker compose -f docker-compose.yml -f docker-compose.prod.yml logs -f --tail 50`
- **Back up the database** (server SSH window):
  `cd /opt/regional-price && sudo docker compose cp web:/data/db.sqlite3 ~/backup-$(date +%F).sqlite3`
  Then use the SSH window's **Download file** button to save it.

## If something goes wrong

- **The site does not open:** check that the VM has **Allow HTTP/HTTPS
  traffic** ticked (VM → Edit → Firewall). The first HTTPS certificate can
  take a minute after setup.
- **The deploy job fails with "Connection timed out" or "Permission denied":**
  check the three `SERVER_…` secrets. `SERVER_SSH_KEY` must include the
  BEGIN and END lines.
- **The server's IP changed** (only happens if the VM is stopped and
  started): update the `SERVER_HOST` secret and run the workflow again. The
  site moves to the new `…sslip.io` address by itself.
- **Run the setup again:** the setup command in step 3 is safe to repeat;
  it keeps the database and the settings.
