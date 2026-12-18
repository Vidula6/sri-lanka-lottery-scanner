# Sri Lanka Lottery QR Scanner — Auto-Updated GitHub Database

This project hosts your **Sinhala NLB & DLB Lottery QR Scanner** on **GitHub Pages** and automatically updates `results.json` every night using **GitHub Actions** — completely free with no database server needed.

## Files Included
- `index.html` — The Sinhala QR Scanner web app (automatically loads `./results.json` when hosted on GitHub Pages)
- `results.json` — Your central JSON results database (starts with 50 verified December 2026 NLB & DLB draws)
- `scripts/update_results.py` — Daily Python script that fetches and validates latest results from `nlb.lk` and `dlb.lk`
- `.github/workflows/update-lottery-results.yml` — Runs the update script daily at **9:30 PM** and **11:00 PM Sri Lanka time**
- `requirements.txt` — Python libraries (`requests`, `beautifulsoup4`)

## Quick Setup (5 Minutes)
1. **Create a new public GitHub repository** (for example: `sri-lanka-lottery-scanner`).
2. **Upload all files from this folder** (keep the folder structure, including `.github/workflows/update-lottery-results.yml`).
3. **Turn on GitHub Pages:**
   - Go to **Settings → Pages**
   - Under **Source**, choose **Deploy from a branch** → select `main` and `/ (root)` → click **Save**.
   - In 1–2 minutes your live site will be ready at `https://<your-username>.github.io/<repo-name>/`.
4. **Allow GitHub Actions to save updates:**
   - Go to **Settings → Actions → General → Workflow permissions**
   - Select **Read and write permissions** → click **Save**.
5. **Test it manually once:**
   - Go to the **Actions** tab → click **Update Sri Lanka Lottery Results** → **Run workflow**.

## Good to Know
- If `nlb.lk` or `dlb.lk` changes its HTML layout in the future, `update_results.py` skips invalid records and keeps your existing `results.json` safe.
- You can also always add or import extra draws directly inside the **දත්ත ගබඩාව** tab of the web app.
- Always verify winning prize claims officially on `nlb.lk` or `dlb.lk`.
