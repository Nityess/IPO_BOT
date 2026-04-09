# 🤖 MeroShare IPO Bot

An automated Playwright bot that monitors and applies for **Ordinary Share IPOs** on [MeroShare](https://meroshare.cdsc.com.np/), deployed as a scheduled GitHub Actions workflow.

---

## 📁 Project Structure

```
meroshare_bot/
├── .github/
│   └── workflows/
│       └── meroshare_bot.yml   # GitHub Actions cron workflow
├── state/
│   └── applied_ipos.json       # Persisted state (committed back to repo)
├── config.py                   # Loads all credentials from env vars
├── main.py                     # Async entry point & orchestrator
├── scraper.py                  # Playwright navigation & form logic
├── state.py                    # JSON state read/write helpers
├── notify.py                   # Telegram Bot API notifications
├── requirements.txt
├── .env.example                # Template — copy to .env for local use
├── .gitignore
└── README.md
```

---

## ⚙️ Local Setup

### 1. Clone & install dependencies

```bash
git clone https://github.com/YOUR_USERNAME/meroshare-ipo-bot.git
cd meroshare-ipo-bot

python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate

pip install -r requirements.txt
playwright install chromium --with-deps
```

### 2. Configure credentials

```bash
cp .env.example .env
# Edit .env and fill in all required values
```

### 3. Run locally

```bash
python main.py
```

Set `HEADLESS=false` in your `.env` to watch the browser window while debugging.

---

## 🔐 GitHub Actions Setup

### Step 1: Push to GitHub

```bash
git add .
git commit -m "Initial commit"
git push origin main
```

### Step 2: Add Secrets

Go to your repository → **Settings → Secrets and variables → Actions → New repository secret**.

Add each of these secrets:

| Secret Name          | Description                                      |
|----------------------|--------------------------------------------------|
| `DP_ID`              | Your DP ID label (e.g. `13200`)                  |
| `USERNAME`           | MeroShare username                               |
| `PASSWORD`           | MeroShare password                               |
| `CRN_NUMBER`         | Bank CRN number for ASBA                         |
| `TRANSACTION_PIN`    | 4-digit MeroShare transaction PIN                |
| `APPLIED_KITTA`      | Number of shares to apply (e.g. `10`)            |
| `TELEGRAM_BOT_TOKEN` | From [@BotFather](https://t.me/BotFather)        |
| `TELEGRAM_CHAT_ID`   | Your Telegram user/group chat ID                 |

### Step 3: Enable workflow permissions

Go to **Settings → Actions → General → Workflow permissions** and select **"Read and write permissions"** so the bot can commit the updated state file.

### Step 4: (Optional) Trigger manually

Go to **Actions → MeroShare IPO Bot → Run workflow** to test without waiting for the cron schedule.

---

## 📅 Schedule

The bot runs **every 5 days at 06:00 UTC** (11:45 AM Nepal time).

To change the frequency, edit the `cron` expression in `.github/workflows/meroshare_bot.yml`:

```yaml
- cron: "0 6 */5 * *"   # every 5 days at 06:00 UTC
```

---

## 📢 Telegram Notifications

Example messages you'll receive:

```
🤖 MeroShare IPO Bot Report
🕐 Run time: 2025-06-15 06:12 UTC

✅ Applied: XYZ Hydropower Ltd
⏭️ Already Applied: ABC Finance Ltd
🔁 Skipped (prev run): DEF Insurance Ltd
```

Or if nothing was open:

```
ℹ️ No new Ordinary Share IPOs found. Nothing to apply for.
```

---

## 🛡️ Resilience Features

| Feature                  | Implementation                                          |
|--------------------------|---------------------------------------------------------|
| WAF bypass               | Playwright Chromium + realistic User-Agent & viewport   |
| Timeout handling         | `wait_for_selector` / `wait_for_load_state` everywhere  |
| Retry on failure         | Up to 3 retries with exponential backoff (5s → 10s → 20s)|
| Duplicate prevention     | `state/applied_ipos.json` checked before every apply    |
| Error isolation          | One failed IPO cannot crash the rest of the run         |
| Debug screenshots        | Saved on failure; uploaded as GitHub Actions artifacts  |
| Last-resort alert        | Critical errors trigger a Telegram alert before exit    |

---

## ⚠️ Disclaimer

This bot is provided for educational purposes. Use it responsibly and in accordance with CDSC/MeroShare's terms of service. The authors are not responsible for any financial losses or account actions resulting from its use.
