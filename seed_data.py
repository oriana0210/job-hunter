# -*- coding: utf-8 -*-
"""Database initialisation / demo seeding (stdlib only, via database.py).

Usage:
  python3 seed_data.py            Initialise an EMPTY jobhunter.db and print
                                  how to configure your own profile.
  python3 seed_data.py --demo     Load the FICTIONAL example data from
                                  examples/ (sample profile, experiences and
                                  postings) so you can try the screening
                                  pipeline end to end.
  python3 seed_data.py --force    Rebuild the DB from scratch (with either
                                  mode above). Without --force an existing
                                  DB is left untouched.

No real person's data ships with this repository: examples/ is fictional,
and your own profile belongs in the UI settings or config.json (gitignored).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import database

EXAMPLES = HERE / 'examples'


def _load(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


def _job_row(j, source):
    jd_parts = [j.get('description') or '']
    if j.get('skills'):
        jd_parts.append('Skills: ' + ', '.join(j['skills']))
    if j.get('japanese_required'):
        jd_parts.append(f"Japanese requirement (structured): {j['japanese_required']}")
    return {
        'company': j.get('company', ''),
        'title': j.get('title', ''),
        'city': j.get('location', ''),
        'url': j.get('url', ''),
        'jd': '\n'.join(p for p in jd_parts if p),
        'source': source,
        'salary_text': j.get('salary') or '',
        'work_language': j.get('japanese_required') or '',
        'min_years': j.get('min_years'),
    }


def seed_demo():
    profile = _load('sample_profile.json')
    profile = {k: v for k, v in profile.items() if not k.startswith('_')}
    experiences = _load('sample_experiences.json')
    jobs = [_job_row(j, 'examples/sample_jobs.json') for j in _load('sample_jobs.json')]

    database.execute(
        '''UPDATE profile SET display_name=?, email=?, phone=?, target_city=?,
           relevant_years=?, preferred_language=?, target_roles=?,
           japanese_level=?, max_required_years=?, updated_at=datetime('now') WHERE id=1''',
        (profile.get('display_name', ''), profile.get('email', ''), profile.get('phone', ''),
         profile.get('target_city', ''), profile.get('relevant_years', 0),
         profile.get('preferred_language', ''), profile.get('target_roles', ''),
         profile.get('japanese_level', 'daily'), profile.get('max_required_years')))

    for e in experiences:
        database.execute(
            'INSERT INTO experiences(kind,title,org,start,end,details,tags,lang,source,fact_locked) VALUES(?,?,?,?,?,?,?,?,?,1)',
            (e['kind'], e['title'], e['org'], e['start'], e['end'], e['details'], e['tags'], e['lang'], 'examples'))

    for j in jobs:
        database.execute(
            'INSERT OR IGNORE INTO jobs(company,title,city,url,jd,source,salary_text,work_language) VALUES(?,?,?,?,?,?,?,?)',
            (j['company'], j['title'], j['city'], j['url'], j['jd'], j['source'], j['salary_text'], j['work_language']))

    print(f'Seeded demo jobhunter.db from examples/: profile={profile["display_name"]} (fictional), '
          f'experiences={len(experiences)}, jobs={len(jobs)} '
          f'(japanese_level={profile.get("japanese_level")}, max_required_years={profile.get("max_required_years")})')
    print('Try it:  python3 screen.py --demo')


def main():
    demo = '--demo' in sys.argv
    force = '--force' in sys.argv
    db_file = HERE / 'jobhunter.db'
    if db_file.exists() and not force:
        print(f'{db_file.name} already exists; pass --force to rebuild it.')
        return
    if db_file.exists():
        db_file.unlink()
    database.init_db()

    if demo:
        seed_demo()
    else:
        print('Initialised an empty jobhunter.db (no profile, no jobs).')
        print('Next steps — configure YOUR OWN screening profile:')
        print('  1. UI:      run the Streamlit app and fill in 个人设置 (sidebar).')
        print('  2. CLI:     copy config.example.json to config.json and edit it')
        print('              (config.json is gitignored; screen.py reads it).')
        print('  Or just try the fictional demo:  python3 seed_data.py --demo --force')


if __name__ == '__main__':
    main()
