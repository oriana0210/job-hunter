import math
import re
from collections import Counter

ROLE_GROUPS = {
    'AI / LLM': ['ai engineer','llm','rag','agent','machine learning','genai','generative ai','ai application'],
    'Solution / FDE': ['solution engineer','solutions engineer','forward deployed','fde','customer engineer','implementation engineer','technical consultant','ai consultant','solutions architect'],
    'Data': ['data engineer','analytics engineer','snowflake','data platform','etl','elt'],
    'Backend': ['backend','back-end','server-side','java engineer','python engineer'],
    'Cloud': ['cloud engineer','cloud solution','cloud architect','devops','platform engineer'],
    'PM / Product': ['technical pm','technical program','product manager','ai product'],
    'Governance': ['ai governance','data governance','ai compliance','privacy engineer']
}

DEFAULT_SKILLS = [
    'Python','Java','SQL','Snowflake','Oracle','FastAPI','RAG','Agent','LLM','Prompt','AWS','Azure','GCP','Docker','Kubernetes','Terraform','Git','API','ETL','Data Migration','LangChain','LangGraph'
]


def extract_year_requirement(text):
    t = text or ''
    patterns = [
        # '+' only counts with a time unit, so '5+ openings' (headcount) is ignored.
        r'(\d+)\s*\+\s*(?:years?|年)',
        r'(\d+)\s*(?:年以上|年及以上|年经验|years?\b)',
        r'(?:at least|minimum|至少|不少于)\s*(\d+)\s*(?:years?|年)',
        r'(\d+)\s*年(?:以上)?の(?:実務)?経験',
    ]
    nums=[]
    for p in patterns:
        nums += [int(x) for x in re.findall(p,t,re.I)]
    return max(nums) if nums else None



# ---------------------------------------------------------------------------
# Hard gates: profile/config-driven, evaluated BEFORE scoring.
# A job that fails a hard gate is graded 'X' and never reaches soft scoring.
# All thresholds come from the caller's profile/config — nothing here is
# tied to a specific person. Generic defaults: japanese_level falls back to
# 'daily' (documented in config.example.json); the experience gate is OFF
# unless the user sets max_required_years.
#
# V4.0.0: the language gate is generalised to Japanese / English / Chinese,
# plus new salary and work-style gates and user keyword rules. Level model
# (one shared rank scale for all three languages):
#     none(0) < daily / conversational(1) < business(2) < fluent(3)
#         < native / bilingual(4)
# Japanese mapping onto that scale: JLPT N2 ~= business (rank 2, "business
# or above"), JLPT N1 ~= fluent (rank 3). A posting is hard-rejected only
# when its required rank is STRICTLY higher than the user's own rank.
# English/Chinese gates are OFF unless the user sets english_level /
# chinese_level; the Japanese gate keeps its legacy 'daily' fallback.
# ---------------------------------------------------------------------------

LEVEL_RANK = {
    'none': 0, 'daily': 1, 'conversational': 1,
    'business': 2, 'n2': 2,
    'fluent': 3, 'n1': 3,
    'native': 4, 'bilingual': 4,
}

# (pattern, required_level_label, required_rank). Patterns are matched
# case-insensitively against title + JD + structured work_language text.
# Higher-rank patterns come first so the strongest requirement wins.
JAPANESE_GATE_PATTERNS = [
    # Note: (?![0-9a-z]) instead of \b — \b does not fire before CJK
    # characters (they are word characters in Python re), so the V3
    # '\b' form silently missed '日本語能力試験N1必須'.
    (r'(?:jlpt|日本語能力試験)\s*[- ]?n1(?![0-9a-z])', 'JLPT N1', 3),
    (r'japanese\s+(?:native|ネイティブ)', 'Japanese native', 4),
    (r'native[- ]level\s+japanese', 'native-level Japanese', 4),
    (r'ネイティブレベル', '日本語ネイティブレベル', 4),
    (r'日本語ネイティブ', '日本語ネイティブ', 4),
    (r'fluent\s+(?:in\s+)?japanese', 'fluent Japanese', 3),
    (r'japanese\s+(?:fluency|fluent)', 'fluent Japanese', 3),
    (r'(?:jlpt|日本語能力試験)\s*[- ]?n2(?![0-9a-z])', 'JLPT N2', 2),
    (r'日本語能力試験', '日本語能力試験 N1/N2', 2),
    (r'business[- ]level\s+japanese', 'business-level Japanese', 2),
    (r'ビジネスレベル', '日本語ビジネスレベル', 2),
    (r'日本語[^。\n]{0,12}(?:必須|堪能)', '日本語必須/堪能', 2),
    (r'(?:japanese|日本語)[^\n]{0,30}(?:n1|n2)\s*(?:required|必須|以上)', 'JLPT N1/N2 required', 2),
]

ENGLISH_GATE_PATTERNS = [
    (r'native[- ]level\s+english', 'native-level English', 4),
    (r'native\s+english\s+speaker', 'native English speaker', 4),
    (r'english\s+(?:native|ネイティブ)', 'English native', 4),
    (r'英語ネイティブ', '英語ネイティブ', 4),
    (r'ネイティブレベルの英語', 'ネイティブレベルの英語', 4),
    (r'fluent\s+(?:in\s+)?english', 'fluent English', 3),
    (r'english\s+(?:fluency|fluent)', 'fluent English', 3),
    (r'fluency\s+in\s+english', 'fluency in English', 3),
    (r'英語[^。\n]{0,8}堪能', '英語堪能', 3),
    (r'business[- ]level\s+english', 'business-level English', 2),
    (r'business\s+english', 'business English', 2),
    (r'ビジネスレベルの英語', 'ビジネスレベルの英語', 2),
    (r'英語[^。\n]{0,8}(?:ビジネスレベル|業務対応)', '英語ビジネスレベル/業務対応', 2),
    # A bare "English required" states no level: treat it as rank 1
    # (conversational) so only users with no English at all are rejected.
    (r'english\s+(?:is\s+)?required', 'English required', 1),
    (r'english\s+requirement', 'English requirement', 1),
    (r'英語[^。\n]{0,6}必須', '英語必須', 1),
]

CHINESE_GATE_PATTERNS = [
    (r'中文母语', '中文母语', 4),
    (r'汉语母语', '汉语母语', 4),
    (r'华语母语', '华语母语', 4),
    (r'native\s+(?:mandarin|chinese)', 'native Chinese/Mandarin', 4),
    (r'(?:mandarin|chinese)\s+native', 'native Chinese/Mandarin', 4),
    (r'中国語ネイティブ', '中国語ネイティブ', 4),
    (r'流利(?:的)?中文', '流利中文', 3),
    (r'中文流利', '中文流利', 3),
    (r'流利(?:的)?汉语', '流利汉语', 3),
    (r'fluent\s+(?:in\s+)?(?:mandarin|chinese)', 'fluent Chinese/Mandarin', 3),
    (r'(?:mandarin|chinese)\s+(?:fluency|fluent)', 'fluent Chinese/Mandarin', 3),
    (r'商务中文', '商务中文', 2),
    (r'商务汉语', '商务汉语', 2),
    (r'中文[^，,。\n]{0,8}商务', '中文商务水平', 2),
    (r'business[- ]level\s+(?:mandarin|chinese)', 'business-level Chinese/Mandarin', 2),
    (r'中国語[^。\n]{0,8}ビジネス', '中国語ビジネスレベル', 2),
    # Bare "中文必须 / Chinese required": rank 1, same reasoning as English.
    (r'中文必须', '中文必须', 1),
    (r'汉语必须', '汉语必须', 1),
    (r'中文[^，,。\n]{0,6}必须', '中文必须', 1),
    (r'(?:mandarin|chinese)\s+(?:is\s+)?required', 'Chinese/Mandarin required', 1),
    (r'中国語必須', '中国語必須', 1),
]

# Structured work_language values (jobs.work_language) that imply a Japanese
# hard gate: value -> (label, required_rank). Legacy semantics preserved:
# the structured field was always Japanese-specific in V2/V3 data.
JAPANESE_GATE_VALUES = {
    'n1': ('JLPT N1', 3), 'n2': ('JLPT N2', 2),
    'jlpt n1': ('JLPT N1', 3), 'jlpt n2': ('JLPT N2', 2),
    'business': ('business-level Japanese', 2), 'fluent': ('fluent Japanese', 3),
    'native': ('Japanese native', 4), 'ビジネス': ('日本語ビジネスレベル', 2),
    '必須': ('日本語必須', 2),
}

# Backwards-compatible name (V3 semantics): levels that pass ANY Japanese
# gate hit under the old binary model.
JAPANESE_PASS_LEVELS = {'n1', 'n2', 'business', 'fluent', 'native', 'bilingual'}

_NEGATION_BEFORE = ('no ', 'not ', 'without', 'no requirement', '未経験', '不問', '不要求', '不要', '不限')


def _gate_year_requirement(text):
    """extract_year_requirement variant for the hard gate: ignores year
    mentions inside a negation context (e.g. 'no 5+ years required')."""
    t = text or ''
    nums = []
    patterns = [
        # '+' only counts with a time unit, so '5+ openings' (headcount) is ignored.
        r'(\d+)\s*\+\s*(?:years?|年)',
        r'(\d+)\s*(?:年以上|年及以上|年经验|years?\b)',
        r'(?:at least|minimum|至少|不少于)\s*(\d+)\s*(?:years?|年)',
        r'(\d+)\s*年(?:以上)?の(?:実務)?経験',
    ]
    for p in patterns:
        for m in re.finditer(p, t, re.I):
            before = t[max(0, m.start() - 30):m.start()].lower()
            if any(neg in before for neg in _NEGATION_BEFORE):
                continue
            nums.append(int(m.group(1)))
    return max(nums) if nums else None


def _language_gate_hit(job, patterns, structured_values=None):
    """Return (requirement_label, required_rank) or None.

    `structured_values` (Japanese only) maps a structured work_language
    value to (label, rank) and is checked before the free-text patterns,
    preserving the V2/V3 behaviour for the Japanese gate.
    """
    if structured_values:
        wl = str(job.get('work_language') or '').strip().lower()
        if wl in structured_values:
            return structured_values[wl]
    text = (job.get('title', '') + '\n' + job.get('jd', '') + '\n' + (job.get('work_language') or '')).lower()
    for pat, label, rank in patterns:
        if re.search(pat, text, re.I):
            return label, rank
    return None


def _japanese_gate_hit(job):
    """Backwards-compatible wrapper: (label, rank) or None."""
    return _language_gate_hit(job, JAPANESE_GATE_PATTERNS, JAPANESE_GATE_VALUES)


_LEVEL_LABELS = {
    'none': '无基础', 'daily': '日常会话', 'conversational': '日常会话',
    'business': '商务水平', 'fluent': '流利', 'n2': 'JLPT N2', 'n1': 'JLPT N1',
    'native': '母语水平', 'bilingual': '双语水平',
}

# (profile key, display name, pattern table, structured values, fallback
# level when the profile key is absent). A fallback of None means the gate
# is OFF until the user explicitly sets a level (English / Chinese in V4).
_LANGUAGE_GATES = (
    ('japanese_level', '日语', JAPANESE_GATE_PATTERNS, JAPANESE_GATE_VALUES, 'daily'),
    ('english_level', '英语', ENGLISH_GATE_PATTERNS, None, None),
    ('chinese_level', '中文', CHINESE_GATE_PATTERNS, None, None),
)


def _configured_min_salary(profile):
    """Minimum acceptable salary in JPY: None (gate OFF) unless the user
    configured a positive amount. Stored as a JPY integer; the UI collects
    it in 万円 and converts before saving."""
    raw = (profile or {}).get('min_salary')
    if raw is None or raw == '':
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    return val if val > 0 else None


def _salary_upper_jpy(job):
    """Best-effort UPPER bound of a posting's salary, in JPY, or None.

    Conservative by design: only a clearly parseable figure counts.
    - Ranges in 万円 (年収400万円〜500万円) -> the range top.
    - A single 万円 figure -> that figure (月給/月収 figures are
      annualised x12). A figure followed by 以上 ("at least") has no
      upper bound and is ignored.
    - JPY/¥ ranges, including the 'JPY 5.0M - 7.0M' style -> the top.
    Anything else returns None (unknown), and unknown NEVER rejects.
    """
    text = job.get('salary_text') or job.get('jd') or ''
    if not text:
        return None
    t = str(text).replace(',', '').replace('，', '')
    uppers = []
    for m in re.finditer(r'(\d+(?:\.\d+)?)\s*万(?:円)?\s*[~～〜\-–—]\s*(\d+(?:\.\d+)?)\s*万(?:円)?', t):
        uppers.append(float(m.group(2)) * 10000)
    for m in re.finditer(r'(?:¥|￥|jpy)\s*(\d+(?:\.\d+)?)\s*(m|million)?\s*[-–—~～〜]\s*(?:¥|￥|jpy)?\s*(\d+(?:\.\d+)?)\s*(m|million)?', t, re.I):
        hi = float(m.group(3))
        if m.group(4) or m.group(2):
            hi *= 1000000
        uppers.append(hi)
    if uppers:
        return max(uppers)
    monthly = ('月給' in t) or ('月収' in t)
    singles = []
    for m in re.finditer(r'(\d+(?:\.\d+)?)\s*万円', t):
        tail = t[m.end():m.end() + 2]
        if tail.startswith('以上'):
            continue  # "600万円以上" is a floor, not an upper bound.
        singles.append(float(m.group(1)) * 10000 * (12 if monthly else 1))
    return max(singles) if singles else None


# Explicit on-site-only signals (negation-aware, reusing the V3.0.1 idea:
# these phrases DENY remote work, so they must not count as remote).
_ONSITE_ONLY_PATTERNS = [
    r'フル出社', r'出社必須', r'常駐必須',
    r'(リモート|在宅)(勤務)?(不可|なし|対象外|対応不可)',
    r'(no|not|non|never|without)[^.。\n]{0,25}remote',
    r'remote[^.。\n]{0,20}(?:not|unavailable|isn\'t|不可|なし|対象外|対応不可)',
    r'on[- ]?site\s+only', r'100\s*%\s*(?:on[- ]?site|出社)',
]


def _is_explicit_onsite(text):
    return any(re.search(p, text or '', re.I) for p in _ONSITE_ONLY_PATTERNS)


_WORK_STYLE_LABELS = {
    'hybrid': 'Hybrid（混合办公）', 'remote': '全远程',
    'hybrid_or_remote': 'Hybrid 或全远程', 'onsite': '现场办公', 'any': '不限',
}


def _enabled_user_rules(profile):
    """Normalised enabled keyword rules from profile['_user_rules'].

    Rules are injected by the caller (app.py / screen.py) from the DB or
    config.json so this engine stays a pure function and never reads a DB.
    Each rule: {'pattern': str, 'action': 'reject'|'downscore',
    'enabled': truthy (default True), 'note': str}.
    """
    out = []
    for r in (profile or {}).get('_user_rules') or []:
        if not isinstance(r, dict):
            continue
        pat = str(r.get('pattern') or '').strip()
        action = str(r.get('action') or '').strip().lower()
        if not pat or action not in ('reject', 'downscore'):
            continue
        enabled = r.get('enabled', True)
        if enabled in (False, 0, '0', 'false', 'False'):
            continue
        out.append({'pattern': pat, 'action': action, 'note': str(r.get('note') or '')})
    return out


def _rule_text(job):
    """Text a keyword rule matches against: title + JD + company."""
    return ((job.get('title', '') or '') + '\n' + (job.get('jd', '') or '')
            + '\n' + (job.get('company', '') or '')).lower()


def _configured_max_years(profile):
    """Experience hard cap: None (gate OFF) unless the user configured one."""
    raw = profile.get('max_required_years')
    if raw is None or raw == '':
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def hard_gate(job, profile):
    """Return a list of hard-reject reasons (empty list = passes).

    Thresholds come from `profile` (DB profile row or config.json):
    - japanese_level / english_level / chinese_level: the user's own
      level per language; a gate fires when a posting requires a strictly
      higher rank (see LEVEL_RANK). Japanese falls back to 'daily' when
      unset (legacy); English/Chinese gates are OFF until set (V4).
    - max_required_years: hard experience cap; only applies when the
      user has set this (null/absent = no hard cap).
    - min_salary (JPY): rejects ONLY when the posting's salary upper
      bound parses clearly AND is below the minimum. Unknown salary
      never rejects.
    - work_style: 'hybrid' / 'remote' / 'hybrid_or_remote' rejects
      postings that explicitly state on-site only (フル出社 etc.).
    - _user_rules with action 'reject': keyword hit in title+JD+company.
    """
    profile = profile or {}
    reasons = []

    for key, lang_name, patterns, structured, fallback in _LANGUAGE_GATES:
        raw = profile.get(key)
        level = str(raw if raw not in (None, '') else (fallback or '')).strip().lower()
        if not level:
            continue  # gate not configured for this language
        user_rank = LEVEL_RANK.get(level)
        if user_rank is None:
            continue  # unknown level string: do not guess, gate stays off
        hit = _language_gate_hit(job, patterns, structured)
        if hit and hit[1] > user_rank:
            label = _LEVEL_LABELS.get(level, level)
            reasons.append(f'硬门槛：{lang_name}要求 {hit[0]}，当前水平为{label}')

    max_years = _configured_max_years(profile)
    if max_years is not None:
        candidates = []
        structured_years = job.get('min_years')
        if structured_years is not None:
            try:
                candidates.append(float(structured_years))
            except (TypeError, ValueError):
                pass
        text_years = _gate_year_requirement(job.get('jd', ''))
        if text_years is not None:
            candidates.append(float(text_years))
        if candidates:
            required = max(candidates)
            if required > max_years:
                reasons.append(f'硬门槛：经验要求 {required:g} 年 > 上限 {max_years:g} 年')

    min_salary = _configured_min_salary(profile)
    if min_salary is not None:
        upper = _salary_upper_jpy(job)
        if upper is not None and upper < min_salary:
            reasons.append(f'硬门槛：薪资上限约 {upper / 10000:g} 万円 < 最低薪资 {min_salary / 10000:g} 万円')

    style = str(profile.get('work_style') or 'any').strip().lower()
    if style in ('hybrid', 'remote', 'hybrid_or_remote'):
        full_text = (job.get('title', '') or '') + '\n' + (job.get('jd', '') or '')
        if _is_explicit_onsite(full_text):
            reasons.append(f'硬门槛：工作方式为全现场（フル出社/出社必須等），当前设置为{_WORK_STYLE_LABELS.get(style, style)}')

    rule_text = _rule_text(job)
    for rule in _enabled_user_rules(profile):
        if rule['action'] == 'reject' and rule['pattern'].lower() in rule_text:
            reasons.append(f"硬门槛：命中用户关键词排除规则「{rule['pattern']}」")
    return reasons


# ---------------------------------------------------------------------------
# V2.1 fuzzy skill matching: exact -> synonym -> fuzzy (rapidfuzz / difflib).
# ---------------------------------------------------------------------------

SYNONYMS = {
    'postgresql': 'postgres', 'postgres': 'postgresql',
    'k8s': 'kubernetes', 'kubernetes': 'k8s',
    'js': 'javascript', 'javascript': 'js',
    'ts': 'typescript', 'typescript': 'ts',
    'golang': 'go',
    'spring boot': 'spring', 'spring': 'spring boot',
    '大規模言語モデル': 'llm', 'llm': '大規模言語モデル',
    '生成ai': 'generative ai', 'generative ai': '生成ai',
    '機械学習': 'machine learning', 'machine learning': '機械学習',
    'データ移行': 'data migration', 'data migration': 'データ移行',
    '自然言語処理': 'nlp', 'nlp': '自然言語処理',
    'ci/cd': 'cicd',
    'amazon web services': 'aws', 'aws': 'amazon web services',
    'google cloud': 'gcp', 'gcp': 'google cloud',
    'ms sql': 'sql server', 'sql server': 'ms sql',
}

try:
    from rapidfuzz import fuzz as _rf_fuzz
except Exception:
    _rf_fuzz = None

import difflib


def _fuzzy_skill_in_text(skill_low, text_low, jd_words):
    if _rf_fuzz is not None:
        return _rf_fuzz.token_set_ratio(skill_low, text_low) >= 85
    if not jd_words:
        return False
    best = 0.0
    for w in jd_words:
        if abs(len(w) - len(skill_low)) > 4:
            continue
        r = difflib.SequenceMatcher(None, skill_low, w).ratio()
        if r > best:
            best = r
    return best >= 0.85


def split_tags(s):

    return [x.strip() for x in re.split(r'[,，、;/\n]+', s or '') if x.strip()]


def infer_role_group(title, jd=''):
    text=(title+' '+jd).lower()
    scores={g:sum(1 for k in keys if k in text) for g,keys in ROLE_GROUPS.items()}
    best=max(scores, key=scores.get)
    return best if scores[best] else 'Other'


def company_score(company):
    if not company:
        return 50.0
    vals=[company.get('quality_score',50),company.get('growth_score',50),company.get('salary_score',50),company.get('location_score',50),company.get('ai_score',50)]
    weights=[0.30,0.25,0.20,0.15,0.10]
    return round(sum(float(v or 50)*w for v,w in zip(vals,weights)),1)


REMOTE_WORDS = ['remote', 'リモート', '在宅', 'hybrid', 'ハイブリッド']
_REMOTE_NEG_PATTERNS = [
    r'(no|not|non|never|without)[^.。\n]{0,25}(remote|リモート|在宅|hybrid)',
    r'(remote|リモート|在宅|hybrid)[^.。\n]{0,20}(not|no longer|unavailable|isn\'t|不可|なし|対象外|対応不可)',
    r'(リモート|在宅)(勤務)?(不可|なし|対象外|対応不可)',
    r'フル出社|出社必須|常駐必須',
]


def _detect_remote(text, loc=''):
    """Negation-aware remote detection (V3.0.1 fix).

    The location field is authoritative: if it says Remote, trust it.
    In free JD text, a remote keyword inside a negation window
    ("no remote option", "リモート不可", "フル出社") must not count.
    """
    if any(w in (loc or '') for w in REMOTE_WORDS):
        return True
    cleaned = text or ''
    for p in _REMOTE_NEG_PATTERNS:
        cleaned = re.sub(p, ' ', cleaned, flags=re.I)
    return any(w in cleaned for w in REMOTE_WORDS)


def analyze_job(job, experiences, profile, company=None, target_skills=None):
    # V2.1: hard gates first. A hard reject short-circuits all soft scoring.
    gate_reasons = hard_gate(job, profile)
    if gate_reasons:
        return {
            'grade': 'X',
            'match_score': 0,
            'company_score': company_score(company),
            'matched': [],
            'missing': [],
            'fuzzy_matched': [],
            'reasons': gate_reasons,
            'career_value': [],
            'role_group': infer_role_group(job.get('title', ''), job.get('jd', '')),
            'required_years': extract_year_requirement(job.get('jd', '')),
            'location_ok': False,
            'hard_reject': True,
            'reject_reasons': gate_reasons,
        }
    text=(job.get('title','')+'\n'+job.get('jd',''))[:20000].lower()
    target_skills=target_skills or DEFAULT_SKILLS
    known={t.lower():t for e in experiences for t in split_tags(e.get('tags',''))}
    jd_words=None
    mentioned=[]
    fuzzy_mentioned=[]
    def _detect(skill):
        low=skill.lower()
        if low in text:
            return 'exact'
        syn=SYNONYMS.get(low)
        if syn and syn in text:
            return 'exact'
        nonlocal jd_words
        if jd_words is None:
            jd_words=re.findall(r'[a-z0-9+#.\-]{2,}', text)
        if _fuzzy_skill_in_text(low, text, jd_words):
            return 'fuzzy'
        return None
    for s in target_skills:
        d=_detect(s)
        if d=='exact': mentioned.append(s)
        elif d=='fuzzy': fuzzy_mentioned.append(s)
    # Add explicit known tags that occur in JD even if not in default list.
    for low,original in known.items():
        if low in text and original not in mentioned and original not in fuzzy_mentioned:
            mentioned.append(original)
    mentioned_all=mentioned+fuzzy_mentioned
    matched=[s for s in mentioned_all if s.lower() in known or (SYNONYMS.get(s.lower()) in known)]
    missing=[s for s in mentioned_all if s not in matched]
    fuzzy_matched=[s for s in fuzzy_mentioned if s in matched]

    required=extract_year_requirement(job.get('jd',''))
    own=float(profile.get('relevant_years') or 0)
    loc=(job.get('city') or '').lower()
    target_city=(profile.get('target_city') or '').lower()
    remote=_detect_remote(text, loc)
    location_ok=(not target_city) or (target_city in loc) or remote

    skill_ratio=(len(matched)/len(mentioned_all)) if mentioned_all else 0.55
    years_score=1.0
    years_gap=0
    if required is not None:
        years_gap=max(0, required-own)
        if required <= own: years_score=1.0
        elif required <= 1: years_score=0.95
        elif years_gap <= 1.5: years_score=0.78
        elif years_gap <= 4 and skill_ratio>=0.60: years_score=0.62
        else: years_score=0.32
    loc_score=1.0 if location_ok else 0.45
    role_group=infer_role_group(job.get('title',''), job.get('jd',''))
    strategic_bonus=1.0 if role_group in ['AI / LLM','Solution / FDE','Data','Cloud','PM / Product','Governance'] else 0.65

    match_score=round(100*(0.50*skill_ratio+0.25*years_score+0.15*loc_score+0.10*strategic_bonus),1)

    # V4 soft penalties, applied BEFORE grading so the grade follows the
    # penalised score: keyword 'downscore' rules (-20 each) and the
    # work-style preference when a posting never mentions remote/hybrid
    # (-10; explicit on-site-only postings were already hard-rejected).
    penalty = 0
    penalty_reasons = []
    rule_text = _rule_text(job)
    for rule in _enabled_user_rules(profile):
        if rule['action'] == 'downscore' and rule['pattern'].lower() in rule_text:
            penalty += 20
            penalty_reasons.append(f"用户规则降分：命中关键词「{rule['pattern']}」-20 分")
    style = str(profile.get('work_style') or 'any').strip().lower()
    if style in ('hybrid', 'remote', 'hybrid_or_remote') and not remote:
        penalty += 10
        penalty_reasons.append(f'工作方式未明确 Remote/Hybrid，按用户偏好（{_WORK_STYLE_LABELS.get(style, style)}）降分 -10 分')
    if penalty:
        match_score = max(0.0, round(match_score - penalty, 1))

    hard_missing=len(missing)>=4 and skill_ratio<0.45
    if penalty:
        # Re-grade strictly from the penalised score (the un-penalised
        # skill-ratio shortcut to B must not undo a user's downscore).
        if match_score>=78 and (required is None or years_gap<=0.5) and len(missing)<=2: grade='A'
        elif match_score>=62: grade='B'
        elif match_score>=45 and not hard_missing: grade='C'
        else: grade='D'
    elif match_score>=78 and (required is None or years_gap<=0.5) and len(missing)<=2: grade='A'
    elif match_score>=62 or (skill_ratio>=0.60 and (required is None or required<=5)): grade='B'
    elif match_score>=45 and not hard_missing: grade='C'
    else: grade='D'

    reasons=[]
    if matched: reasons.append('已匹配：'+', '.join(matched[:8]))
    if fuzzy_matched: reasons.append('模糊匹配：'+', '.join(fuzzy_matched[:8]))
    if required is None: reasons.append('JD 未明确最低年限')
    elif required<=own: reasons.append(f'年限要求约 {required} 年，当前设置 {own:g} 年')
    elif required<=3: reasons.append(f'年限要求约 {required} 年，可作为争取项')
    elif required<=5 and skill_ratio>=0.60: reasons.append(f'年限要求约 {required} 年，但技能匹配较高，保留展示')
    else: reasons.append(f'年限缺口明显：JD 约 {required} 年 / 当前 {own:g} 年')
    if missing: reasons.append('待补/核实：'+', '.join(missing[:8]))
    if not location_ok: reasons.append('地点不是目标城市，且未识别到 Remote/Hybrid')
    reasons.extend(penalty_reasons)
    # Salary hint only: an unknown salary never rejects (see hard_gate);
    # surface that fact so the user knows the minimum was not checked.
    if _configured_min_salary(profile) is not None and _salary_upper_jpy(job) is None:
        reasons.append('薪资未知，未触发最低薪资硬门槛（仅提示）')

    career_map={
        'AI / LLM':['AI应用','LLM/RAG','工程化'],
        'Solution / FDE':['客户问题解决','PoC','技术架构','商业理解'],
        'Data':['数据工程','数据平台','迁移/ETL'],
        'Backend':['后端工程','API设计','系统能力'],
        'Cloud':['云架构','DevOps','基础设施'],
        'PM / Product':['项目领导','产品判断','跨团队协作'],
        'Governance':['AI治理','数据合规','技术与业务交叉'],
        'Other':['可迁移工程能力']
    }
    return {
        'grade':grade,
        'match_score':match_score,
        'company_score':company_score(company),
        'matched':matched,
        'missing':missing,
        'fuzzy_matched':fuzzy_matched,
        'hard_reject':False,
        'reject_reasons':[],
        'reasons':reasons,
        'career_value':career_map.get(role_group,career_map['Other']),
        'role_group':role_group,
        'required_years':required,
        'location_ok':location_ok,
    }


def rank_experiences(job, experiences):
    text=(job.get('title','')+' '+job.get('jd','')).lower()
    def score(e):
        tags=split_tags(e.get('tags',''))
        s=sum(5 for t in tags if t.lower() in text)
        words=re.findall(r'[a-zA-Z][a-zA-Z0-9+.#-]{2,}', (e.get('title','')+' '+e.get('details','')).lower())
        s += sum(1 for w in set(words) if w in text)
        if e.get('kind') in ('工作经历','项目'): s += 2
        return s
    return sorted(experiences, key=score, reverse=True)


def skill_market_stats(jobs, skills=None):
    skills=skills or DEFAULT_SKILLS
    if not jobs: return []
    counts=Counter()
    for j in jobs:
        t=(j.get('title','')+' '+j.get('jd','')).lower()
        for s in skills:
            if s.lower() in t: counts[s]+=1
    n=len(jobs)
    return [{'skill':s,'count':c,'pct':round(100*c/n,1)} for s,c in counts.most_common()]
