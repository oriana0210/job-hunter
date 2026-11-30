# AI Job Hunter V2 — Personal MVP

V2 已按 Job Command Center 原型重构，数据仍默认保存在本机 SQLite，但表结构按未来 SaaS / 多 Connector 扩展设计。

## 启动（Windows PowerShell）

如果你已经有 `.venv`：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

第一次运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

浏览器打开 `http://localhost:8501`。

## V2 已完成

- Job Command Center：首页指标、A/B/C/D、岗位筛选、详情、市场高频技能。
- Experience Knowledge Base：PDF/DOCX/TXT/MD 简历导入；有 API Key 时 AI 只抽取可回溯事实。
- Fact Layer：工作/项目/教育/技能/语言/证书结构化保存，默认事实锁定。
- Company Discovery：维护榜单主题；可使用 OpenAI Responses API Web Search 自动发现榜单公司与东京/日本机会。
- ATS Connectors：Greenhouse、Lever、Ashby 公开 Job Board 抓取。
- Job Pool：手动导入 BOSS/Wantedly/LinkedIn 等 JD，并自动 A/B/C/D 分级。
- Match Engine：技能、年限、地点、岗位成长方向与 Company Score 分开计算。
- Tailored Resume：基于真实经历选取内容；AI 可重组表达，但禁止编造数字/项目/成果。
- 输出：DOCX + PDF，文件名自动按 姓名_公司_岗位_日期_语言 生成。
- Application Copy：BOSS / LinkedIn / Wantedly / 邮件等招呼语与邮件材料。
- Application Pipeline：材料完成、已投递、HR 联系、面试、Offer、Rejected 状态跟踪。
- Market Intelligence：统计岗位池高频技能并找出当前经历库缺口。

## AI 设置

可在左侧直接临时输入 `OpenAI API Key`，或在 PowerShell 设置：

```powershell
$env:OPENAI_API_KEY="你的key"
$env:OPENAI_MODEL="gpt-6-luna"
```

API Key 不写入 SQLite。

> “榜单智能发现”会调用 OpenAI API 的 Web Search 工具，属于付费 API 调用。若账号/模型没有该工具权限，页面会显示错误，不影响其它本地功能。

## 数据安全

- `jobhunter.db` 默认位于项目目录，简历事实和投递记录保存在本机。
- 使用 AI 功能时，相关 JD 与被选中的经历会发送到你配置的 AI API。
- 所有 AI 简历提示都明确要求：不得生成原始事实库中不存在的数字、技能、项目、语言能力或成果。

## 与 V1 的关系

建议把旧版 `jobhunter.db` 复制到 V2 目录再启动。V2 会尝试迁移旧版 `experience` 表到新的 `experiences` 表；旧数据不会主动删除。

## 下一阶段 V2.1

- Playwright / 浏览器扩展：读取当前招聘页、自动填表、上传对应简历，在 Submit 前停止等待确认。
- BOSS / Wantedly / LinkedIn 页面适配器。
- 证书 Intelligence：官方考试价格、形式、有效期、预约信息、官方通过率披露情况。
- 定时岗位扫描与每周 Career Intelligence 报告。
