# -*- coding: utf-8 -*-
"""White-box tests for the V4.0.0 matching gates (stdlib only).

Run:  python3 test_matching_v4.py

Covers: Japanese gate regression, English gate, Chinese gate, experience
cap, minimum salary, work style, keyword reject / downscore rules.
Style follows test_resume_parser.py: plain asserts, printed progress.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from matching import analyze_job  # noqa: E402

EXPS = [
    {'kind': '工作经历', 'title': 'Data Analyst', 'org': 'Example Co.',
     'details': 'SQL reporting and Python scripts', 'tags': 'SQL, Python, Git'},
    {'kind': '语言', 'title': 'Languages', 'org': '',
     'details': 'English working proficiency', 'tags': 'English'},
]

BASE = {'japanese_level': 'daily', 'relevant_years': 1, 'target_city': 'Tokyo'}

PASSED = 0


def job(title='Data Engineer', jd='Build SQL pipelines with Python and Git.',
        company='Example K.K.', city='Tokyo', **kw):
    j = {'title': title, 'jd': jd, 'company': company, 'city': city,
         'url': '', 'salary_text': '', 'work_language': ''}
    j.update(kw)
    return j


def profile(**kw):
    p = dict(BASE)
    p.update(kw)
    return p


def check(label, cond):
    global PASSED
    assert cond, f'FAILED: {label}'
    PASSED += 1
    print(f'  ok: {label}')


def grade(j, p):
    return analyze_job(j, EXPS, p)['grade']


def reasons(j, p):
    return '；'.join(analyze_job(j, EXPS, p)['reasons'])


def main():
    print('== Japanese gate (regression) ==')
    r = analyze_job(job(jd='店舗サポート。日本語能力試験N2必須。SQLを使います。'), EXPS, profile())
    check('daily user vs JLPT N2 -> X', r['grade'] == 'X')
    check('reason mentions 日语', '日语' in '；'.join(r['reject_reasons']))
    r = analyze_job(job(jd='ビジネスレベルの日本語必須。SQLとPythonの業務。'),
                    EXPS, profile(japanese_level='business'))
    check('business user vs business-level Japanese -> pass', r['grade'] != 'X')
    r = analyze_job(job(jd='データ移行。日本語能力試験N1必須。'),
                    EXPS, profile(japanese_level='business'))
    check('business user vs JLPT N1 (~fluent) -> X', r['grade'] == 'X')

    print('== English gate (V4, off until set) ==')
    j_fluent = job(jd='Fluent English is required. All meetings are held in fluent English. SQL and Python work.')
    r = analyze_job(j_fluent, EXPS, profile(english_level='daily'))
    check('daily user vs fluent English -> X', r['grade'] == 'X')
    check('reason mentions 英语', '英语' in '；'.join(r['reject_reasons']))
    r = analyze_job(job(jd='Business-level English required for client calls. SQL and Python work.'),
                    EXPS, profile(english_level='business'))
    check('business user vs business-level English -> pass', r['grade'] != 'X')
    r = analyze_job(j_fluent, EXPS, profile())
    check('english_level unset -> gate OFF, fluent posting passes', r['grade'] != 'X')

    print('== Chinese gate (V4, off until set) ==')
    r = analyze_job(job(jd='客户沟通岗位，要求中文母语者。SQL数据处理。'),
                    EXPS, profile(chinese_level='daily'))
    check('daily user vs 中文母语 -> X', r['grade'] == 'X')
    check('reason mentions 中文', '中文' in '；'.join(r['reject_reasons']))
    r = analyze_job(job(jd='需要商务中文沟通能力，负责数据报表。SQL经验。'),
                    EXPS, profile(chinese_level='business'))
    check('business user vs 商务中文 -> pass', r['grade'] != 'X')
    r = analyze_job(job(jd='要求中文母语者。'), EXPS, profile())
    check('chinese_level unset -> gate OFF', r['grade'] != 'X')

    print('== Experience cap (regression) ==')
    r = analyze_job(job(jd='Requirements: 5+ years of experience in data engineering. SQL.'),
                    EXPS, profile(max_required_years=2))
    check('cap 2 vs 5+ years -> X', r['grade'] == 'X')
    r = analyze_job(job(jd='Requirements: 5+ years of experience. SQL.'),
                    EXPS, profile())
    check('no cap set -> senior posting not hard-rejected', r['grade'] != 'X')

    print('== Minimum salary (V4) ==')
    p_sal = profile(min_salary=6000000)
    r = analyze_job(job(salary_text='年収400万円〜500万円'), EXPS, p_sal)
    check('salary upper 500万 < min 600万 -> X', r['grade'] == 'X')
    check('reason mentions 薪资', '薪资' in '；'.join(r['reject_reasons']))
    r = analyze_job(job(salary_text=''), EXPS, p_sal)
    check('salary unknown -> pass (never rejects)', r['grade'] != 'X')
    check('salary unknown -> hint in reasons', '薪资未知' in reasons(job(salary_text=''), p_sal))
    r = analyze_job(job(salary_text='年収700万円〜900万円'), EXPS, p_sal)
    check('salary upper 900万 >= min 600万 -> pass', r['grade'] != 'X')
    r = analyze_job(job(salary_text='年収600万円以上'), EXPS, profile(min_salary=9000000))
    check('"600万円以上" is a floor, no upper bound -> pass', r['grade'] != 'X')
    r = analyze_job(job(salary_text='JPY 5.0M - 7.0M'), EXPS, profile(min_salary=8000000))
    check('JPY 5.0M-7.0M upper 700万 < min 800万 -> X', r['grade'] == 'X')

    print('== Work style (V4) ==')
    j_onsite = job(jd='勤務形態：フル出社必須。在宅勤務不可。SQLとPythonの業務。', city='Tokyo')
    r = analyze_job(j_onsite, EXPS, profile(work_style='remote'))
    check('remote user vs フル出社 -> X', r['grade'] == 'X')
    check('reason mentions 工作方式', '工作方式' in '；'.join(r['reject_reasons']))
    r = analyze_job(j_onsite, EXPS, profile())
    check('work_style unset (any) vs フル出社 -> pass', r['grade'] != 'X')
    j_hybrid = job(jd='ハイブリッド勤務可（週2日出社）。SQLとPythonの業務。', city='Tokyo')
    r = analyze_job(j_hybrid, EXPS, profile(work_style='hybrid'))
    check('hybrid user vs hybrid posting -> pass, no style penalty',
          r['grade'] != 'X' and not any('降分' in x for x in r['reasons']))
    r_plain = analyze_job(job(), EXPS, profile(work_style='hybrid'))
    r_any = analyze_job(job(), EXPS, profile())
    check('hybrid user vs no-remote-mention posting -> -10 downscore, not X',
          r_plain['grade'] != 'X' and r_plain['match_score'] == r_any['match_score'] - 10)

    print('== Keyword rules (V4 rule builder) ==')
    p_reject = profile(_user_rules=[{'pattern': '出張', 'action': 'reject', 'enabled': True}])
    r = analyze_job(job(jd='月数回の出張があります。SQLとPythonの業務。'), EXPS, p_reject)
    check('reject rule hit -> X', r['grade'] == 'X')
    check('reject reason contains the keyword', '出張' in '；'.join(r['reject_reasons']))

    j_game = job(title='Data Engineer', jd='ゲーム業界向けデータ基盤。SQLとPython、Gitを使います。')
    p_down = profile(_user_rules=[{'pattern': 'ゲーム', 'action': 'downscore', 'enabled': True}])
    r0 = analyze_job(j_game, EXPS, profile())
    r1 = analyze_job(j_game, EXPS, p_down)
    check('downscore rule -> exactly -20 points', r1['match_score'] == r0['match_score'] - 20)
    check('downscore reason is traceable', any('ゲーム' in x and '降分' in x for x in r1['reasons']))
    check('downscore does not hard-reject', r1['grade'] != 'X')

    p_disabled = profile(_user_rules=[{'pattern': '出張', 'action': 'reject', 'enabled': False}])
    r = analyze_job(job(jd='出張があります。SQLの業務。'), EXPS, p_disabled)
    check('disabled rule is ignored', r['grade'] != 'X')

    print(f'ALL {PASSED} ASSERTIONS PASSED')


if __name__ == '__main__':
    main()
