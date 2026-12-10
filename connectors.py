import re
import time
import requests
from bs4 import BeautifulSoup

UA={'User-Agent':'Mozilla/5.0 AIJobHunter/2.0 personal-use'}


def _get(url, **kw):
    """GET with retry: a transient network error must not kill a fetch run.

    3 attempts, backoff 1s then 2s, 20s timeout per attempt. Only the last
    failure is raised, so the caller can mark that one company failed and
    move on to the next.
    """
    last = None
    for attempt in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=20, **kw)
            r.raise_for_status()
            return r
        except Exception as e:
            last = e
            if attempt < 2:
                time.sleep(1 + attempt)
    raise last


def clean_html(x):
    return BeautifulSoup(x or '','html.parser').get_text(' ',strip=True)


def fetch_greenhouse(token):
    r=_get(f'https://boards-api.greenhouse.io/v1/boards/{token}/jobs',params={'content':'true'})
    out=[]
    for j in r.json().get('jobs',[]):
        out.append({'title':j.get('title',''),'city':(j.get('location') or {}).get('name',''),'url':j.get('absolute_url',''),'jd':clean_html(j.get('content','')),'source':'Greenhouse'})
    return out


def fetch_lever(token):
    r=_get(f'https://api.lever.co/v0/postings/{token}',params={'mode':'json'})
    out=[]
    for j in r.json():
        detail=(j.get('descriptionPlain') or '')+' '+ ' '.join(clean_html(i.get('content','')) for i in j.get('lists',[]))
        out.append({'title':j.get('text',''),'city':(j.get('categories') or {}).get('location',''),'url':j.get('hostedUrl',''),'jd':clean_html(detail),'source':'Lever'})
    return out


def fetch_ashby(token):
    r=_get(f'https://api.ashbyhq.com/posting-api/job-board/{token}',params={'includeCompensation':'true'})
    out=[]
    for j in r.json().get('jobs',[]):
        desc=clean_html(j.get('descriptionHtml') or j.get('descriptionPlain') or '')
        comp=j.get('compensation') or {}
        comp_text=comp.get('scrapeableCompensationSalarySummary','') if isinstance(comp,dict) else ''
        out.append({'title':j.get('title',''),'city':j.get('location',''),'url':j.get('jobUrl') or j.get('applyUrl') or '', 'jd':desc,'source':'Ashby','salary_text':comp_text})
    return out


_REGION_KEEP=('japan','apac','asia','worldwide','anywhere','global')
_REGION_BLOCK=('us only','usa only','u.s. only','united states only','europe only','uk only',
               'americas only','latin america','north america','canada only','emea only',
               'south america','africa only')
_REGION_BLOCK_EXACT={'usa','us','united states','europe','uk','united kingdom','canada',
                     'germany','france','spain','netherlands','poland','portugal','ireland',
                     'australia','philippines','india','brazil','mexico','argentina',
                     'colombia','estonia','romania','ukraine','south africa','nigeria','kenya'}


def _region_blocked(loc):
    """True when a posting's location field explicitly restricts hiring to
    regions that exclude a Japan resident (e.g. 'US Only', 'Latin America',
    a single non-Japan country). Empty / Remote / Worldwide / APAC pass;
    the JD-level screening and the user's own check remain the backstop."""
    l=(loc or '').strip().lower()
    if not l: return False
    if any(k in l for k in _REGION_KEEP): return False
    if any(k in l for k in _REGION_BLOCK): return True
    return l in _REGION_BLOCK_EXACT


def fetch_remoteok(token=None):
    r=_get('https://remoteok.com/api')
    out=[]
    for j in r.json():
        if not isinstance(j,dict) or not j.get('position'): continue  # first entry is a legal notice
        if _region_blocked(j.get('location')): continue
        lo,hi=j.get('salary_min') or 0,j.get('salary_max') or 0
        out.append({'company':j.get('company',''),'title':j.get('position',''),
                    'city':j.get('location','') or 'Remote','url':j.get('url',''),
                    'jd':clean_html(j.get('description',''))+' '+' '.join(j.get('tags') or []),
                    'source':'RemoteOK',
                    'salary_text':f'${lo:,}-${hi:,}' if lo and hi else ''})
    return out


def fetch_arbeitnow(token=None, pages=3):
    out=[]; url='https://www.arbeitnow.com/api/job-board-api'
    for _ in range(pages):
        if not url: break
        r=_get(url); d=r.json()
        for j in d.get('data',[]):
            if not j.get('remote'): continue
            if _region_blocked(j.get('location')): continue
            out.append({'company':j.get('company_name',''),'title':j.get('title',''),
                        'city':j.get('location','') or 'Remote','url':j.get('url',''),
                        'jd':clean_html(j.get('description',''))+' '+' '.join(j.get('tags') or []),
                        'source':'Arbeitnow','salary_text':''})
        url=(d.get('links') or {}).get('next')
    return out


def fetch_jobicy(token=None):
    r=_get('https://jobicy.com/api/v2/remote-jobs',params={'count':'50','geo':'apac'})
    out=[]
    for j in r.json().get('jobs',[]):
        geo=(j.get('jobGeo') or '').strip()
        # Jobicy geo is a hiring-eligibility list; keep only lists that
        # actually include Japan/APAC/Asia or are worldwide.
        if geo and not any(k in geo.lower() for k in _REGION_KEEP): continue
        lo,hi=j.get('salaryMin') or 0,j.get('salaryMax') or 0
        cur=j.get('salaryCurrency') or 'USD'
        out.append({'company':j.get('companyName',''),'title':j.get('jobTitle',''),
                    'city':geo or 'Remote','url':j.get('url',''),
                    'jd':clean_html(j.get('jobDescription') or j.get('jobExcerpt') or ''),
                    'source':'Jobicy',
                    'salary_text':f'{cur} {lo:,}-{hi:,}' if lo and hi else ''})
    return out


def fetch_remotive(token=None):
    r=_get('https://remotive.com/api/remote-jobs',params={'limit':'100'})
    out=[]
    for j in r.json().get('jobs',[]):
        if _region_blocked(j.get('candidate_required_location')): continue
        out.append({'company':j.get('company_name',''),'title':j.get('title',''),
                    'city':j.get('candidate_required_location','') or 'Remote','url':j.get('url',''),
                    'jd':clean_html(j.get('description',''))+' '+' '.join(j.get('tags') or []),
                    'source':'Remotive','salary_text':j.get('salary','') or ''})
    return out


AGGREGATOR_SOURCES=('RemoteOK','Arbeitnow','Jobicy','Remotive')
FETCHABLE_SOURCES=('Greenhouse','Lever','Ashby')+AGGREGATOR_SOURCES


def fetch_jobs(source, token):
    if source=='Greenhouse': return fetch_greenhouse(token)
    if source=='Lever': return fetch_lever(token)
    if source=='Ashby': return fetch_ashby(token)
    if source=='RemoteOK': return fetch_remoteok(token)
    if source=='Arbeitnow': return fetch_arbeitnow(token)
    if source=='Jobicy': return fetch_jobicy(token)
    if source=='Remotive': return fetch_remotive(token)
    return []


def location_relevant(text, target='Tokyo'):
    t=(text or '').lower(); target=(target or '').lower()
    # Negation-aware: "no remote option" must not count as remote.
    for p in [r'(no|not|non|never|without)[^.。\n]{0,25}(remote|リモート|在宅|hybrid)',
              r'(remote|リモート|在宅|hybrid)[^.。\n]{0,20}(not|unavailable|不可|なし|対象外)',
              r'(リモート|在宅)(勤務)?(不可|なし|対象外|対応不可)', r'フル出社|出社必須|常駐必須']:
        t=re.sub(p,' ',t,flags=re.I)
    keys=[target,'tokyo','japan','日本','東京','remote','リモート','在宅','apac','asia pacific','hybrid','ハイブリッド']
    return any(k and k in t for k in keys)
