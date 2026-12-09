# -*- coding: utf-8 -*-
"""CLI screening (stdlib only): hard gates + scoring -> ranked Markdown report.

Where settings come from (first match wins):
  --demo            the fictional examples/ profile + sample data
  otherwise         1. profile row in jobhunter.db (set via the UI), if filled in
                    2. config.json (copy config.example.json; gitignored)
                    3. neither -> prints how to configure and exits

Jobs come from jobhunter.db; in --demo mode they fall back to
examples/sample_jobs.json when the DB has none.

Usage:  python3 screen.py [--demo] [--outdir output]
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from matching import analyze_job  # stdlib-only module
import config as config_mod

EXAMPLES = HERE / 'examples'


def _load_example(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


def _map_sample_jobs(raw):
    jobs = []
    for j in raw:
        jd_parts = [j.get('description') or '']
        if j.get('skills'):
            jd_parts.append('Skills: ' + ', '.join(j['skills']))
        if j.get('japanese_required'):
            jd_parts.append(f"Japanese requirement (structured): {j['japanese_required']}")
        jobs.append({
            'company': j.get('company', ''), 'title': j.get('title', ''),
            'city': j.get('location', ''), 'url': j.get('url', ''),
            'jd': '\n'.join(p for p in jd_parts if p),
            'salary_text': j.get('salary') or '',
            'work_language': j.get('japanese_required') or '',
            'min_years': j.get('min_years'),
        })
    return jobs


def load_db_tables():
    """Return (jobs, profile, experiences) from jobhunter.db, or (None,)*3.

    V4: enabled keyword rules from the user_rules table (when it exists)
    are attached to the profile as profile['_user_rules'] for the engine.
    A pre-V4 database without that table simply yields no rules.
    """
    import sqlite3
    db = HERE / 'jobhunter.db'
    if not db.exists():
        return None, None, None
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    try:
        jobs = [dict(r) for r in c.execute('SELECT * FROM jobs').fetchall()]
        prow = c.execute('SELECT * FROM profile WHERE id=1').fetchone()
        profile = dict(prow) if prow else {}
        exps = [dict(r) for r in c.execute('SELECT * FROM experiences').fetchall()]
        try:
            profile['_user_rules'] = [
                {'pattern': r['pattern'], 'action': r['action'],
                 'enabled': bool(r['enabled']), 'note': r['note'] or ''}
                for r in c.execute('SELECT * FROM user_rules WHERE enabled=1 ORDER BY id').fetchall()]
        except sqlite3.Error:
            profile['_user_rules'] = []
    except sqlite3.Error:
        return None, None, None
    finally:
        c.close()
    return jobs, profile, exps


def profile_is_configured(profile):
    if not profile:
        return False
    return any(str(profile.get(k) or '').strip()
               for k in ('display_name', 'email', 'target_city', 'target_roles'))


def resolve(demo):
    """Return (jobs, profile, experiences, source_label) or (None, msg)."""
    db_jobs, db_profile, db_exps = load_db_tables()

    if demo:
        profile = {k: v for k, v in _load_example('sample_profile.json').items()
                   if not k.startswith('_')}
        # Demo stays hermetic: only the sample profile's own gates apply,
        # never the user's real keyword rules from the DB.
        profile['_user_rules'] = []
        experiences = _load_example('sample_experiences.json')
        if db_jobs:
            return db_jobs, profile, experiences, 'jobhunter.db + examples profile (demo)'
        return (_map_sample_jobs(_load_example('sample_jobs.json')), profile,
                experiences, 'examples/sample_jobs.json (demo)')

    if profile_is_configured(db_profile):
        profile = dict(db_profile)
        if not profile.get('japanese_level'):
            profile['japanese_level'] = 'daily'
        return db_jobs or [], profile, db_exps or [], 'jobhunter.db profile'

    cfg = config_mod.load_config()
    if cfg:
        db_rules = (db_profile or {}).get('_user_rules') or []
        profile = dict(cfg)
        if not profile.get('japanese_level'):
            profile['japanese_level'] = 'daily'
        # V4: keyword rules may come from config.json's user_rules array;
        # enabled DB rules (attached by load_db_tables) win when present.
        profile['_user_rules'] = db_rules if db_rules else (cfg.get('user_rules') or [])
        experiences = db_exps or []
        if not experiences and cfg.get('own_skills'):
            experiences = [{'tags': ', '.join(cfg['own_skills'])}]
        return db_jobs or [], profile, experiences, 'config.json'

    return None, ('No profile configured — nothing to screen against.\n'
                  'Set up YOUR screening profile first:\n'
                  '  1. UI:  run the Streamlit app and fill in 个人设置 (sidebar), or\n'
                  '  2. CLI: copy config.example.json to config.json and edit it, or\n'
                  '  3. Demo: python3 seed_data.py --demo && python3 screen.py --demo')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--demo', action='store_true',
                    help='screen the fictional examples/ data')
    ap.add_argument('--outdir', default=str(HERE / 'output'))
    args = ap.parse_args()

    resolved = resolve(args.demo)
    if resolved[0] is None:
        print(resolved[1])
        return
    jobs, profile, experiences, source = resolved
    if not jobs:
        print(f'Profile loaded from {source}, but there are no jobs to screen yet. '
              'Fetch some via the UI/connectors, or run with --demo.')
        return

    results = []
    for job in jobs:
        r = analyze_job(job, experiences, profile)
        r['job'] = job
        results.append(r)

    grade_order = {'A': 0, 'B': 1, 'C': 2, 'D': 3, 'X': 9}
    passed = sorted([r for r in results if r['grade'] != 'X'],
                    key=lambda r: (grade_order[r['grade']], -r['match_score']))
    rejected = [r for r in results if r['grade'] == 'X']

    cap = profile.get('max_required_years')
    cap_text = f'{cap:g} 年' if isinstance(cap, (int, float)) else '未设置（不启用经验硬门槛）'
    today = date.today().isoformat()
    lines = [f'# Job Screening Report — {today}', '',
             f'- 数据来源：{source}｜共 {len(results)} 个岗位',
             f'- 画像硬门槛：日语水平 = {profile.get("japanese_level")}，'
             f'经验上限 = {cap_text}，相关年限 = {profile.get("relevant_years")} 年']
    extra_gates = []
    if profile.get('english_level'):
        extra_gates.append(f'英语水平 = {profile.get("english_level")}')
    if profile.get('chinese_level'):
        extra_gates.append(f'中文水平 = {profile.get("chinese_level")}')
    if profile.get('min_salary'):
        extra_gates.append(f'最低薪资 = {float(profile["min_salary"]) / 10000:g} 万円')
    if (profile.get('work_style') or 'any') != 'any':
        extra_gates.append(f'工作方式 = {profile.get("work_style")}')
    if profile.get('_user_rules'):
        extra_gates.append(f'关键词规则 = {len(profile["_user_rules"])} 条')
    if extra_gates:
        lines.append('- 其他门槛（V4）：' + '，'.join(extra_gates))
    lines += [f'- 通过硬门槛：{len(passed)}｜硬拒绝（X）：{len(rejected)}', '',
             '## 排名（通过）', '',
             '| # | 等级 | 分数 | 公司 | 岗位 | 地点 | 匹配技能 |',
             '|---|---|---|---|---|---|---|']
    for i, r in enumerate(passed, 1):
        j = r['job']
        lines.append(f"| {i} | {r['grade']} | {r['match_score']} | {j.get('company','')} | "
                     f"{j.get('title','')} | {j.get('city','')} | {', '.join(r['matched'][:6])} |")
    lines += ['', '## 硬拒绝（X）', '']
    if rejected:
        lines += ['| 公司 | 岗位 | 拒绝原因 |', '|---|---|---|']
        for r in rejected:
            j = r['job']
            lines.append(f"| {j.get('company','')} | {j.get('title','')} | {'；'.join(r['reject_reasons'])} |")
    else:
        lines.append('（无）')
    lines += ['', '## 明细', '']
    for r in passed + rejected:
        j = r['job']
        lines.append(f"### [{r['grade']}] {j.get('title','')} — {j.get('company','')}")
        lines.append(f"- 分数：{r['match_score']}｜地点：{j.get('city','')}｜链接：{j.get('url','')}")
        for reason in r['reasons']:
            lines.append(f'- {reason}')
        lines.append('')

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    report = outdir / f'report-{today}.md'
    report.write_text('\n'.join(lines), encoding='utf-8')

    print(f'Screened {len(results)} jobs from {source}: '
          f'{len(passed)} passed hard gates, {len(rejected)} hard-rejected (X).')
    for i, r in enumerate(passed[:3], 1):
        print(f"  Top{i}: [{r['grade']}] {r['match_score']}  {r['job'].get('title','')} — {r['job'].get('company','')}")
    for r in rejected:
        print(f"  X: {r['job'].get('title','')} — {r['job'].get('company','')} :: {'；'.join(r['reject_reasons'])}")
    print(f'Report: {report}')


if __name__ == '__main__':
    main()
