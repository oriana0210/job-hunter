# Job Hunter — A Configurable Job-Screening Assistant

**Version 3.0.1** — see `VERSION` and the Changelog below. Lineage: V2.0 "Command Center" (single-user local MVP) → V2.1 (hard-gate screening, fuzzy matching, CLI) → V3.0 (productisation: per-user configuration, no personal data in the base layer).

Job Hunter helps **any job seeker** collect postings and screen them against
**their own** hard rules and skills, instead of scrolling hundreds of
irrelevant listings. The screening engine is the core; every threshold is
configuration, and every user's data stays in their own local database —
**nothing personal ships in this repository.**

## Features

- **Connectors (public ATS APIs)** — fetch live postings from Greenhouse,
  Lever and Ashby public job boards; manual import for any other source.
- **Hard-gate screening (user-configured)** — postings that fail a hard rule
  are rejected up front (grade **X**) with a traceable reason, before any
  scoring:
  - *Language*: a posting requiring more Japanese than your configured level
    (JLPT N1/N2, native, fluent, business-level …) is rejected.
  - *Experience*: if you set a cap (`max_required_years`), postings requiring
    more are rejected. Leave it `null` and there is no hard cap.
  - *Location*: postings outside your target city (and not remote/hybrid)
    are down-scored.
- **Fuzzy skill matching** — exact substring → synonym map (PostgreSQL ↔
  Postgres, k8s ↔ Kubernetes, JS ↔ JavaScript …) → fuzzy similarity
  (rapidfuzz if installed, difflib otherwise).
- **A–X grading & ranked reports** — soft scoring (skills, years, location,
  role fit, company score) grades what passes the gates A/B/C/D; the CLI
  writes a dated Markdown report with a separate section listing every X
  reject and why.
- **Fact-locked experience base** — your work/project/education facts are
  stored structured and locked; the optional AI resume tailoring may only
  re-organise those facts, never invent numbers, skills or results.
- **Optional AI features** — resume fact extraction, per-posting tailored
  resumes (DOCX + PDF), application copy and company discovery, all behind
  your own OpenAI API key. Everything above works without one.

## Quick demo (fictional data, 1 minute)

```bash
python3 seed_data.py --demo     # loads examples/ (fictional candidate + postings)
python3 screen.py --demo        # writes output/report-YYYY-MM-DD.md
```

The sample postings are designed to show each behaviour: a clean pass, a
JLPT N2 hard reject, a business-Japanese hard reject, an over-the-cap
experience reject, a PostgreSQL/Postgres synonym match, a remote pass, and
an out-of-city down-score. `examples/sample_profile.json` shows one
possible configuration (Japanese level `daily`, experience cap 2 years) —
it is an example, not a default persona.

## Configuration

Screening settings are **yours**, set in one of two places:

1. **UI** — run the app (below) and fill in 个人设置 in the sidebar
   (stored in your local `jobhunter.db`).
2. **CLI** — copy the example and edit it:

```bash
cp config.example.json config.json   # gitignored — never committed
```

| Field | Meaning |
|---|---|
| `target_city` | City you want to work in; `""` = no preference. |
| `japanese_level` | Your level: `none` / `daily` / `business` / `N2` / `N1` / `native`. Postings requiring more are hard-rejected. |
| `max_required_years` | Hard cap on required experience; `null` = gate off. |
| `relevant_years` | Your years of experience (soft scoring only). |
| `own_skills` | Your skills, used for matching before you build an experience base. |
| `target_roles` | Roles you target (reporting). |

Resolution order for the CLI: DB profile (if filled in) → `config.json` →
a clear "no profile configured" message. `screen.py --demo` always uses
the fictional example profile.

## Run the UI

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Browser opens at `http://localhost:8501`. Initialise an empty database
first with `python3 seed_data.py` (no arguments).

## Scheduled runs

`run_scheduled.sh` / `run_scheduled.bat` fetch fresh postings for the
companies stored in your DB, then re-run the CLI screening.

Windows Task Scheduler: create a daily 08:00 task running
`run_scheduled.bat` with "Start in" set to this folder.

Linux/macOS cron:

```cron
0 8 * * *  cd /path/to/job-hunter && ./run_scheduled.sh >> run.log 2>&1
```

## AI settings (optional)

Set your own key in the sidebar, or via environment:

```powershell
$env:OPENAI_API_KEY="your-key"
$env:OPENAI_MODEL="your-model-name"
```

The API key is never written to SQLite. Note: company discovery uses the
OpenAI web-search tool (a paid API call); if your account/model lacks that
tool the page shows an error and everything else keeps working.

## Data safety

- `jobhunter.db`, `config.json` and `output/` are gitignored: your resume
  facts, settings and application records live only on your machine.
- When AI features are used, the relevant JD and selected facts are sent
  to the AI API **you** configured.
- All AI resume prompts require: never generate numbers, skills, projects,
  language abilities or results that are not in the fact base.

## Changelog

### V3.0.1 — Remote-negation fix
- Soft location check is now negation-aware: "no remote option", "リモート不可", "フル出社" no longer count as remote (matching engine and connectors).

### V3.0.0 — Productisation
- Screening rules moved out of the code into per-user configuration
  (DB profile / `config.json`); the experience hard gate now applies only
  when a cap is configured; personal seed data replaced by fictional
  `examples/` with a `--demo` mode; README repositioned as a
  general-purpose tool for any job seeker.

### V2.1 — Hard gates & fuzzy matching
- Two-stage screening (hard gate → A–D scoring), Japanese-requirement
  detection (negation-aware year extraction), three-stage skill matching
  (exact → synonyms → fuzzy), stdlib CLI screening with ranked Markdown
  reports, scheduled runs.

### V2.0 — Command Center (original)
- SQLite data layer with legacy migration, fact-locked experience base,
  Greenhouse/Lever/Ashby connectors, A/B/C/D grading, AI resume tailoring
  with DOCX/PDF export, application pipeline, market-skill statistics.
