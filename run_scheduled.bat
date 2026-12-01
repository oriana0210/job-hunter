@echo off
REM Scheduled run (Windows): fetch fresh jobs, then CLI screening.
REM Task Scheduler example: create a daily task at 08:00 running this file
REM with "Start in" set to this project folder.
cd /d %~dp0
set PY=python
if exist .venv\Scripts\python.exe set PY=.venv\Scripts\python.exe

%PY% -c "import database; from connectors import fetch_jobs, location_relevant; comps=database.rows(\"SELECT * FROM companies WHERE board_token != ''\"); [database.execute('INSERT OR IGNORE INTO jobs(company_id,company,title,city,url,jd,source,salary_text) VALUES(?,?,?,?,?,?,?,?)',(c['id'],c['name'],j.get('title',''),j.get('city',''),j.get('url',''),j.get('jd',''),j.get('source',''),j.get('salary_text',''))) for c in comps for j in fetch_jobs(c['source_type'],c['board_token']) if location_relevant(j.get('city',''))]" 2>nul || echo fetch step skipped - screening local data only.
%PY% screen.py
