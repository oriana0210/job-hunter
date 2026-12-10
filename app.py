import datetime
import json
import os
import re
import pandas as pd
import streamlit as st

from database import init_db, seed_preset_companies, rows, execute, get_profile, save_profile, upsert_match, add_or_get_application, get_user_rules, add_user_rule, delete_user_rule, set_user_rule_enabled, get_fetch_state, mark_fetch, fetch_is_fresh
from matching import analyze_job, rank_experiences, skill_market_stats, DEFAULT_SKILLS, infer_role_group
from resume_tools import parse_uploaded_file, safe_filename, resume_docx_bytes, resume_pdf_bytes
from ai_service import extract_resume_facts, tailor_resume, application_copy, discover_companies_web
from resume_parser import parse_resume_facts
from connectors import fetch_jobs, location_relevant

st.set_page_config(page_title='AI Job Hunter V4.1',page_icon='◎',layout='wide',initial_sidebar_state='expanded')
init_db()
seed_preset_companies()

from ui_theme import apply_theme, hero
apply_theme()
hero('Python \u00b7 Streamlit \u00b7 SQLite',
     'Job Hunter',
     'Company discovery \u2192 rule-based screening \u2192 match scoring \u2192 tailored resume \u2192 application tracking. '
     'Hard rules first (language levels, experience cap, minimum salary, work style, your keyword rules), then fuzzy skill matching \u2014 every rejection carries a traceable reason.')

DEFAULT_ROLES='AI Solution Engineer, Solutions Engineer, Forward Deployed Engineer, FDE, AI Engineer, LLM Engineer, AI Application Engineer, Data Engineer, Analytics Engineer, Backend Engineer, Cloud Engineer, Cloud Solution Engineer, Solutions Architect, Technical Consultant, AI Consultant, Technical PM, AI Product Manager, Implementation Engineer, Customer Engineer, Developer Advocate, Developer Relations, AI Governance, Data Governance, AI Compliance'


def dict_rows(sql,params=()): return [dict(r) for r in rows(sql,params)]

JP_LEVELS=['none','daily','business','N2','N1','native']
LANG_LEVELS=['','none','daily','conversational','business','fluent','native']
LEVEL_LABELS={'':'未设置（不启用该语言门槛）','none':'无基础','daily':'日常会话','conversational':'日常会话','business':'商务水平','fluent':'流利','native':'母语水平','N2':'JLPT N2','N1':'JLPT N1'}
WORK_STYLES=['any','onsite','hybrid','remote','hybrid_or_remote']
WORK_STYLE_LABELS={'any':'不限','onsite':'现场办公','hybrid':'Hybrid（混合办公）','remote':'全远程','hybrid_or_remote':'Hybrid 或全远程'}

def _invalidate_matches():
    # Profile gates / keyword rules changed: cached grades are stale.
    execute('DELETE FROM job_matches')

def profile_box():
    p=get_profile()
    with st.sidebar.expander('个人设置',expanded=False):
        name=st.text_input('姓名/英文名',p.get('display_name',''),key='p_name')
        email=st.text_input('邮箱',p.get('email',''),key='p_email')
        phone=st.text_input('电话',p.get('phone',''),key='p_phone')
        city=st.text_input('目标城市',p.get('target_city') or '',key='p_city')
        years=st.number_input('相关正式工作年限',0.0,30.0,float(p.get('relevant_years') or 0),.5,key='p_years')
        lang=st.selectbox('默认简历语言',['English','日本語','中文'],index=['English','日本語','中文'].index(p.get('preferred_language') or 'English') if (p.get('preferred_language') or 'English') in ['English','日本語','中文'] else 0,key='p_lang')
        roles=st.text_area('目标岗位',p.get('target_roles') or DEFAULT_ROLES,height=120,key='p_roles')
        st.markdown('**硬门槛（不满足直接拒绝，等级 X）**')
        jp_cur=str(p.get('japanese_level') or 'daily')
        jp=st.selectbox('日语等级（岗位要求高于此等级即拒绝）',JP_LEVELS,index=JP_LEVELS.index(jp_cur) if jp_cur in JP_LEVELS else 1,format_func=lambda v:LEVEL_LABELS.get(v,v),key='p_jp_level')
        en_cur=str(p.get('english_level') or '')
        en=st.selectbox('英语等级（未设置 = 不启用英语门槛）',LANG_LEVELS,index=LANG_LEVELS.index(en_cur) if en_cur in LANG_LEVELS else 0,format_func=lambda v:LEVEL_LABELS.get(v,v),key='p_en_level')
        zh_cur=str(p.get('chinese_level') or '')
        zh=st.selectbox('中文等级（未设置 = 不启用中文门槛）',LANG_LEVELS,index=LANG_LEVELS.index(zh_cur) if zh_cur in LANG_LEVELS else 0,format_func=lambda v:LEVEL_LABELS.get(v,v),key='p_zh_level')
        cap_on=st.checkbox('启用经验上限（岗位要求年限超过上限即拒绝）',value=p.get('max_required_years') is not None,key='p_cap_on')
        cap_years=st.number_input('经验上限（年）',0.0,30.0,float(p.get('max_required_years') or 2),.5,key='p_cap_years')
        salary_man=st.number_input('最低薪资（万円，0 = 不启用；仅当岗位薪资上限明确且更低时拒绝）',0.0,10000.0,float((p.get('min_salary') or 0)/10000),10.0,key='p_min_salary')
        ws_cur=str(p.get('work_style') or 'any')
        ws=st.selectbox('工作方式（要求 Hybrid/远程时，明确全现场的岗位即拒绝）',WORK_STYLES,index=WORK_STYLES.index(ws_cur) if ws_cur in WORK_STYLES else 0,format_func=lambda v:WORK_STYLE_LABELS.get(v,v),key='p_work_style')
        if st.button('保存个人设置',use_container_width=True):
            save_profile({'display_name':name,'email':email,'phone':phone,'target_city':city,'relevant_years':years,'preferred_language':lang,'target_roles':roles,
                          'japanese_level':jp,'english_level':en or None,'chinese_level':zh or None,
                          'max_required_years':cap_years if cap_on else None,
                          'min_salary':int(salary_man*10000) if salary_man>0 else None,
                          'work_style':ws})
            _invalidate_matches(); st.success('已保存'); st.rerun()
    return get_profile()


def user_rules_box():
    with st.sidebar.expander('关键词规则（排除 / 降分）',expanded=False):
        st.caption('规则对岗位标题 + JD + 公司名做关键词匹配：reject = 命中直接拒绝（X）；downscore = 命中扣 20 分并降档。')
        pattern=st.text_input('关键词（如 出張 / ゲーム / 客先常駐）',key='rule_pattern')
        action=st.selectbox('动作',['reject','downscore'],format_func=lambda v:'命中即拒绝（reject）' if v=='reject' else '命中降分 -20（downscore）',key='rule_action')
        note=st.text_input('备注（可选）',key='rule_note')
        if st.button('添加规则',use_container_width=True):
            if pattern.strip():
                add_user_rule(pattern.strip(),action,note.strip()); _invalidate_matches(); st.success('规则已添加'); st.rerun()
            else:
                st.error('关键词不能为空。')
        rules=get_user_rules()
        if rules:
            st.markdown('**已存规则**')
            for r in rules:
                c1,c2,c3=st.columns([2.2,1,1])
                c1.write(f"[{'拒绝' if r['action']=='reject' else '降分'}] {r['pattern']}"+(f"（{r['note']}）" if r['note'] else ''))
                enabled=c2.checkbox('启用',value=bool(r['enabled']),key=f"rule_en_{r['id']}")
                if enabled!=bool(r['enabled']):
                    set_user_rule_enabled(r['id'],enabled); _invalidate_matches(); st.rerun()
                if c3.button('删除',key=f"rule_del_{r['id']}"):
                    delete_user_rule(r['id']); _invalidate_matches(); st.rerun()
        else:
            st.info('还没有关键词规则。')


def ai_settings():
    with st.sidebar.expander('AI 接口',expanded=False):
        default_model=os.environ.get('OPENAI_MODEL','your-model-name')
        api=st.text_input('OpenAI API Key',value=os.environ.get('OPENAI_API_KEY',''),type='password',help='仅保存在当前 Streamlit 会话；也可通过环境变量 OPENAI_API_KEY 设置。')
        model=st.text_input('模型',value=default_model)
        st.caption('无 API Key 时，简历拆分（本地规则解析）、岗位匹配和模板生成都可使用；API Key 只增强 AI 深度改写与榜单网页发现（公司发现）。')
    return api,model

profile=profile_box(); user_rules_box(); api_key,ai_model=ai_settings()
# V4: inject enabled keyword rules into the profile for the pure engine
# (matching.analyze_job never reads the database itself).
profile=dict(profile); profile['_user_rules']=get_user_rules(only_enabled=True)
NAV=['控制台','经历库','公司发现','岗位池','申请材料','投递进度','市场能力']
section=st.sidebar.radio('导航',NAV)

experiences=dict_rows('SELECT * FROM experiences ORDER BY id DESC')
companies={r['name']:r for r in dict_rows('SELECT * FROM companies')}
jobs=dict_rows('SELECT * FROM jobs ORDER BY id DESC')


def ensure_matches(force=False):
    cached={r['job_id']:dict(r) for r in rows('SELECT * FROM job_matches')}
    for j in jobs:
        if force or j['id'] not in cached:
            result=analyze_job(j,experiences,profile,companies.get(j['company']))
            upsert_match(j['id'],result)
    return {r['job_id']:dict(r) for r in rows('SELECT * FROM job_matches')}


def parse_json_field(x):
    try:return json.loads(x or '[]')
    except:return []


def job_with_match():
    ms=ensure_matches(False); out=[]
    for j in jobs:
        m=ms.get(j['id'],{})
        out.append(j|{'grade':m.get('grade',''),'match_score':m.get('match_score',0),'company_score':m.get('company_score',50),'matched':parse_json_field(m.get('matched_json')),'missing':parse_json_field(m.get('missing_json')),'reasons':parse_json_field(m.get('reasons_json')),'career_value':parse_json_field(m.get('career_value_json'))})
    return out

if section=='控制台':
    st.title('Job Command Center')
    st.caption('公司发现 → 岗位筛选 → 匹配判断 → 定制简历 → 投递跟踪')
    allj=job_with_match()
    today=str(datetime.date.today())
    apps=dict_rows('SELECT * FROM applications')
    app_by={a['job_id']:a for a in apps}
    cols=st.columns(6)
    metrics=[('今日新发现',sum(1 for j in allj if j.get('created')==today)),('A级',sum(1 for j in allj if j['grade']=='A')),('B级',sum(1 for j in allj if j['grade']=='B')),('待投递',sum(1 for a in apps if a['status'] in ['准备投递','材料完成'])),('已投递',sum(1 for a in apps if a['status']=='已投递')),('面试',sum(1 for a in apps if a['status']=='面试'))]
    for c,(label,val) in zip(cols,metrics): c.metric(label,val)
    left,right=st.columns([1.55,.85],gap='large')
    with left:
        f1,f2,f3,f4=st.columns([1,1,1.2,1])
        grade=f1.selectbox('等级',['全部','A','B','C','D'])
        location=f2.selectbox('地点',['全部','Tokyo','Remote/Japan'])
        groups=sorted({infer_role_group(j['title'],j['jd']) for j in allj})
        group=f3.selectbox('方向',['全部']+groups)
        english=f4.checkbox('英语岗位优先')
        data=[]
        filtered=[]
        for j in allj:
            rg=infer_role_group(j['title'],j['jd'])
            loc=(j['city'] or '').lower()+' '+(j['jd'] or '').lower()
            if grade!='全部' and j['grade']!=grade: continue
            if location=='Tokyo' and 'tokyo' not in loc and '東京' not in loc: continue
            if location=='Remote/Japan' and not any(x in loc for x in ['remote','リモート','japan','日本']): continue
            if group!='全部' and rg!=group: continue
            if english and not any(x in loc for x in ['english','英語','business english']): continue
            filtered.append(j)
            data.append({'ID':j['id'],'公司':j['company'],'岗位':j['title'],'公司分':j['company_score'],'匹配':j['grade'],'分数':j['match_score'],'薪资':j.get('salary_text',''),'地点':j['city'],'最大缺口':(j['missing'][0] if j['missing'] else '—'),'来源':j['source']})
        st.dataframe(pd.DataFrame(data),hide_index=True,use_container_width=True,height=430)
        if st.button('重新分析全部岗位',use_container_width=True): ensure_matches(True); st.rerun()
    with right:
        st.subheader('岗位详情')
        if filtered:
            labels={f"{j['id']} · {j['company']} · {j['title']}":j for j in filtered}
            chosen=labels[st.selectbox('选择岗位',list(labels),label_visibility='collapsed')]
            st.markdown(f"### {chosen['title']}")
            st.caption(f"{chosen['company']} · {chosen['city']} · {chosen['source']}")
            c1,c2=st.columns(2); c1.metric('Match',chosen['grade']); c2.metric('Match score',f"{chosen['match_score']:.0f}")
            st.markdown('**为什么匹配**')
            for x in chosen['reasons'][:5]: st.write('• '+x)
            st.markdown('**成长价值**  '+ ' · '.join(chosen['career_value']))
            st.markdown('**最大缺口**  '+(', '.join(chosen['missing'][:5]) if chosen['missing'] else '暂无明显缺口'))
            if chosen.get('url'): st.link_button('打开原岗位',chosen['url'],use_container_width=True)
            if st.button('进入申请材料',type='primary',use_container_width=True): st.session_state['selected_job_id']=chosen['id']; st.session_state['jump_apply']=True; st.info('已选中岗位，请在左侧进入「申请材料」。')
        else: st.info('当前筛选下没有岗位。先从「公司发现」或「岗位池」添加岗位。')
    st.divider()
    st.subheader('市场高频能力')
    stats=skill_market_stats(allj)[:10]
    if stats:
        s1,s2=st.columns([1.2,.8])
        with s1: st.bar_chart(pd.DataFrame(stats).set_index('skill')['pct'])
        with s2:
            known={t.strip().lower() for e in experiences for t in re.split(r'[,，、;/\n]+',e.get('tags','')) if t.strip()}
            gaps=[x for x in stats if x['skill'].lower() not in known]
            st.markdown('**当前值得优先补的能力**')
            for x in gaps[:5]: st.write(f"• {x['skill']} — 出现在 {x['pct']}% 岗位")
    else: st.info('岗位池有数据后，这里会自动形成市场能力趋势。')

elif section=='经历库':
    st.title('经历库 · Fact Layer')
    st.caption('AI 可以改表达，但事实层默认锁定，不允许生成不存在的项目、数字或成果。')
    tab1,tab2,tab3=st.tabs(['导入旧简历','手动补充','已确认事实'])
    with tab1:
        up=st.file_uploader('上传旧简历',type=['pdf','docx','txt','md'])
        if up:
            try:
                text=parse_uploaded_file(up); st.text_area('解析出的原文',text,height=240)
                st.info('简历拆分本地可用，不需要 API Key：本地规则解析按章节/日期/技能词表把旧简历拆成工作/项目/教育/技能/语言/证书。填写 OpenAI API Key 后可另外用 AI 提取（理解更灵活），Key 只增强深度改写和公司发现。')
                btn_local,btn_ai=st.columns(2)
                with btn_local:
                    if st.button('本地规则解析',type='primary',use_container_width=True):
                        with st.spinner('正在本地解析，仅保留原文事实…'):
                            st.session_state['resume_facts']=parse_resume_facts(text)
                with btn_ai:
                    if api_key:
                        if st.button('AI 提取事实',use_container_width=True):
                            with st.spinner('正在抽取，仅保留可回溯事实…'):
                                st.session_state['resume_facts']=extract_resume_facts(text,api_key,ai_model)
                    else:
                        st.button('AI 提取事实（可选增强，填密钥后可用）',disabled=True,use_container_width=True)
            except Exception as e: st.error(str(e))
        facts=st.session_state.get('resume_facts',[])
        if facts:
            st.dataframe(pd.DataFrame(facts),hide_index=True,use_container_width=True)
            if st.button('确认写入事实库'):
                for x in facts:
                    execute('INSERT INTO experiences(kind,title,org,start,end,details,tags,lang,source,fact_locked) VALUES(?,?,?,?,?,?,?,?,?,1)',(x['kind'],x['title'],x['org'],x['start'],x['end'],x['details'],x['tags'],x['lang'] or '中文','resume_import'))
                st.session_state.pop('resume_facts',None); st.success('已写入'); st.rerun()
    with tab2:
        with st.form('manual_exp'):
            c1,c2=st.columns(2); kind=c1.selectbox('类型',['工作经历','项目','教育','技能','语言','证书']); title=c2.text_input('名称/职位/项目')
            org=st.text_input('公司/机构'); d1,d2=st.columns(2); start=d1.text_input('开始日期'); end=d2.text_input('结束日期')
            tags=st.text_input('标签/技能（逗号分隔）'); lang=st.selectbox('原始内容语言',['中文','English','日本語'])
            details=st.text_area('真实事实与成果（每行一条）',height=160)
            if st.form_submit_button('保存事实'):
                if title and details:
                    execute('INSERT INTO experiences(kind,title,org,start,end,details,tags,lang,source,fact_locked) VALUES(?,?,?,?,?,?,?,?,?,1)',(kind,title,org,start,end,details,tags,lang,'manual')); st.success('已保存'); st.rerun()
                else: st.error('名称和事实描述不能为空。')
    with tab3:
        ex=dict_rows('SELECT * FROM experiences ORDER BY id DESC')
        if ex:
            df=pd.DataFrame(ex)[['id','kind','title','org','start','end','tags','lang','source','fact_locked']]
            st.dataframe(df,hide_index=True,use_container_width=True)
            delete_id=st.selectbox('删除记录',options=['不删除']+[str(x['id']) for x in ex])
            if delete_id!='不删除' and st.button('确认删除'): execute('DELETE FROM experiences WHERE id=?',(int(delete_id),)); st.rerun()
        else: st.info('还没有事实记录。')

elif section=='公司发现':
    st.title('公司发现')
    st.caption('先发现高质量公司，再从公开 ATS/招聘页抓东京、日本 Remote、APAC 岗位。')
    tab1,tab2,tab3=st.tabs(['榜单智能发现','公司库 / ATS','抓取岗位'])
    with tab1:
        sources=dict_rows('SELECT * FROM ranking_sources WHERE enabled=1')
        st.dataframe(pd.DataFrame(sources)[['name','category','query']] if sources else pd.DataFrame(),hide_index=True,use_container_width=True)
        chosen_names=st.multiselect('本次扫描榜单主题',[x['name'] for x in sources],default=[x['name'] for x in sources[:4]])
        if st.button('搜索榜单并发现东京 / 日本机会',type='primary'):
            if not api_key: st.info('这是可选的 AI 增强功能：填了自己的 OpenAI 密钥后，可以让 AI 联网帮你找新公司。不用也没关系 — 主流程不受影响：到「公司库 / ATS」页签用预置公司库（已内置 18 家公司 + 4 个远程聚合源），或在「抓取岗位」页签一键抓取，岗位就会进池并自动筛选。')
            else:
                q=[x['query'] for x in sources if x['name'] in chosen_names]
                try:
                    with st.spinner('搜索榜单和公司招聘信息…'):
                        found=discover_companies_web(q,profile.get('target_city') or 'Tokyo',api_key,ai_model)
                    st.session_state['discovered_companies']=found
                except Exception as e: st.error(f'榜单发现失败：{e}')
        found=st.session_state.get('discovered_companies',[])
        if found:
            st.dataframe(pd.DataFrame(found),hide_index=True,use_container_width=True)
            if st.button('把这些候选公司加入公司库'):
                for x in found:
                    name=str(x.get('name','')).strip()
                    if not name: continue
                    tok=1 if x.get('tokyo_presence') is True else 0; rem=1 if x.get('remote_japan') is True else 0
                    execute('''INSERT INTO companies(name,source_type,board_token,city,career_url,ranking_source,ranking_note,tokyo_presence,remote_japan,location_score,notes)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET source_type=excluded.source_type,board_token=excluded.board_token,career_url=excluded.career_url,ranking_source=excluded.ranking_source,ranking_note=excluded.ranking_note,tokyo_presence=MAX(companies.tokyo_presence,excluded.tokyo_presence),remote_japan=MAX(companies.remote_japan,excluded.remote_japan)''',
                            (name,x.get('ats','Unknown'),x.get('board_token',''),profile.get('target_city') or 'Tokyo',x.get('career_url',''),x.get('ranking_source',''),x.get('ranking_note',''),tok,rem,80 if (tok or rem) else 50,'AI web discovery'))
                st.success('已加入公司库'); st.rerun()
    with tab2:
        with st.form('add_company'):
            a,b=st.columns(2); name=a.text_input('公司'); src=b.selectbox('公开 ATS',['Greenhouse','Lever','Ashby','Other','Unknown'])
            token=st.text_input('Board token / job board name（有 ATS 时填写）'); url=st.text_input('Career URL'); ranking=st.text_input('榜单来源/备注')
            c1,c2,c3,c4,c5=st.columns(5)
            quality=c1.slider('公司质量',0,100,70); growth=c2.slider('成长',0,100,70); salary=c3.slider('薪资',0,100,60); loc=c4.slider('地点',0,100,80); ai=c5.slider('AI相关',0,100,70)
            if st.form_submit_button('加入公司库') and name:
                execute('''INSERT INTO companies(name,source_type,board_token,city,career_url,ranking_source,quality_score,growth_score,salary_score,location_score,ai_score)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET source_type=excluded.source_type,board_token=excluded.board_token,career_url=excluded.career_url,ranking_source=excluded.ranking_source,quality_score=excluded.quality_score,growth_score=excluded.growth_score,salary_score=excluded.salary_score,location_score=excluded.location_score,ai_score=excluded.ai_score''',
                        (name,src,token,profile.get('target_city') or 'Tokyo',url,ranking,quality,growth,salary,loc,ai)); st.success('已保存'); st.rerun()
        comps=dict_rows('SELECT * FROM companies ORDER BY quality_score DESC,growth_score DESC')
        if comps: st.dataframe(pd.DataFrame(comps)[['id','name','source_type','board_token','ranking_source','quality_score','growth_score','salary_score','location_score','ai_score']],hide_index=True,use_container_width=True)
    with tab3:
        comps=dict_rows("SELECT * FROM companies WHERE source_type IN ('Greenhouse','Lever','Ashby','RemoteOK','Arbeitnow','Jobicy','Remotive') AND board_token<>'' ORDER BY name")
        st.write(f'当前可自动抓取公司：**{len(comps)}**')
        # Receipt is kept in session_state: st.rerun() discards everything
        # rendered in the same run, so a bare st.success(...) before rerun
        # would never be seen by the user.
        if st.session_state.get('fetch_receipt'):
            st.success(st.session_state['fetch_receipt'])
            for w in st.session_state.get('fetch_warnings',[]):
                st.warning(w)
        # Resumable fetching: progress is checkpointed per company in the DB
        # (fetch_state), and every company commits before the next starts.
        # If the run is interrupted (tab closed, app sleeps, network drop),
        # at most the in-flight company is lost; clicking again resumes —
        # companies fetched within 6 hours are skipped as still fresh.
        state=get_fetch_state()
        done_n=sum(1 for co in comps if fetch_is_fresh(state.get(co['id'])))
        if comps: st.caption(f'断点状态：{done_n} / {len(comps)} 家在 6 小时内已抓取（再点抓取会自动跳过），其余为待抓或已过期。中途关掉页面不会丢已抓数据，再次点击即从断点继续。')
        force=st.checkbox('强制全部重抓（忽略 6 小时新鲜期）',value=False)
        if st.button('开始 / 继续抓取（断点续跑）',type='primary',disabled=not comps):
            total=0; kept=0; warnings=[]; skipped=0; failed=0; fetched_co=0
            bar=st.progress(0)
            with st.spinner('正在逐家抓取（每家完成立即存库，可随时中断）…'):
                for i,co in enumerate(comps):
                    if not force and fetch_is_fresh(state.get(co['id'])):
                        skipped+=1; bar.progress((i+1)/len(comps)); continue
                    mark_fetch(co['id'],'started')
                    try:
                        items=fetch_jobs(co['source_type'],co['board_token'])
                        c_total=len(items); c_kept=0
                        for x in items:
                            if not location_relevant((x.get('city','')+' '+x.get('jd','')),profile.get('target_city') or 'Tokyo'): continue
                            execute('''INSERT OR IGNORE INTO jobs(company_id,company,title,city,url,jd,source,created,salary_text) VALUES(?,?,?,?,?,?,?,?,?)''',(co['id'],x.get('company') or co['name'],x['title'],x.get('city',''),x.get('url',''),x.get('jd',''),x.get('source',''),str(datetime.date.today()),x.get('salary_text',''))); c_kept+=1
                        mark_fetch(co['id'],'done',c_total,c_kept)
                        total+=c_total; kept+=c_kept; fetched_co+=1
                    except Exception as e:
                        mark_fetch(co['id'],'failed',0,0,str(e)[:200]); failed+=1; warnings.append(f"{co['name']}: {e}")
                    bar.progress((i+1)/len(comps))
            st.session_state['fetch_receipt']=f'本次新抓 {fetched_co} 家、跳过（6 小时内已抓）{skipped} 家、失败 {failed} 家；共抓到 {total} 条公开岗位，保留并尝试写入 {kept} 条。到「岗位池」或「控制台」查看。如有中断，再点一次即从断点继续。'
            st.session_state['fetch_warnings']=warnings
            st.rerun()
        state=get_fetch_state()
        rows_out=[{'公司':co['name'],'状态':{'done':'✅ 已抓取','failed':'❌ 失败','started':'⏳ 中断于此家'}.get((state.get(co['id']) or {}).get('status',''),'未抓取'),'抓到':(state.get(co['id']) or {}).get('fetched',0),'写入':(state.get(co['id']) or {}).get('kept',0),'更新时间(UTC)':(state.get(co['id']) or {}).get('updated_at','')} for co in comps]
        if rows_out: st.dataframe(pd.DataFrame(rows_out),hide_index=True,use_container_width=True)

elif section=='岗位池':
    st.title('岗位池')
    tab1,tab2=st.tabs(['全部岗位','手动 / 平台导入'])
    with tab1:
        allj=job_with_match()
        if allj:
            df=pd.DataFrame([{'ID':j['id'],'公司':j['company'],'岗位':j['title'],'地点':j['city'],'等级':j['grade'],'匹配分':j['match_score'],'公司分':j['company_score'],'来源':j['source'],'状态':j['status']} for j in allj])
            st.dataframe(df,hide_index=True,use_container_width=True,height=520)
        else: st.info('岗位池为空。')
    with tab2:
        st.caption('附加功能（不是主流程）：主流程是系统按你的个人信息和限制条件，自动从各公司的公开招聘接口合法抓取岗位进池。BOSS、Wantedly、LinkedIn、Indeed 等需要登录的平台没有合法的自动抓取方式（平台条款、验证码与封号风险，见 README），在那些平台看到的好岗位，可以在这里粘贴 JD 手动补进池子，照样参与筛选。')
        with st.form('manual_job'):
            a,b=st.columns(2); company=a.text_input('公司'); title=b.text_input('岗位')
            c,d=st.columns(2); city=c.text_input('地点',profile.get('target_city') or 'Tokyo'); source=d.selectbox('来源',['BOSS直聘','Wantedly','Green','BizReach','LinkedIn','Indeed','Career page','Other'])
            salary=st.text_input('薪资（可选）'); url=st.text_input('岗位链接'); jd=st.text_area('完整 JD',height=300)
            if st.form_submit_button('保存并分析',type='primary'):
                if company and title and jd:
                    jid=execute('INSERT OR IGNORE INTO jobs(company,title,city,url,jd,source,created,salary_text) VALUES(?,?,?,?,?,?,?,?)',(company,title,city,url,jd,source,str(datetime.date.today()),salary)); st.success('已保存'); st.rerun()
                else: st.error('公司、岗位、JD 必填。')

elif section=='申请材料':
    st.title('申请材料')
    allj=job_with_match()
    if not allj: st.info('先添加岗位。')
    else:
        default_id=st.session_state.get('selected_job_id')
        labels=[f"{j['id']} · [{j['grade']}] {j['company']} · {j['title']}" for j in allj]
        default_idx=next((i for i,j in enumerate(allj) if j['id']==default_id),0)
        selected_label=st.selectbox('目标岗位',labels,index=default_idx)
        jid=int(selected_label.split(' · ')[0]); job=next(j for j in allj if j['id']==jid)
        st.markdown(f"### {job['company']} · {job['title']}")
        st.caption(f"Match {job['grade']} / {job['match_score']:.0f} · {job['city']} · {job['source']}")
        d1,d2=st.columns([1,1])
        with d1:
            st.markdown('**匹配依据**')
            for x in job['reasons']: st.write('• '+x)
        with d2:
            st.markdown('**缺口**'); st.write(', '.join(job['missing']) if job['missing'] else '暂无明显缺口')
            st.markdown('**成长价值**'); st.write(' · '.join(job['career_value']))
        ranked=rank_experiences(job,experiences)
        st.subheader('选择真实经历')
        chosen=[]
        for idx,e in enumerate(ranked):
            default=idx<min(5,len(ranked))
            if st.checkbox(f"{e['kind']} | {e['title']} | {e['org']} | {e['tags']}",value=default,key=f"sel_{jid}_{e['id']}"):
                chosen.append(e)
        c1,c2,c3=st.columns(3); language=c1.selectbox('语言',['English','日本語','中文'],index=['English','日本語','中文'].index(profile.get('preferred_language') or 'English')); platform=c2.selectbox('投递平台',['LinkedIn','BOSS直聘','Wantedly','Green','Career page','Email','Other']); use_ai=c3.checkbox('AI 深度改写',value=bool(api_key),disabled=not bool(api_key))
        if st.button('生成申请材料',type='primary',use_container_width=True):
            if not chosen: st.error('至少选择一条真实经历。')
            elif not profile.get('display_name'): st.error('请先在左侧「个人设置」填写姓名。')
            else:
                tailored={'summary':'','experiences':{},'missing_metrics':[]}
                if use_ai:
                    try:
                        with st.spinner('根据 JD 重组表达，检查事实边界…'):
                            tailored=tailor_resume(job,chosen,language,api_key,ai_model)
                    except Exception as e: st.warning(f'AI 改写失败，已回退到事实原文：{e}')
                copy=application_copy(job,chosen,language,platform,profile,api_key if use_ai else None,ai_model)
                base=f"{safe_filename(profile.get('display_name'))}_{safe_filename(job['company'])}_{safe_filename(job['title'])}_{datetime.date.today():%Y%m%d}"
                suffix={'English':'EN','中文':'CN','日本語':'JP'}[language]
                label='職務経歴書' if language=='日本語' else 'Resume'
                fn_docx=f"{base}_{label}_{suffix}.docx"; fn_pdf=f"{base}_{label}_{suffix}.pdf"
                docx=resume_docx_bytes(profile,job,chosen,language,tailored['summary'],tailored['experiences'])
                pdf=resume_pdf_bytes(profile,job,chosen,language,tailored['summary'],tailored['experiences'])
                rvid=execute('INSERT INTO resume_versions(job_id,language,filename_docx,filename_pdf,selected_experience_ids,summary,body_json) VALUES(?,?,?,?,?,?,?)',(jid,language,fn_docx,fn_pdf,json.dumps([e['id'] for e in chosen]),tailored['summary'],json.dumps(tailored,ensure_ascii=False)))
                execute('''INSERT INTO applications(job_id,status,platform,greeting,email_subject,email_body,resume_version_id,updated_at) VALUES(?,?,?,?,?,?,?,datetime('now'))
                           ON CONFLICT(job_id) DO UPDATE SET status='材料完成',platform=excluded.platform,greeting=excluded.greeting,email_subject=excluded.email_subject,email_body=excluded.email_body,resume_version_id=excluded.resume_version_id,updated_at=datetime('now')''',(jid,'材料完成',platform,copy['greeting'],copy['subject'],copy['email'],rvid))
                st.session_state['generated']={'job_id':jid,'docx':docx,'pdf':pdf,'fn_docx':fn_docx,'fn_pdf':fn_pdf,'copy':copy,'tailored':tailored}
        g=st.session_state.get('generated')
        if g and g['job_id']==jid:
            st.success('申请材料已生成并写入投递队列。')
            a,b=st.columns(2); a.download_button('下载 DOCX',g['docx'],file_name=g['fn_docx'],mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document',use_container_width=True); b.download_button('下载 PDF',g['pdf'],file_name=g['fn_pdf'],mime='application/pdf',use_container_width=True)
            st.text_input('标准文件名',g['fn_pdf']); st.text_area('平台打招呼',g['copy']['greeting'],height=120); st.text_input('邮件主题',g['copy']['subject']); st.text_area('邮件正文',g['copy']['email'],height=180)
            if g['tailored'].get('missing_metrics'):
                st.warning('AI 发现这些地方如果补充真实数据会更强：\n- '+'\n- '.join(g['tailored']['missing_metrics']))

elif section=='投递进度':
    st.title('投递进度')
    apps=dict_rows('''SELECT a.*,j.company,j.title,j.url,j.source FROM applications a JOIN jobs j ON j.id=a.job_id ORDER BY a.updated_at DESC''')
    stages=['待判断','准备投递','材料完成','已投递','HR联系','面试','Offer','Rejected']
    if not apps: st.info('生成申请材料后会自动进入这里。')
    else:
        st.dataframe(pd.DataFrame([{'ID':a['id'],'公司':a['company'],'岗位':a['title'],'平台':a['platform'],'状态':a['status'],'更新时间':a['updated_at']} for a in apps]),hide_index=True,use_container_width=True)
        label_map={f"{a['company']} · {a['title']}":a for a in apps}; a=label_map[st.selectbox('更新一个申请',list(label_map))]
        new=st.selectbox('状态',stages,index=stages.index(a['status']) if a['status'] in stages else 0)
        notes=st.text_area('备注',a.get('notes',''))
        c1,c2=st.columns(2)
        if c1.button('保存状态',use_container_width=True):
            applied=str(datetime.datetime.now().isoformat(timespec='minutes')) if new=='已投递' and not a.get('applied_at') else a.get('applied_at','')
            execute('UPDATE applications SET status=?,notes=?,applied_at=?,updated_at=datetime(\'now\') WHERE id=?',(new,notes,applied,a['id'])); st.rerun()
        if a.get('url'): c2.link_button('打开岗位页面',a['url'],use_container_width=True)
        st.caption('V4.0 做到“材料准备 + 原岗位跳转 + 状态跟踪”。浏览器自动填写/上传/最后确认提交不在 V4 范围内。')

elif section=='市场能力':
    st.title('市场能力 / 高频技能')
    allj=job_with_match(); stats=skill_market_stats(allj)
    if not stats: st.info('岗位池还没有足够数据。')
    else:
        st.dataframe(pd.DataFrame(stats),hide_index=True,use_container_width=True)
        st.bar_chart(pd.DataFrame(stats[:15]).set_index('skill')['pct'])
        known={t.strip().lower() for e in experiences for t in re.split(r'[,，、;/\n]+',e.get('tags','')) if t.strip()}
        gaps=[x for x in stats if x['skill'].lower() not in known]
        st.subheader('建议准备清单')
        for x in gaps[:10]: st.write(f"- **{x['skill']}**：目标岗位出现 {x['pct']}%（{x['count']}/{len(allj)}）")
        st.caption('下一版会把 AWS/Azure/GCP/Snowflake/JLPT 等识别为证书类需求，并补充官方价格、考试形式、日期/预约、有效期与官方是否公布通过率。')
