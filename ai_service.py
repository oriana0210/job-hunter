import json
import os
import re


def _client(api_key=None):
    from openai import OpenAI
    return OpenAI(api_key=api_key or os.environ.get('OPENAI_API_KEY'))


def _json_from_text(text):
    text=(text or '').strip()
    text=re.sub(r'^```(?:json)?\s*|\s*```$','',text,flags=re.I|re.S)
    m=re.search(r'(\{.*\}|\[.*\])',text,re.S)
    if not m: raise ValueError('AI 返回内容中没有可解析 JSON')
    return json.loads(m.group(1))


def extract_resume_facts(text, api_key, model):
    prompt='''你是简历事实抽取器。只抽取原文明确存在的信息，绝不补写、推测或夸大。\n返回严格 JSON 数组，每项字段：kind,title,org,start,end,details,tags,lang。\nkind 只能是：工作经历、项目、教育、技能、语言、证书。\ndetails 保留可验证事实，多条用换行。tags 只放原文能支持的技能/领域关键词。没有信息就空字符串。\n简历原文：\n'''+text[:30000]
    r=_client(api_key).responses.create(model=model,input=prompt)
    data=_json_from_text(r.output_text)
    if not isinstance(data,list): raise ValueError('AI 结果不是数组')
    allowed={'工作经历','项目','教育','技能','语言','证书'}
    out=[]
    for x in data:
        if not isinstance(x,dict): continue
        kind=x.get('kind','项目')
        if kind not in allowed: kind='项目'
        if not x.get('title') or not x.get('details'): continue
        out.append({k:str(x.get(k,'')) for k in ['title','org','start','end','details','tags','lang']}|{'kind':kind})
    return out


def tailor_resume(job, selected, language, api_key, model):
    facts=[]
    for e in selected:
        facts.append({'id':e.get('id'),'kind':e.get('kind'),'title':e.get('title'),'org':e.get('org'),'start':e.get('start'),'end':e.get('end'),'details':e.get('details'),'tags':e.get('tags')})
    prompt=f'''你是求职简历编辑器。目标岗位如下。请只基于提供的 FACTS 优化表达，不得创造不存在的技能、数字、职责、结果、语言能力、年限或项目。\n可以重新组织、压缩、强化动作动词、把真实技能与 JD 的相关性写清楚。若某个量化信息不存在，不要自行编数字。\n输出严格 JSON：{{"summary":"2-3句概述","experiences":{{"经历ID":["bullet1","bullet2"]}},"missing_metrics":["建议用户补充的真实数字"]}}。语言必须是 {language}。\nJOB TITLE: {job.get('title','')}\nCOMPANY: {job.get('company','')}\nJD:\n{job.get('jd','')[:12000]}\nFACTS:\n{json.dumps(facts,ensure_ascii=False)[:18000]}'''
    r=_client(api_key).responses.create(model=model,input=prompt)
    data=_json_from_text(r.output_text)
    return {
        'summary':str(data.get('summary','')),
        'experiences':{str(k):v for k,v in (data.get('experiences') or {}).items() if isinstance(v,list)},
        'missing_metrics':[str(x) for x in (data.get('missing_metrics') or [])]
    }


def application_copy(job, selected, language, platform, profile, api_key=None, model=None):
    facts='\n'.join(f"{e.get('title')} | {e.get('org')} | {e.get('details')} | {e.get('tags')}" for e in selected)[:12000]
    if api_key:
        prompt=f'''基于以下真实经历和 JD 生成求职沟通材料。不得编造经历。平台={platform}，语言={language}。\n输出严格 JSON：{{"greeting":"平台打招呼，简洁且具体","subject":"邮件标题","email":"邮件正文"}}。\n候选人：{profile.get('display_name','')}\nJD：{job.get('title')} @ {job.get('company')}\n{job.get('jd','')[:9000]}\n真实经历：\n{facts}'''
        r=_client(api_key).responses.create(model=model,input=prompt)
        data=_json_from_text(r.output_text)
        return {k:str(data.get(k,'')) for k in ['greeting','subject','email']}
    name=profile.get('display_name') or 'Candidate'; role=job.get('title',''); company=job.get('company','')
    top=selected[0] if selected else {}; skill=', '.join([x.strip() for x in (top.get('tags') or '').split(',') if x.strip()][:3])
    if language=='日本語':
        return {'greeting':f'はじめまして、{name}と申します。{role}の募集を拝見し、{top.get("title","")}の経験と{skill}の知識を活かせると考え応募を希望しています。ぜひお話を伺えますと幸いです。','subject':f'{role} 応募｜{name}','email':f'採用ご担当者様\n\n{role}に応募いたします。応募書類を添付いたしましたので、ご確認いただけますと幸いです。\n\n{name}'}
    if language=='中文':
        return {'greeting':f'您好，我是{name}。关注到贵公司的{role}岗位，我有{top.get("title","")}相关经历，涉及{skill}。希望进一步沟通，已准备针对该岗位的简历。','subject':f'应聘{role}-{name}','email':f'招聘负责人您好：\n\n我希望应聘{company}的{role}岗位，附件为针对该岗位整理的简历，期待进一步沟通。\n\n{name}'}
    return {'greeting':f"Hello, I'm {name}. I'm interested in the {role} role at {company}. My relevant experience includes {top.get('title','')} and {skill}. I'd welcome the opportunity to discuss the role.",'subject':f'Application for {role} - {name}','email':f'Dear Hiring Team,\n\nI am applying for the {role} role at {company}. Please find my tailored resume attached. I would welcome the opportunity to discuss my relevant experience.\n\nBest regards,\n{name}'}


def discover_companies_web(queries, target_city, api_key, model):
    joined='\n'.join('- '+q for q in queries)
    prompt=f'''Use web search to identify notable companies from the ranking/list themes below, then keep companies that have a plausible presence in {target_city}, Japan, Japan-remote, or APAC hiring relevant to Japan. Focus on technology, AI, data, cloud, developer tools, and high-growth companies.\nReturn ONLY a JSON array. Each item: name, ranking_source, ranking_note, tokyo_presence (true/false/unknown), remote_japan (true/false/unknown), career_url (if found), ats (Greenhouse/Lever/Ashby/Other/Unknown), board_token (if inferable from the public ATS URL). Do not invent facts; use unknown when unclear.\nThemes:\n{joined}'''
    r=_client(api_key).responses.create(model=model,tools=[{'type':'web_search'}],input=prompt)
    data=_json_from_text(r.output_text)
    return data if isinstance(data,list) else []
