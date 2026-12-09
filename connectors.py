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


def fetch_jobs(source, token):
    if source=='Greenhouse': return fetch_greenhouse(token)
    if source=='Lever': return fetch_lever(token)
    if source=='Ashby': return fetch_ashby(token)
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
