# Job Hunter — A Configurable Job-Screening Assistant

**Version 4.0.0** — see `VERSION` and the Changelog below. Release history: V2.1 (hard-gate screening, fuzzy matching, CLI) → V3.0 (per-user configuration) → V3.0.1 (remote-negation fix) → V4.0 (single-machine distribution for first users).

Job Hunter helps **any job seeker** collect postings and screen them against
**their own** hard rules and skills, instead of scrolling hundreds of
irrelevant listings. The screening engine is the core; every threshold is
configuration, and every user's data stays in their own local database.

## Product form (V4): single-machine distribution / 单机分发版

V4 is distributed as a **single-machine app**: each user runs their own copy
on their own computer, with their **own independent local database**
(`jobhunter.db` in their copy's folder). There are no accounts and no shared
server — user data is isolated by construction, and nothing leaves the
machine except the optional AI calls the user configures themselves.
Company discovery works in two steps that stay deliberately separate:
ranking lists (the seven built-in `ranking_sources`: global unicorns, AI
company rankings, YC, Forbes Best Employers, LinkedIn Top Companies,
Glassdoor Best Places to Work, most innovative companies) surface candidate
companies into the pool, and the user then scores each company manually on
five dimensions (quality / growth / salary / location / AI relevance) with
the sliders in the company library. Company scores are human judgements,
not scraped numbers.

## LinkedIn / Indeed login scraping: NOT in V4 / 登录抓取结论

V4 does **not** log in to LinkedIn, Indeed or similar platforms to scrape
postings, and this is a deliberate product decision, not a missing feature:

- **Terms of service**: both platforms prohibit automated scraping /
  automated account access in their terms; a distributed tool cannot put
  its users in breach by default.
- **Bot challenges**: CAPTCHAs and two-factor / device verification make
  login automation unreliable and high-maintenance.
- **Account risk**: automated access can get the *user's own* account
  restricted or banned — an unacceptable side effect for a job-search tool.
- **Session security & upkeep**: storing or reusing a user's login session
  is a credential-handling liability, and the flows break whenever the
  platforms change their pages.

The supported channel for those platforms is the existing **manual JD
import**: copy the posting text and paste it into the 岗位池 (job pool) —
it then goes through exactly the same gates and scoring as fetched jobs.
A possible future *personal browser-assist* mode (the user's own browser,
human-in-the-loop, no credential storage) is explicitly **out of V4 scope**.

## Features

- **Connectors (public ATS APIs)** — fetch live postings from Greenhouse,
  Lever and Ashby public job boards; manual import for any other source.
- **Hard-gate screening (user-configured)** — postings that fail a hard rule
  are rejected up front (grade **X**) with a traceable reason, before any
  scoring. All gates are set in the UI sidebar （个人设置） or `config.json`:
  - *Language (V4: three languages)*: Japanese, English and Chinese each
    have their own level on one shared scale
    (none < daily/conversational < business < fluent < native; JLPT N2 ≈
    business, JLPT N1 ≈ fluent). A posting requiring strictly more than
    your level is rejected. Japanese keeps its `daily` fallback; the
    English/Chinese gates are **off until you set a level**.
  - *Experience*: if you set a cap (`max_required_years`), postings requiring
    more are rejected. Leave it `null` and there is no hard cap.
  - *Minimum salary (V4)*: set `min_salary` (JPY; the UI takes 万円） and a
    posting is rejected only when its salary upper bound parses clearly
    and is below your minimum. **An unknown salary never rejects.**
  - *Work style (V4)*: with `work_style` = hybrid / remote /
    hybrid_or_remote, postings that explicitly state on-site only
    （フル出社 / 出社必須 / no remote …) are rejected; postings that simply
    never mention remote work are down-scored instead.
  - *Location*: postings outside your target city (and not remote/hybrid)
    are down-scored.
- **Keyword rule builder (V4)** — your own rules, managed in the sidebar
  （关键词规则） or in `config.json`'s `user_rules`: each rule is a keyword
  matched against title + JD + company with an action — `reject` (hit =
  grade **X**, reason names the keyword) or `downscore` (hit = −20 points
  and the grade follows the reduced score). Rules can be disabled or
  deleted; the engine receives them as data and stays a pure function.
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
- **Resume import without any API key** — a pure-standard-library local
  rule parser (`resume_parser.py`) splits an old resume (EN/CN/JP section
  headings, date ranges, skill-dictionary tags) into the same structured
  facts as the AI path: work / projects / education / skills / languages /
  certificates. Matching and template application copy also work locally.
- **Optional AI features** — with your own OpenAI API key you additionally
  get AI resume fact extraction (an alternative to the local parser),
  per-posting deep resume tailoring (DOCX + PDF) and company discovery via
  web search. The key only enhances those; nothing core depends on it.

## Quick demo (sample data, 1 minute)

```bash
python3 seed_data.py --demo     # loads examples/ (sample candidate + postings)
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
| `english_level` | (V4) Your English level: `none` / `daily` / `conversational` / `business` / `fluent` / `native`. Empty/omitted = English gate off. |
| `chinese_level` | (V4) Your Chinese level, same scale as `english_level`. Empty/omitted = Chinese gate off. |
| `max_required_years` | Hard cap on required experience; `null` = gate off. |
| `min_salary` | (V4) Minimum salary as a JPY integer (UI collects 万円）; `null`/`0` = gate off. Only a clearly parsed salary upper bound below this rejects. |
| `work_style` | (V4) `any` / `onsite` / `hybrid` / `remote` / `hybrid_or_remote`. Explicit on-site-only postings are rejected when you require hybrid/remote. |
| `user_rules` | (V4) Keyword rules: list of `{"pattern", "action": "reject"\|"downscore", "enabled", "note"}`. UI-saved rules live in the DB and take precedence. |
| `relevant_years` | Your years of experience (soft scoring only). |
| `own_skills` | Your skills, used for matching before you build an experience base. |
| `target_roles` | Roles you target (reporting). |

Resolution order for the CLI: DB profile (if filled in) → `config.json` →
a clear "no profile configured" message. `screen.py --demo` always uses
the sample profile in `examples/`.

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

No key is needed for resume splitting, screening/matching or template
application copy — those run fully locally. A key only enables the AI
extraction alternative, deep resume tailoring and web company discovery.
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

### V4.0.0 — Single-machine distribution for first users / 单机分发版
- 个人设置页补齐全部硬门槛控件（V3 时日语等级与经验上限只能改配置文件）：
  日语等级、英语等级、中文等级、经验上限开关、最低薪资（万円输入、内部
  存日元整数）、工作方式，保存时自动失效旧的匹配缓存。
- 引擎语言门槛通用化：日/英/中三语共用一套等级序
  (none < daily/conversational < business < fluent < native；JLPT N2 ≈
  business、N1 ≈ fluent)，岗位要求严格高于用户等级才拒绝；英语/中文
  门槛未设置时不启用。顺带修复 JLPT 正则 `\b` 在日文字符前不触发、
  会漏检「日本語能力試験N1必須」的老问题。
- New salary gate: rejects only on a clearly parsed salary upper bound
  below `min_salary`; unknown salary never rejects (hint only).
- New work-style gate: explicit on-site-only postings （フル出社等） are
  rejected for hybrid/remote users; no remote mention = −10 down-score.
- Keyword rule builder: `user_rules` table + sidebar management UI
  (add / enable-disable / delete); `reject` = grade X with the keyword in
  the reason, `downscore` = −20 points and re-grading. Rules are injected
  into the engine as profile data (DB via UI/`screen.py`, or the
  `user_rules` array in `config.json`) — the engine stays pure.
- Product form documented: single-machine distribution, per-user local
  DB, ranking-list company discovery + manual five-dimension scoring.
  LinkedIn/Indeed login scraping is explicitly NOT implemented (see the
  dedicated section above); manual JD paste remains the channel.
- Tests: `test_matching_v4.py` (32 assertions over all gates) added; the
  V3.0.1 demo regression (10 sample postings: 7 pass / 3 X) is unchanged.

### V3.0.1 — Remote-negation fix
- Soft location check is now negation-aware: "no remote option", "リモート不可", "フル出社" no longer count as remote (matching engine and connectors).

### V3.0.0 — Productisation
- Screening rules moved out of the code into per-user configuration
  (DB profile / `config.json`); the experience hard gate now applies only
  when a cap is configured; sample data provided under `examples/`
  with a `--demo` mode.

### V2.1 — Hard gates & fuzzy matching
- Two-stage screening (hard gate → A–D scoring), Japanese-requirement
  detection (negation-aware year extraction), three-stage skill matching
  (exact → synonyms → fuzzy), stdlib CLI screening with ranked Markdown
  reports, scheduled runs.

### V2.0 — Command Center (original)
- SQLite data layer with legacy migration, fact-locked experience base,
  Greenhouse/Lever/Ashby connectors, A/B/C/D grading, AI resume tailoring
  with DOCX/PDF export, application pipeline, market-skill statistics.
