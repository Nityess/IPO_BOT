# 🤖 MeroShare IPO Bot

An automated Playwright bot that monitors and applies for **Ordinary Share IPOs** on [MeroShare](https://meroshare.cdsc.com.np/).
The bot is designed to run locally or as a scheduled GitHub Actions workflow.

---

## 📁 Project Structure

```
.github/
  └── workflows/
      └── meroshare_bot.yml    # GitHub Actions cron workflow
state/
  └── applied_ipos.json       # Persisted state for already-applied IPOs
config.py                     # Loads env vars for login, ASBA, email, and browser settings
main.py                       # Async orchestration and retry logic
scraper.py                    # Playwright navigation, login, issue parsing, and application steps
state.py                      # JSON state read/write helpers
notify.py                     # Gmail email notification logic
requirements.txt
.env.example                  # Local environment template
README.md
```

---

## ⚙️ Local Setup

### 1. Clone & install dependencies

```bash
git clone https://github.com/YOUR_USERNAME/meroshareBOT-main.git
cd meroshareBOT-main

python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate

pip install -r requirements.txt
playwright install chromium --with-deps
```

### 2. Configure credentials

```bash
copy .env.example .env
```

Open `.env` and fill in the required values.

> On Windows, `USERNAME` is a reserved system env var, so you can set `MEROSHARE_USERNAME` instead.

### 3. Run locally

```bash
python main.py
```

Set `HEADLESS=false` in `.env` to watch the browser while debugging.

---

## 🔐 GitHub Actions Setup

### Step 1: Push the repo to GitHub

```bash
git add .
git commit -m "Initial commit"
git push origin main
```

### Step 2: Add repository secrets

Go to your repository → **Settings → Secrets and variables → Actions → New repository secret**.

Add these secrets:

| Secret Name         | Description                                      |
|---------------------|--------------------------------------------------|
| `DP_ID`             | Your DP ID label (e.g. `15200`)                  |
| `MEROSHARE_USERNAME`| Preferred MeroShare username env var             |
| `USERNAME`          | Alternative MeroShare username env var           |
| `PASSWORD`          | MeroShare password                               |
| `CRN_NUMBER`        | Bank CRN number for ASBA                         |
| `TRANSACTION_PIN`   | 4-digit MeroShare transaction PIN                |
| `APPLIED_KITTA`     | Number of shares to apply (e.g. `10`)            |
| `SENDER_EMAIL`      | Gmail address to send FROM                       |
| `SENDER_APP_PASS`   | Gmail App Password (16 chars)                    |
| `RECEIVER_EMAIL`    | Email address to receive notifications           |

### Step 3: Enable workflow permissions

Go to **Settings → Actions → General → Workflow permissions** and select **"Read and write permissions"**. This allows the workflow to commit updates to `state/applied_ipos.json`.

### Step 4: Trigger manually (optional)

In GitHub, go to **Actions → MeroShare IPO Bot → Run workflow**.

---

## 📅 Schedule

The workflow is configured to run automatically every 5 days at 06:00 UTC.

To change the schedule, edit `.github/workflows/meroshare_bot.yml`:

```yaml
- cron: "0 6 */5 * *"   # every 5 days at 06:00 UTC
```

---

## ✉️ Email Notifications

The bot sends a summary email via Gmail after each run.

Example report lines:

```text
[MeroShare Bot] Applied for XYZ Hydropower Ltd
[MeroShare Bot] Already applied - ABC Finance Ltd
[MeroShare Bot] No new IPOs found
```

---

## 🛡️ Features

| Feature                  | Implementation                                         |
|--------------------------|--------------------------------------------------------|
| Ordinary Share filter    | Only applies when `share_type == IPO` and `share_group` contains `ordinary` |
| Retry logic             | Up to 3 attempts with exponential backoff (5s → 10s → 20s) |
| Duplicate prevention     | `state/applied_ipos.json` tracks previous applications |
| Error isolation          | One failed IPO does not stop the entire run            |
| Debug artifacts          | Failure screenshots saved locally and uploaded in CI   |
| Email alerts             | Summary + critical failure alerts via Gmail SMTP       |

---

## ⚠️ Notes

- This bot is intended for educational use only.
- Use it responsibly and in accordance with CDSC/MeroShare's terms of service.
- The authors are not responsible for any financial losses or account actions.
