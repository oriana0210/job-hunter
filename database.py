import json
import sqlite3
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).with_name('jobhunter.db')


def connect():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys = ON')
    return c


def _table_exists(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _columns(c, name):
    if not _table_exists(c, name): return set()
    return {r[1] for r in c.execute(f'PRAGMA table_info("{name}")').fetchall()}


def _rename_legacy_if_needed(c, name, required_column):
    if not _table_exists(c, name) or required_column in _columns(c, name):
        return None
    base=f'{name}_v1'
    backup=base
    i=2
    while _table_exists(c, backup):
        backup=f'{base}_{i}'; i+=1
    c.execute(f'ALTER TABLE "{name}" RENAME TO "{backup}"')
    return backup


def init_db():
    c = connect()
    # V1 used the same table names for companies/jobs with fewer columns. Rename first,
    # then create the V2 schema and import the old rows.
    _rename_legacy_if_needed(c, 'companies', 'source_type')
    _rename_legacy_if_needed(c, 'jobs', 'company_id')

    c.executescript('''
    CREATE TABLE IF NOT EXISTS meta(
      key TEXT PRIMARY KEY,
      value TEXT
    );
    CREATE TABLE IF NOT EXISTS profile(
      id INTEGER PRIMARY KEY CHECK(id=1),
      display_name TEXT DEFAULT '',
      email TEXT DEFAULT '',
      phone TEXT DEFAULT '',
      target_city TEXT DEFAULT '',
      relevant_years REAL DEFAULT 0,
      preferred_language TEXT DEFAULT '',
      target_roles TEXT DEFAULT '',
      updated_at TEXT
    );
    INSERT OR IGNORE INTO profile(id,updated_at) VALUES(1, datetime('now'));

    CREATE TABLE IF NOT EXISTS experiences(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      kind TEXT NOT NULL,
      title TEXT NOT NULL,
      org TEXT DEFAULT '',
      start TEXT DEFAULT '',
      end TEXT DEFAULT '',
      details TEXT NOT NULL,
      tags TEXT DEFAULT '',
      lang TEXT DEFAULT '中文',
      source TEXT DEFAULT 'manual',
      fact_locked INTEGER DEFAULT 1,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS companies(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL UNIQUE,
      source_type TEXT DEFAULT '',
      board_token TEXT DEFAULT '',
      city TEXT DEFAULT '',
      career_url TEXT DEFAULT '',
      ranking_source TEXT DEFAULT '',
      ranking_note TEXT DEFAULT '',
      quality_score REAL DEFAULT 50,
      growth_score REAL DEFAULT 50,
      salary_score REAL DEFAULT 50,
      location_score REAL DEFAULT 50,
      ai_score REAL DEFAULT 50,
      tokyo_presence INTEGER DEFAULT 0,
      remote_japan INTEGER DEFAULT 0,
      notes TEXT DEFAULT '',
      created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS jobs(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      company_id INTEGER,
      company TEXT NOT NULL,
      title TEXT NOT NULL,
      city TEXT DEFAULT '',
      url TEXT DEFAULT '',
      jd TEXT NOT NULL,
      source TEXT DEFAULT '',
      created TEXT DEFAULT '',
      salary_text TEXT DEFAULT '',
      work_language TEXT DEFAULT '',
      status TEXT DEFAULT '发现',
      fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(company,title,url),
      FOREIGN KEY(company_id) REFERENCES companies(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS job_matches(
      job_id INTEGER PRIMARY KEY,
      grade TEXT,
      match_score REAL,
      company_score REAL,
      matched_json TEXT,
      missing_json TEXT,
      reasons_json TEXT,
      career_value_json TEXT,
      analyzed_at TEXT,
      FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS resume_versions(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      job_id INTEGER,
      language TEXT,
      filename_docx TEXT,
      filename_pdf TEXT,
      selected_experience_ids TEXT,
      summary TEXT,
      body_json TEXT,
      created_at TEXT DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS applications(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      job_id INTEGER UNIQUE,
      status TEXT DEFAULT '待判断',
      platform TEXT DEFAULT '',
      greeting TEXT DEFAULT '',
      email_subject TEXT DEFAULT '',
      email_body TEXT DEFAULT '',
      resume_version_id INTEGER,
      applied_at TEXT DEFAULT '',
      notes TEXT DEFAULT '',
      updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
      FOREIGN KEY(job_id) REFERENCES jobs(id) ON DELETE CASCADE,
      FOREIGN KEY(resume_version_id) REFERENCES resume_versions(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS ranking_sources(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL,
      category TEXT NOT NULL,
      query TEXT NOT NULL,
      enabled INTEGER DEFAULT 1,
      last_run TEXT DEFAULT ''
    );

    CREATE TABLE IF NOT EXISTS user_rules(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      pattern TEXT NOT NULL,
      action TEXT NOT NULL DEFAULT 'reject',
      enabled INTEGER DEFAULT 1,
      note TEXT DEFAULT '',
      created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS fetch_state(
      company_id INTEGER PRIMARY KEY,
      status TEXT DEFAULT '',
      fetched INTEGER DEFAULT 0,
      kept INTEGER DEFAULT 0,
      error TEXT DEFAULT '',
      updated_at TEXT DEFAULT ''
    );
    ''')

    defaults = [
        ('Global Unicorn / 高成长科技', '独角兽', '2026 global unicorn companies technology AI'),
        ('AI Companies', 'AI公司榜', '2026 leading AI companies global ranking'),
        ('YC Companies', 'YC', 'Y Combinator AI data developer tools companies Japan Tokyo'),
        ('Forbes Best Employers', '最佳雇主', 'Forbes best employers technology Japan Tokyo 2026'),
        ('LinkedIn Top Companies', '最佳雇主', 'LinkedIn Top Companies Japan 2026 technology'),
        ('Glassdoor Best Places to Work', '最佳雇主', 'Glassdoor best places to work technology Japan Tokyo 2026'),
        ('Most Innovative Companies', '创新公司', 'most innovative companies 2026 AI technology Japan Tokyo'),
    ]
    for row in defaults:
        c.execute('INSERT OR IGNORE INTO ranking_sources(name,category,query) SELECT ?,?,? WHERE NOT EXISTS(SELECT 1 FROM ranking_sources WHERE name=?)', (*row, row[0]))

    # Import old V1 experience table (different name, so it can coexist).
    migrated = c.execute("SELECT value FROM meta WHERE key='v1_migrated'").fetchone()
    if not migrated:
        if _table_exists(c, 'experience'):
            for r in c.execute('SELECT kind,title,org,start,end,details,tags,lang FROM experience').fetchall():
                c.execute('INSERT INTO experiences(kind,title,org,start,end,details,tags,lang,source) VALUES(?,?,?,?,?,?,?,?,?)', (*tuple(r), 'v1'))

        legacy_companies={}
        legacy_company_tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'companies_v1%'").fetchall()]
        for t in legacy_company_tables:
            cols=_columns(c,t)
            if {'name','source','token','city'}.issubset(cols):
                for r in c.execute(f'SELECT name,source,token,city FROM "{t}"').fetchall():
                    c.execute('INSERT OR IGNORE INTO companies(name,source_type,board_token,city) VALUES(?,?,?,?)', tuple(r))
        for r in c.execute('SELECT id,name FROM companies').fetchall(): legacy_companies[r['name']]=r['id']

        legacy_job_tables=[r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'jobs_v1%'").fetchall()]
        for t in legacy_job_tables:
            cols=_columns(c,t)
            if {'company','title','city','url','jd','source','created'}.issubset(cols):
                for r in c.execute(f'SELECT company,title,city,url,jd,source,created FROM "{t}"').fetchall():
                    vals=tuple(r)
                    c.execute('INSERT OR IGNORE INTO jobs(company_id,company,title,city,url,jd,source,created) VALUES(?,?,?,?,?,?,?,?)', (legacy_companies.get(vals[0]),)+vals)
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('v1_migrated',?)", (datetime.now().isoformat(timespec='seconds'),))
    # Profile hard-gate settings (columns added in place for old DBs).
    # japanese_level: generic default 'daily' (see config.example.json).
    # max_required_years: NULL default = no hard experience cap unless the
    # user configures one.
    pcols = _columns(c, 'profile')
    if 'japanese_level' not in pcols:
        c.execute("ALTER TABLE profile ADD COLUMN japanese_level TEXT DEFAULT 'daily'")
    if 'max_required_years' not in pcols:
        c.execute("ALTER TABLE profile ADD COLUMN max_required_years REAL")
    # V4.0.0 hard-gate columns (same in-place ALTER migration pattern, so
    # pre-V4 databases upgrade smoothly and keep all existing data):
    # english_level / chinese_level: NULL = gate OFF until the user sets one.
    # min_salary: JPY integer, NULL/0 = gate OFF.
    # work_style: 'any' (default) / 'onsite' / 'hybrid' / 'remote' /
    # 'hybrid_or_remote'.
    if 'english_level' not in pcols:
        c.execute("ALTER TABLE profile ADD COLUMN english_level TEXT")
    if 'chinese_level' not in pcols:
        c.execute("ALTER TABLE profile ADD COLUMN chinese_level TEXT")
    if 'min_salary' not in pcols:
        c.execute("ALTER TABLE profile ADD COLUMN min_salary INTEGER")
    if 'work_style' not in pcols:
        c.execute("ALTER TABLE profile ADD COLUMN work_style TEXT DEFAULT 'any'")
    c.commit(); c.close()


def seed_preset_companies():
    """Seed the built-in company library on first run.

    The product's main flow is: the user enters a profile and constraints,
    and the system fetches postings from public sources on its own. That only
    works if the company library is not empty out of the box, so we insert
    preset_companies.json (every ATS token verified live; aggregator feeds
    verified live too) with INSERT OR IGNORE. Existing rows — including the
    user's own scores — are never modified, and newly added presets reach
    existing databases on the next start. Trade-off: a preset company the
    user deleted will come back; acceptable for a built-in library.
    """
    c = connect()
    try:
        c.execute('SELECT COUNT(*) FROM companies').fetchone()
    except sqlite3.OperationalError:
        return 0
    path = Path(__file__).with_name('preset_companies.json')
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return 0
    inserted = 0
    for co in data.get('companies', []):
        name = (co.get('name') or '').strip()
        token = (co.get('board_token') or '').strip()
        src = (co.get('source_type') or '').strip()
        if not name or not token or src not in ('Greenhouse', 'Lever', 'Ashby',
                                                'RemoteOK', 'Arbeitnow', 'Jobicy', 'Remotive'):
            continue
        c.execute('''INSERT OR IGNORE INTO companies(name,source_type,board_token,city,career_url,ranking_source,quality_score,growth_score,salary_score,location_score,ai_score)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                  (name, src, token, 'Tokyo', '', 'preset library (API-verified)', 70, 70, 60, 80, 70))
        inserted += c.execute('SELECT changes()').fetchone()[0]
    c.commit()
    return inserted


def get_fetch_state():
    """Checkpoint table for resumable fetching: one row per company.

    A fetch run records started/done/failed per company and commits after
    every company, so an interrupted run (browser closed, app slept, network
    drop) loses at most the one company in flight. The next run skips
    companies still fresh and resumes with the rest.
    """
    try:
        return {r['company_id']: dict(r) for r in rows('SELECT * FROM fetch_state')}
    except Exception:
        return {}


def mark_fetch(company_id, status, fetched=0, kept=0, error=''):
    execute('''INSERT INTO fetch_state(company_id,status,fetched,kept,error,updated_at)
               VALUES(?,?,?,?,?,datetime('now'))
               ON CONFLICT(company_id) DO UPDATE SET status=excluded.status,fetched=excluded.fetched,kept=excluded.kept,error=excluded.error,updated_at=excluded.updated_at''',
            (company_id, status, fetched, kept, error))


def fetch_is_fresh(state_row, max_age_hours=6):
    if not state_row or state_row.get('status') != 'done':
        return False
    try:
        t = datetime.fromisoformat(state_row.get('updated_at') or '')
    except ValueError:
        return False
    return (datetime.utcnow() - t).total_seconds() < max_age_hours * 3600


def rows(sql, params=()):
    c = connect(); out = c.execute(sql, params).fetchall(); c.close(); return out


def execute(sql, params=()):
    c = connect(); cur = c.execute(sql, params); c.commit(); last = cur.lastrowid; c.close(); return last


def executemany(sql, seq):
    c = connect(); c.executemany(sql, seq); c.commit(); c.close()


def get_profile():
    r = rows('SELECT * FROM profile WHERE id=1')
    d = dict(r[0]) if r else {}
    # Hard-gate inputs used by matching.hard_gate. japanese_level falls back
    # to the generic 'daily' default; max_required_years stays None (= no
    # hard cap) unless the user configured one. V4: english_level /
    # chinese_level stay None/'' (= that language gate is OFF) until set;
    # min_salary stays None (= salary gate OFF); work_style defaults 'any'.
    if not d.get('japanese_level'):
        d['japanese_level'] = 'daily'
    d.setdefault('english_level', None)
    d.setdefault('chinese_level', None)
    d.setdefault('min_salary', None)
    if not d.get('work_style'):
        d['work_style'] = 'any'
    return d


def save_profile(data):
    current = get_profile()
    japanese_level = data.get('japanese_level', current.get('japanese_level') or 'daily')
    max_years = data.get('max_required_years', current.get('max_required_years'))
    english_level = data.get('english_level', current.get('english_level'))
    chinese_level = data.get('chinese_level', current.get('chinese_level'))
    min_salary = data.get('min_salary', current.get('min_salary'))
    if min_salary not in (None, ''):
        try:
            min_salary = int(float(min_salary))
        except (TypeError, ValueError):
            min_salary = None
    else:
        min_salary = None
    work_style = data.get('work_style', current.get('work_style') or 'any') or 'any'
    execute('''UPDATE profile SET display_name=?,email=?,phone=?,target_city=?,relevant_years=?,preferred_language=?,target_roles=?,japanese_level=?,max_required_years=?,english_level=?,chinese_level=?,min_salary=?,work_style=?,updated_at=datetime('now') WHERE id=1''',
            (data.get('display_name',''), data.get('email',''), data.get('phone',''), data.get('target_city',''), float(data.get('relevant_years',0) or 0), data.get('preferred_language',''), data.get('target_roles',''), japanese_level, max_years, english_level or None, chinese_level or None, min_salary, work_style))


def get_user_rules(only_enabled=False):
    """Keyword rules for the matching engine (V4 rule builder).

    Returns a list of plain dicts the caller injects into the profile as
    profile['_user_rules']; the engine itself never reads this table.
    """
    try:
        rs = rows('SELECT * FROM user_rules ORDER BY id')
    except Exception:
        return []
    out = []
    for r in rs:
        d = dict(r)
        if only_enabled and not d.get('enabled', 1):
            continue
        out.append({'pattern': d.get('pattern', ''), 'action': d.get('action', 'reject'),
                    'enabled': bool(d.get('enabled', 1)), 'note': d.get('note', ''),
                    'id': d.get('id')})
    return out


def add_user_rule(pattern, action, note=''):
    return execute('INSERT INTO user_rules(pattern,action,note) VALUES(?,?,?)',
                   (pattern, action, note))


def delete_user_rule(rule_id):
    execute('DELETE FROM user_rules WHERE id=?', (int(rule_id),))


def set_user_rule_enabled(rule_id, enabled):
    execute('UPDATE user_rules SET enabled=? WHERE id=?',
            (1 if enabled else 0, int(rule_id)))


def upsert_match(job_id, result):
    execute('''INSERT INTO job_matches(job_id,grade,match_score,company_score,matched_json,missing_json,reasons_json,career_value_json,analyzed_at)
               VALUES(?,?,?,?,?,?,?,?,datetime('now'))
               ON CONFLICT(job_id) DO UPDATE SET grade=excluded.grade,match_score=excluded.match_score,company_score=excluded.company_score,matched_json=excluded.matched_json,missing_json=excluded.missing_json,reasons_json=excluded.reasons_json,career_value_json=excluded.career_value_json,analyzed_at=excluded.analyzed_at''',
            (job_id, result['grade'], result['match_score'], result['company_score'], json.dumps(result['matched'], ensure_ascii=False), json.dumps(result['missing'], ensure_ascii=False), json.dumps(result['reasons'], ensure_ascii=False), json.dumps(result['career_value'], ensure_ascii=False)))


def add_or_get_application(job_id, platform=''):
    execute('INSERT OR IGNORE INTO applications(job_id,platform) VALUES(?,?)', (job_id, platform))
    r = rows('SELECT * FROM applications WHERE job_id=?', (job_id,))
    return dict(r[0]) if r else {}
