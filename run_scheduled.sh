#!/usr/bin/env bash
# Scheduled run: fetch fresh jobs from companies stored in the DB (ATS
# connectors), then re-run CLI screening and write a dated report.
# Cron example (daily 08:00):  0 8 * * *  cd /path/to/job-hunter-v2 && ./run_scheduled.sh
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
[ -x ".venv/bin/python" ] && PY=".venv/bin/python"

$PY - <<'EOF'
# Fetch step (guarded: needs requests/bs4 and a seeded DB; skipped otherwise).
try:
    import database
    from connectors import fetch_jobs, location_relevant
    companies = database.rows("SELECT * FROM companies WHERE board_token != ''")
    added = 0
    for comp in companies:
        try:
            for j in fetch_jobs(comp['source_type'], comp['board_token']):
                if not location_relevant(j.get('city', '')):
                    continue
                database.execute(
                    'INSERT OR IGNORE INTO jobs(company_id,company,title,city,url,jd,source,salary_text) VALUES(?,?,?,?,?,?,?,?)',
                    (comp['id'], comp['name'], j.get('title', ''), j.get('city', ''), j.get('url', ''),
                     j.get('jd', ''), j.get('source', ''), j.get('salary_text', '')))
                added += 1
        except Exception as e:
            print(f"fetch failed for {comp['name']}: {e}")
    print(f'fetch step done, candidate rows processed: {added}')
except Exception as e:
    print(f'fetch step skipped ({e}); screening local data only.')
EOF

$PY screen.py
