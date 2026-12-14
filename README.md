# iWave Global – YouTube Channel Performance Report (auto-updating)

This repository publishes the report as a free web page with **GitHub Pages**, and a
**GitHub Action** refreshes the numbers every morning straight from YouTube.
Once set up, nothing has to be exported or uploaded by hand.

| File | What it is |
|---|---|
| `index.html` | The report page people open (rebuilt automatically) |
| `template.html` | The page design: charts, filters, layout |
| `logo.png` | iWave Global logo |
| `data.json` | The numbers behind the page (rebuilt automatically) |
| `scripts/update.py` | Pulls the data from YouTube and rebuilds `index.html` |
| `.github/workflows/update-report.yml` | Runs the script every day at 07:00 India time |

Everything here is free: GitHub (public repository), GitHub Pages, GitHub Actions and the YouTube APIs.

---

## One-time setup (about 30 minutes)

### 1. Put the files on GitHub
1. Sign in at github.com → **New repository** → name it e.g. `iwave-youtube-report` → **Public** → Create.
2. Click **uploading an existing file** and drag in everything from this folder
   (including the `.github` and `scripts` folders). Commit.
   *Tip: hidden folders like `.github` may not show in Windows Explorer drag-and-drop. If the
   workflow is missing after upload, use **Add file → Create new file**, type
   `.github/workflows/update-report.yml` as the name, and paste the file's contents.*

### 2. Turn on GitHub Pages
**Settings → Pages → Build and deployment → Deploy from a branch → `main` / `(root)` → Save.**
After a minute the report is live at `https://<your-username>.github.io/iwave-youtube-report/`.

### 3. Create Google API credentials (free)
1. Go to https://console.cloud.google.com/ and sign in with the Google account that manages the
   iWave Global channel. Create a project (e.g. "iWave YouTube report").
2. **APIs & Services → Library**: enable **YouTube Analytics API** and **YouTube Data API v3**.
3. **APIs & Services → OAuth consent screen** (Google Auth Platform):
   - User type **External**, app name "iWave YouTube report", your email as support and developer contact.
   - Add yourself under **Test users** while setting up.
   - Then press **Publish app** (status *In production*). This matters: in *Testing* status Google
     expires the refresh token after 7 days and the daily update would stop. The app stays
     "unverified", which is fine for your own use — you'll just see a warning screen once in step 4.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**
   - Application type: **Web application**
   - Authorised redirect URI: `https://developers.google.com/oauthplayground`
   - Copy the **Client ID** and **Client secret**.

### 4. Get the refresh token (no software to install)
1. Open https://developers.google.com/oauthplayground
2. Click the ⚙️ gear (top right) → tick **Use your own OAuth credentials** → paste the Client ID and secret.
3. In the box "Input your own scopes" paste:
   `https://www.googleapis.com/auth/yt-analytics.readonly https://www.googleapis.com/auth/youtube.readonly`
   → **Authorize APIs**.
4. Choose your Google account and then the **iWave Global** channel (if asked to pick a channel or
   brand account, pick iWave Global). Click through the "unverified app" warning → Continue → Allow.
5. Click **Exchange authorization code for tokens** and copy the **Refresh token**.

### 5. Add the three secrets to GitHub
Repository → **Settings → Secrets and variables → Actions → New repository secret**:

| Name | Value |
|---|---|
| `YT_CLIENT_ID` | Client ID from step 3 |
| `YT_CLIENT_SECRET` | Client secret from step 3 |
| `YT_REFRESH_TOKEN` | Refresh token from step 4 |

### 6. Run it once to test
**Actions → Update YouTube report → Run workflow.** After ~1 minute it should finish with a green tick
and a new commit "Update YouTube report data". Reload your GitHub Pages link to see fresh numbers.
From now on it runs by itself every morning.

---

## What updates automatically

- Reporting period: the last 90 days, ending 2 days ago (YouTube's data arrives 1–2 days late).
- Engaged views, views, watch time, subscribers, average view duration, average % viewed.
- Daily trend, month-by-month, weekday chart, top videos, short vs longer videos, all tables and filters.

**Not available from YouTube's free API:** thumbnail impressions, thumbnail CTR and unique /
new / returning viewers. In the automatic version those cards and columns are hidden. To show them
for a particular report, rebuild from a Studio export instead (below).

## Changing things

- **Different period:** edit `REPORT_DAYS: "90"` in `.github/workflows/update-report.yml` (e.g. `"28"` or `"365"`).
- **Different time of day:** edit the `cron` line (it is in UTC; India is UTC+5:30).
- **Rebuild from a YouTube Studio export** (includes impressions and CTR), on a computer with Python:
  `pip install pandas openpyxl` then
  `python scripts/update.py --from-export "Untitled spreadsheet.xlsx"` and upload the new `index.html`.

## If the daily run fails

Open **Actions**, click the failed run and read the last red step:
- *Could not get an access token* → the refresh token expired or was revoked. Repeat step 4 and
  update `YT_REFRESH_TOKEN`. (Check the consent screen is **In production**, not Testing.)
- *YouTube Analytics API error 403* → the Google account you authorised doesn't manage the channel,
  or the APIs in step 3.2 aren't enabled.
- GitHub pauses scheduled runs in repositories with no activity for 60 days; the daily commits
  normally prevent that. If it happens, press **Enable workflow** in the Actions tab.
