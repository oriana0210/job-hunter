#!/usr/bin/env python3
"""Build/refresh the job-pool snapshot outside the web app.

Why this exists: a browser session is the worst place to run a long crawl —
the tab can close, the hosted app can sleep, the network can drop. This
script runs the same resumable fetch as the UI (per-company checkpoints in
fetch_state, commit after every company, 3-attempt retry in connectors),
so it can be started, killed and restarted freely; fresh companies
(default: fetched within 6 hours) are skipped and the rest resume.

Usage:
    python3 build_snapshot.py                 # resume-aware refresh
    python3 build_snapshot.py --force         # ignore freshness, refetch all
    python3 build_snapshot.py --max-age 24    # freshness window in hours

It operates on ./jobhunter.db in the current directory, exactly like the
web app, so a scheduled job can build the snapshot and ship the DB file.
"""
import argparse
import datetime
import sys

from database import (init_db, seed_preset_companies, rows, execute,
                      get_fetch_state, mark_fetch, fetch_is_fresh, get_profile)
from connectors import fetch_jobs, location_relevant


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--max-age', type=float, default=6.0,
                    help='freshness window in hours (default 6)')
    args = ap.parse_args()

    init_db()
    seed_preset_companies()
    profile = get_profile()
    target_city = profile.get('target_city') or 'Tokyo'
    comps = [dict(r) for r in rows(
        "SELECT * FROM companies WHERE source_type IN ('Greenhouse','Lever','Ashby','RemoteOK','Arbeitnow','Jobicy','Remotive') AND board_token<>'' ORDER BY name")]
    state = get_fetch_state()
    print(f'{len(comps)} fetchable companies; target city filter: {target_city}')

    total = kept = skipped = failed = done_co = 0
    for co in comps:
        if not args.force and fetch_is_fresh(state.get(co['id']), args.max_age):
            skipped += 1
            print(f"skip (fresh)  {co['name']}")
            continue
        mark_fetch(co['id'], 'started')
        try:
            items = fetch_jobs(co['source_type'], co['board_token'])
            c_kept = 0
            for x in items:
                if not location_relevant((x.get('city', '') + ' ' + x.get('jd', '')), target_city):
                    continue
                execute('''INSERT OR IGNORE INTO jobs(company_id,company,title,city,url,jd,source,created,salary_text)
                           VALUES(?,?,?,?,?,?,?,?,?)''',
                        (co['id'], x.get('company') or co['name'], x['title'], x.get('city', ''), x.get('url', ''),
                         x.get('jd', ''), x.get('source', ''), str(datetime.date.today()),
                         x.get('salary_text', '')))
                c_kept += 1
            mark_fetch(co['id'], 'done', len(items), c_kept)
            total += len(items); kept += c_kept; done_co += 1
            print(f"done          {co['name']}: fetched {len(items)}, kept {c_kept}")
        except Exception as e:
            mark_fetch(co['id'], 'failed', 0, 0, str(e)[:200])
            failed += 1
            print(f"FAILED        {co['name']}: {e}")

    print(f'summary: fetched {done_co} companies ({total} jobs, kept {kept}), '
          f'skipped {skipped}, failed {failed}')
    return 0 if failed == 0 else 2


if __name__ == '__main__':
    sys.exit(main())
