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
        r'(\d+)\s*(?:\+|年以上|年及以上|年经验|years?\b)',
        r'(?:at least|minimum|至少|不少于)\s*(\d+)\s*(?:years?|年)',
        r'(\d+)\s*年(?:以上)?の(?:実務)?経験',
    ]
    nums=[]
    for p in patterns:
        nums += [int(x) for x in re.findall(p,t,re.I)]
    return max(nums) if nums else None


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


def analyze_job(job, experiences, profile, company=None, target_skills=None):
    text=(job.get('title','')+'\n'+job.get('jd','')).lower()
    target_skills=target_skills or DEFAULT_SKILLS
    known={t.lower():t for e in experiences for t in split_tags(e.get('tags',''))}
    mentioned=[]
    for s in target_skills:
        if s.lower() in text:
            mentioned.append(s)
    # Add explicit known tags that occur in JD even if not in default list.
    for low,original in known.items():
        if low in text and original not in mentioned:
            mentioned.append(original)
    matched=[s for s in mentioned if s.lower() in known]
    missing=[s for s in mentioned if s.lower() not in known]

    required=extract_year_requirement(job.get('jd',''))
    own=float(profile.get('relevant_years') or 0)
    loc=(job.get('city') or '').lower()
    target_city=(profile.get('target_city') or '').lower()
    remote=any(x in loc or x in text for x in ['remote','リモート','在宅','hybrid','ハイブリッド'])
    location_ok=(not target_city) or (target_city in loc) or remote

    skill_ratio=(len(matched)/len(mentioned)) if mentioned else 0.55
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
