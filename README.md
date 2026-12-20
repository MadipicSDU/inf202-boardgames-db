# INF 202 — BoardGames DB (Full-Stack SQLite Web App)

Clean, visualization-first 4-tab web application showcasing the **Board Games Relational Database** final group project (**Participants 1, 2, and 3**), connected live to `data/BoardGames_Final.db` (the team's unified standard) with zero external dependencies.

## Quick Start

1. Double-click **`start_app.bat`** (Windows), or run:
   ```powershell
   cd "C:\Users\Asus F15\.gemini\antigravity\scratch\inf202-board-games\webapp"
   python server.py --port 8000
   ```
2. Open **http://127.0.0.1:8000**.

## 4-Tab Tour (10-Minute Defense Flow)

1. **Explore** — 4 KPI cards, **interactive Domain Donut chart** (click slices to filter), compact search/filter bar, inline Rating/Weight meters, and live **Create / View / Edit / Delete** persisted across all 4 tables (`games`, `game_metrics`, `game_domains`, `game_mechanics`).
2. **Insights** — 2×2 visual research dashboard (live SQL):
   - **RQ1:** Bubble chart (Votes vs Rating) with `Domains | Mechanics` toggle
   - **RQ2:** Dual-axis chart (Rating bars + Avg Ownership line)
   - **RQ3:** Combo chart (Decade volume + Play-time line) with `All | ≤ 600m` toggle
   - **RQ4:** Top-10 player/age format lollipop chart
3. **SQL & ACID** — 3 segmented modes:
   - **SQL & RA Lab:** All 30 queries (`Q1–Q11`, `RA1–RA8`, Joins & Views) — click any query to auto-run live
   - **ACID Live Demos:** Visual horizontal transaction flow pipelines (`Atomicity`, `Durability`, `Savepoint`, `Consistency`)
   - **SQL Sandbox:** Read-only `?mode=ro` query runner for Q&A
4. **Database** — 3 segmented modes:
   - **ER Diagram & Keys:** Interactive 6-table ER SVG (`+ raw_data`) with `8 Keys`, `Closures X⁺`, and `DDL & Sample` tabs + live `Integrity` pill
   - **Normalization:** **`−68.1%` Redundancy Ring**, Row Count Bars, 5-step `UNF → BCNF/4NF` pipeline, and visual `✕ vs ✓` anomaly cards
   - **Views & Indexes:** 3 official views (`v_game_profile`, `v_label_stats`, `v_complexity_band`) & 4 secondary indexes + `ANALYZE`

## Deploy on Render (Free)

This folder is already a Git repo with `render.yaml`, `requirements.txt`, `Procfile`, and `data/BoardGames_Final.db` (~7.4 MB).

1. **Create an empty GitHub repository** (e.g., `inf202-boardgames-db`) — do **not** initialize with README/.gitignore.
2. **Push this folder:**
   ```powershell
   cd "C:\Users\Asus F15\.gemini\antigravity\scratch\inf202-board-games\webapp"
   git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
   git push -u origin main
   ```
3. **Deploy on Render:** Go to https://dashboard.render.com → **New +** → **Blueprint** → select your repo → **Apply**.
   Render automatically reads `render.yaml`, boots `server.py` on `0.0.0.0:$PORT`, and checks `/api/health`.

> **Note on Render Free tier:** The filesystem is ephemeral — games you add/edit/delete stay saved while the service is running, and reset back to the clean 20,327-game `BoardGames_Final.db` whenever the service sleeps or redeploys (ideal for live demos).
