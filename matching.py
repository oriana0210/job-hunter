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
# ---------------------------------------------------------------------------

# (pattern, required_level_label). Patterns are matched case-insensitively
# against title + JD + structured work_language text.
JAPANESE_GATE_PATTERNS = [
    (r'(?:jlpt|日本語能力試験)\s*[- ]?n1\b', 'JLPT N1'),
    (r'(?:jlpt|日本語能力試験)\s*[- ]?n2\b', 'JLPT N2'),
    (r'日本語能力試験', '日本語能力試験 N1/N2'),
    (r'japanese\s+(?:native|ネイティブ)', 'Japanese native'),
    (r'native[- ]level\s+japanese', 'native-level Japanese'),
    (r'ネイティブレベル', '日本語ネイティブレベル'),
    (r'日本語ネイティブ', '日本語ネイティブ'),
    (r'fluent\s+(?:in\s+)?japanese', 'fluent Japanese'),
    (r'japanese\s+(?:fluency|fluent)', 'fluent Japanese'),
    (r'business[- ]level\s+japanese', 'business-level Japanese'),
    (r'ビジネスレベル', '日本語ビジネスレベル'),
    (r'日本語[^。\n]{0,12}(?:必須|堪能)', '日本語必須/堪能'),
    (r'(?:japanese|日本語)[^\n]{0,30}(?:n1|n2)\s*(?:required|必須|以上)', 'JLPT N1/N2 required'),
]

# Structured work_language values (jobs.work_language) that imply a hard gate.
JAPANESE_GATE_VALUES = {
    'n1': 'JLPT N1', 'n2': 'JLPT N2', 'jlpt n1': 'JLPT N1', 'jlpt n2': 'JLPT N2',
    'business': 'business-level Japanese', 'fluent': 'fluent Japanese',
    'native': 'Japanese native', 'ビジネス': '日本語ビジネスレベル',
    '必須': '日本語必須',
}

# profile japanese_level values that PASS the gate (i.e. are at/above the bar).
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


def _japanese_gate_hit(job):
    """Return the matched requirement label, or None."""
    wl = str(job.get('work_language') or '').strip().lower()
    if wl in JAPANESE_GATE_VALUES:
        return JAPANESE_GATE_VALUES[wl]
    text = (job.get('title', '') + '\n' + job.get('jd', '') + '\n' + (job.get('work_language') or '')).lower()
    for pat, label in JAPANESE_GATE_PATTERNS:
        if re.search(pat, text, re.I):
            return label
    return None


_LEVEL_LABELS = {
    'none': '无日语基础', 'daily': '日常会话', 'conversational': '日常会话',
    'business': '商务水平', 'n2': 'JLPT N2', 'n1': 'JLPT N1', 'native': '母语水平',
}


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
    - japanese_level: the user's own level; gate fires when a posting
      requires more than that. Falls back to 'daily' when unset.
    - max_required_years: hard experience cap; the experience gate only
      applies when the user has set this (null/absent = no hard cap).
    """
    profile = profile or {}
    reasons = []

    level = str(profile.get('japanese_level') or 'daily').strip().lower()
    if level not in JAPANESE_PASS_LEVELS:
        hit = _japanese_gate_hit(job)
        if hit:
            label = _LEVEL_LABELS.get(level, level)
            reasons.append(f'硬门槛：日语要求 {hit}，当前水平为{label}')

    max_years = _configured_max_years(profile)
    if max_years is None:
        return reasons
    candidates = []
    structured = job.get('min_years')
    if structured is not None:
        try:
            candidates.append(float(structured))
        except (TypeError, ValueError):
            pass
    text_years = _gate_year_requirement(job.get('jd', ''))
    if text_years is not None:
        candidates.append(float(text_years))
    if candidates:
        required = max(candidates)
        if required > max_years:
            reasons.append(f'硬门槛：经验要求 {required:g} 年 > 上限 {max_years:g} 年')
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

    hard_missing=len(missing)>=4 and skill_ratio<0.45
    if match_score>=78 and (required is None or years_gap<=0.5) and len(missing)<=2: grade='A'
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
