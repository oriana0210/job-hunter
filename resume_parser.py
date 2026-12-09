"""Local rule-based resume parser (no API key required).

Pure standard-library (re/json-free, deterministic) parser that turns raw
resume text into the exact same fact structure that
``ai_service.extract_resume_facts`` returns:

    [{"kind": ..., "title": ..., "org": ..., "start": ..., "end": ...,
      "details": ..., "tags": ..., "lang": ...}, ...]

kind is one of: 工作经历 / 项目 / 教育 / 技能 / 语言 / 证书

Design principle (same as the fact layer everywhere else in this project):
only extract what is literally in the source text. Nothing is invented,
completed or embellished -- a missing date stays an empty string, a missing
organisation stays an empty string.

Supported section headings: English / Chinese / Japanese.
Supported date forms: YYYY-MM, YYYY/MM, YYYY.MM, YYYY年M月, "Mon YYYY",
year-only, and open-ended ranges (Present / 至今 / 现在 / 現在 ...).
Skill tags reuse the vocabulary in matching.py (DEFAULT_SKILLS + SYNONYMS).
"""

import re

try:
    from matching import DEFAULT_SKILLS, SYNONYMS
except Exception:  # pragma: no cover - parser must still work standalone
    DEFAULT_SKILLS = []
    SYNONYMS = {}

__all__ = ["parse_resume_facts", "parse_resume_text", "detect_language"]


# --------------------------------------------------------------------------
# Section headings (EN / CN / JP)
# --------------------------------------------------------------------------

_KIND_BY_SECTION = {}


def _register(kind, *names):
    for n in names:
        _KIND_BY_SECTION[n] = kind


# 工作经历
_register(
    "工作经历",
    "work experience", "professional experience", "experience",
    "employment history", "work history", "career history", "employment",
    "工作经历", "工作经验", "职业经历", "职业经验", "工作履历",
    "職務経歴", "職務経験", "経歴", "実務経験", "職歴",
)
# 项目
_register(
    "项目",
    "projects", "personal projects", "project experience",
    "selected projects", "side projects", "project",
    "项目", "项目经验", "项目经历", "个人项目", "项目作品",
    "プロジェクト", "プロジェクト経験", "プロジェクト実績", "個人開発",
)
# Additional / other experience is project-like evidence, not employment.
_register(
    "项目",
    "additional experience", "other experience", "additional",
    "其他经历", "其他经验", "其它经历", "其它经验",
    "その他の実践経験", "その他の経験", "その他経験", "実践経験",
)
# 教育
_register(
    "教育",
    "education", "educational background", "academic background",
    "academic history", "education background",
    "教育", "教育背景", "教育经历", "学历", "教育履历",
    "学歴", "教育歴", "学歴・教育",
)
# 技能
_register(
    "技能",
    "skills", "technical skills", "core skills", "technologies",
    "technical expertise", "skill set",
    "技能", "专业技能", "技术技能", "核心技能",
    "スキル", "技術スキル", "保有スキル", "テクニカルスキル",
)
# 语言
_register(
    "语言",
    "languages", "language", "language skills", "language proficiency",
    "语言", "语言能力", "外语", "语言技能",
    "語学", "言語", "語学力", "言語スキル",
)
# 证书
_register(
    "证书",
    "certifications", "certification", "certificates", "certificate",
    "licenses", "licences", "qualifications", "awards and certifications",
    "证书", "资格证书", "资质", "資格", "保有資格", "免許・資格", "資格・免許",
)
# Combined skills + languages headings -> handled specially.
_COMBINED_SECTIONS = {
    "skills & languages", "skills and languages", "skills / languages",
    "技能与语言", "技能和语言", "技能・语言", "技能・言語",
    "スキル・言語", "スキル・語学", "スキルと言語", "スキルと語学",
}
# Sections whose content is not a fact entry.
_IGNORE_SECTIONS = {
    # Document titles are not sections (e.g. a JP resume titled 職務経歴書
    # whose actual work section is headed 職務経歴).
    "職務経歴書", "履歴書", "resume", "cv", "curriculum vitae",
    "summary", "profile", "about", "about me", "objective", "career objective",
    "personal summary", "overview", "contact", "personal information",
    "要約", "概要", "自己pr", "職務要約", "プロフィール", "基本情報",
    "个人简介", "个人总结", "自我评价", "求职意向", "摘要", "总结", "基本信息",
    "additional information",
}


def _normalise_heading(line):
    """Strip markdown / decoration from a candidate heading line."""
    s = (line or "").strip()
    s = re.sub(r"^#{1,6}\s*", "", s)          # markdown heading
    s = re.sub(r"^\*\*(.*?)\*\*\s*:?\s*$", r"\1", s)
    s = s.strip("*# >")
    s = s.rstrip(":：").strip()
    return s


def _section_kind(line):
    """Return '工作经历'/'项目'/'教育'/'技能'/'语言'/'证书'/'combined'/
    'ignore', or None when the line is not a section heading."""
    s = _normalise_heading(line)
    if not s or len(s) > 40:
        return None
    low = re.sub(r"\s+", " ", s.lower()).strip()
    if low in _COMBINED_SECTIONS or s in _COMBINED_SECTIONS:
        return "combined"
    if low in _IGNORE_SECTIONS or s in _IGNORE_SECTIONS:
        return "ignore"
    if low in _KIND_BY_SECTION:
        return _KIND_BY_SECTION[low]
    if s in _KIND_BY_SECTION:
        return _KIND_BY_SECTION[s]
    # Loose match: heading text *contains* a known heading (e.g. "Skills & Tools"
    # is not combined, "Work Experience:" with trailing words, etc.)
    for name, kind in _KIND_BY_SECTION.items():
        if name.isascii():
            if re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", low):
                return kind
        elif name in s and len(s) <= len(name) + 6:
            return kind
    for name in _IGNORE_SECTIONS:
        if name.isascii() and re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", low):
            return "ignore"
    if ("skill" in low and "language" in low) or ("スキル" in s and ("言語" in s or "語学" in s)) \
            or ("技能" in s and "语言" in s) or ("技能" in s and "言語" in s):
        return "combined"
    return None


# --------------------------------------------------------------------------
# Language detection
# --------------------------------------------------------------------------

def detect_language(text):
    """Detect the dominant language of the whole document."""
    t = text or ""
    kana = len(re.findall(r"[぀-ヿ]", t))
    han = len(re.findall(r"[一-鿿]", t))
    latin_words = len(re.findall(r"[A-Za-z]{2,}", t))
    if kana >= 5:
        return "日本語"
    if han >= 10 and han >= latin_words:
        return "中文"
    if latin_words > 0:
        return "English"
    if han > 0:
        return "中文"
    return "English"


# --------------------------------------------------------------------------
# Date extraction
# --------------------------------------------------------------------------

_MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATE_TOKEN = (
    r"(?:\d{4}\s*年\s*\d{1,2}\s*月"
    r"|\d{4}[-/.]\d{1,2}"
    r"|" + _MONTH + r"\.?\s+\d{4}"
    r"|\d{4}\s*年"
    r"|\d{4})"
)
_PRESENT = r"(?:Present|Current|Now|Ongoing|至今|现在|現在|現在に至る|今|present)"
_RANGE_RE = re.compile(
    r"(" + _DATE_TOKEN + r")\s*(?:[-–—~～〜]|to|から)\s*(" + _DATE_TOKEN + r"|" + _PRESENT + r")",
    re.I,
)
_SINGLE_DATE_RE = re.compile(r"(" + _DATE_TOKEN + r")", re.I)


def _find_dates(text):
    """Return (start, end, span_or_None) for the first date/range in text."""
    if not text:
        return "", "", None
    m = _RANGE_RE.search(text)
    if m:
        return m.group(1).strip(), m.group(2).strip(), m.span()
    # A lone parenthesised year / date, e.g. "(Training project, 2024)".
    m = _SINGLE_DATE_RE.search(text)
    if m:
        return m.group(1).strip(), "", m.span()
    return "", "", None


# --------------------------------------------------------------------------
# Skill tags (vocabulary from matching.py)
# --------------------------------------------------------------------------

_EXTRA_SKILL_WORDS = [
    "MyBatis", "MySQL", "PostgreSQL", "SQLite", "Spring Boot", "Spring",
    "Streamlit", "Next.js", "TypeScript", "JavaScript", "React", "Tailwind",
    "TF-IDF", "NLP", "STM32", "BCrypt", "ECharts", "RapidFuzz", "difflib",
    "GDPR", "CAN", "Linux", "GitHub", "Vercel", "Oracle", "Data Analysis",
    "Machine Learning", "Deep Learning", "Computer Vision", "Blockchain",
    "Solidity", "C++", "C", "HTML", "CSS", "Node.js", "Pandas",
]

_SKILL_VOCAB = []
_seen = set()
for _w in list(DEFAULT_SKILLS) + list(SYNONYMS.keys()) + list(SYNONYMS.values()) + _EXTRA_SKILL_WORDS:
    _key = str(_w).strip().lower()
    if _key and _key not in _seen:
        _seen.add(_key)
        _SKILL_VOCAB.append(str(_w).strip())
# Longest first so "Spring Boot" wins over "Spring".
_SKILL_VOCAB.sort(key=len, reverse=True)


def _skills_in_text(text):
    """Vocabulary skills literally mentioned in text (order of appearance)."""
    found = []
    low = (text or "").lower()
    hits = []
    for skill in _SKILL_VOCAB:
        s_low = skill.lower()
        if s_low.isascii() and re.fullmatch(r"[a-z0-9 .+#/-]+", s_low):
            m = re.search(r"(?<![a-z0-9])" + re.escape(s_low) + r"(?![a-z0-9])", low)
        else:
            m = re.search(re.escape(s_low), low)
        if m:
            hits.append((m.start(), skill))
    for _, skill in sorted(hits):
        if skill.lower() not in [f.lower() for f in found]:
            found.append(skill)
    return found


def _split_top_level(text, seps=r"[,，、;；/／|]"):
    """Split on separator chars that are not inside () / （） brackets."""
    parts, buf, depth = [], [], 0
    for ch in text or "":
        if ch in "(（":
            depth += 1
        elif ch in ")）":
            depth = max(0, depth - 1)
        if depth == 0 and re.match(seps, ch):
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _clean_token(tok):
    tok = re.sub(r"[（(].*?[)）]", "", tok or "").strip()
    tok = tok.strip(" :：-—–·•")
    return tok


# --------------------------------------------------------------------------
# Header parsing (title / org)
# --------------------------------------------------------------------------

def _strip_dates(text):
    """Remove the first date range / date from a header line.

    If the date sits inside a parenthetical, the brackets go with it but
    any non-date text inside the brackets is kept (e.g.
    "Acme Corp（2024年4月～2025年3月：基幹システム刷新…）" keeps the project
    description, "Engineer (Client project: …, Feb 2026 – Sep 2026)" keeps
    the client-project note) so titles never end up with dangling brackets.
    """
    _, _, span = _find_dates(text)
    if span:
        start, end = span
        left = max(text.rfind("(", 0, start), text.rfind("（", 0, start))
        right_candidates = [i for i in (text.find(")", end), text.find("）", end)) if i != -1]
        right = min(right_candidates) if right_candidates else -1
        if left != -1 and right != -1 and not re.search(r"[)）]", text[left + 1:start]):
            inner_before = text[left + 1:start].strip(" ,、:：")
            inner_after = text[end:right].strip(" ,、:：")
            remainder = inner_after or inner_before
            text = text[:left] + ((" " + remainder) if remainder else "") + text[right + 1:]
        else:
            text = text[:start] + text[end:]
    # Drop now-empty brackets left behind, tidy punctuation.
    text = re.sub(r"[（(]\s*[,、:：]?\s*[)）]", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ,、:：-—–")
    # Balance any remaining brackets.
    for open_ch, close_ch in (("(", ")"), ("（", "）")):
        if text.count(open_ch) > text.count(close_ch):
            text += close_ch * (text.count(open_ch) - text.count(close_ch))
    return text.strip()


def _split_title_org(header):
    """Best-effort (title, org) split of a cleaned header line.

    Conventions handled:
      "Org — Title" / "Org - Title" / "Org @ Title" -> org, title
      "Title at Org"                                -> title, org
      "Org（description）"                           -> org, description-as-title
      "Org Title ..." (space separated, CJK)        -> first token org
    """
    s = (header or "").strip()
    if not s:
        return "", ""
    # Parenthetical description, e.g. Acme Corp（基幹システム刷新プロジェクトに参画）
    m = re.match(r"^(.+?)[（(](.+?)[)）]\s*$", s)
    paren_note = ""
    if m:
        paren_note = m.group(2).strip(" :：,、")
        s = m.group(1).strip()
    for sep in (" — ", " – ", " —", "— ", " - ", " @ ", " | ", " ｜ "):
        if sep in s:
            left, right = [p.strip() for p in s.split(sep, 1)]
            if left and right:
                return right, left
    m = re.match(r"^(.+?)\s+at\s+(.+)$", s, re.I)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    if paren_note:
        # Only a bare organisation token uses its bracket as the title
        # ("Acme Corp（基幹システム刷新プロジェクトに参画）"). Otherwise the
        # bracket is a side note ("Personal Portfolio Website (solo project)")
        # and the main text is the title.
        if re.fullmatch(r"[A-Za-z0-9.&'’-]+", s):
            return paren_note, s
        return s, ""
    # CJK space-separated: first token is usually the organisation/school.
    if re.search(r"[぀-ヿ一-鿿]", s) and " " in s:
        first, rest = s.split(" ", 1)
        if rest.strip():
            return rest.strip(), first
    return s, ""


# --------------------------------------------------------------------------
# Language entries
# --------------------------------------------------------------------------

_LANGUAGE_NAMES = [
    ("Chinese", ["chinese", "中文", "中国語", "漢語", "汉语"]),
    ("English", ["english", "英语", "英語", "英文"]),
    ("Japanese", ["japanese", "日语", "日本語", "日文"]),
    ("Korean", ["korean", "韩语", "韓国語"]),
    ("French", ["french", "法语", "フランス語"]),
    ("German", ["german", "德语", "ドイツ語"]),
    ("Spanish", ["spanish", "西班牙语", "スペイン語"]),
]
_LEVEL_PATTERNS = [
    r"JLPT\s*N[1-5]",
    r"N[1-5]\b",
    r"TOEIC\s*\d{2,3}",
    r"TOEFL\s*(?:iBT\s*)?\d{2,3}",
    r"IELTS\s*\d(?:\.\d)?",
    r"native", r"母語", r"母语", r"ネイティブ",
    r"fluent", r"流利", r"流暢", r"堪能",
    r"business", r"商务", r"業務対応可能", r"ビジネス",
    r"daily conversation", r"conversational",
    r"日常会話", r"日常会话", r"日常溝通",
    r"primary working language", r"主業務言語", r"主使用言語",
]


def _language_entries(text, lang):
    """Split a language blob into one fact per language mentioned."""
    out = []
    segments = _split_top_level(text, seps=r"[;；]")
    # A single segment may still hold several languages separated by 、/，
    # at top level (common in JP resumes) -- split further only if >1 hit.
    expanded = []
    for seg in segments:
        hits = sum(
            1 for _, aliases in _LANGUAGE_NAMES
            if any(a.lower() in seg.lower() for a in aliases)
        )
        if hits > 1:
            expanded.extend(_split_top_level(seg, seps=r"[,，、]"))
        else:
            expanded.append(seg)
    for seg in expanded:
        name = ""
        for canon, aliases in _LANGUAGE_NAMES:
            if any(a.lower() in seg.lower() for a in aliases):
                name = canon
                break
        if not name:
            continue
        levels = []
        for pat in _LEVEL_PATTERNS:
            for mm in re.finditer(pat, seg, re.I):
                val = mm.group(0)
                if val.lower() not in [x.lower() for x in levels]:
                    levels.append(val)
        out.append({
            "kind": "语言",
            "title": name,
            "org": "",
            "start": "",
            "end": "",
            "details": seg.strip(),
            "tags": ", ".join(levels),
            "lang": lang,
        })
    return out


# --------------------------------------------------------------------------
# Skill entries
# --------------------------------------------------------------------------

def _skill_entry(text, lang):
    label, body = "", text
    m = re.match(r"^([^:：]{1,30})[:：]\s*(.+)$", text, re.S)
    if m:
        label, body = m.group(1).strip(), m.group(2).strip()
    tokens = []
    for raw in _split_top_level(body):
        tok = _clean_token(raw)
        if tok and len(tok) <= 40 and tok.lower() not in [t.lower() for t in tokens]:
            tokens.append(tok)
    tags = list(tokens)
    for skill in _skills_in_text(text):
        s_low = skill.lower()
        if s_low in [t.lower() for t in tags]:
            continue
        if any(s_low in t.lower() or t.lower() in s_low for t in tags):
            continue
        tags.append(skill)
    return {
        "kind": "技能",
        "title": label.strip() or "Skills",
        "org": "",
        "start": "",
        "end": "",
        "details": text.strip(),
        "tags": ", ".join(tags),
        "lang": lang,
    }


# --------------------------------------------------------------------------
# Main parser
# --------------------------------------------------------------------------

_BULLET_RE = re.compile(r"^\s*(?:[-•·*・]|\d+[.)、])\s+")
_BOLD_RE = re.compile(r"^\s*\*\*(.+?)\*\*\s*(.*)$")


def _new_entry(kind, header, lang):
    start, end, _ = _find_dates(header)
    cleaned = _strip_dates(header)
    title, org = _split_title_org(cleaned)
    return {
        "kind": kind,
        "title": title,
        "org": org,
        "start": start,
        "end": end,
        "details": "",
        "_details": [],
        "_header": cleaned,
        "tags": "",
        "lang": lang,
    }


def _finish_entry(entry):
    details = "\n".join(entry.pop("_details")).strip()
    header = entry.pop("_header", "")
    if not details:
        # Education / certificate lines often carry everything in the header.
        details = header
    entry["details"] = details
    if not entry["title"]:
        entry["title"] = entry["org"] or header
    if entry["org"] == entry["title"]:
        entry["org"] = ""
    body = (entry["title"] + " " + entry["details"])
    entry["tags"] = ", ".join(_skills_in_text(body))
    return entry


def parse_resume_facts(text):
    """Parse raw resume text -> list of fact dicts (extract_resume_facts shape)."""
    text = text or ""
    lang = detect_language(text)
    facts = []
    section = None          # current kind, 'combined' or 'ignore'
    current = None          # current work/project/education/cert entry

    def flush():
        nonlocal current
        if current is not None:
            facts.append(_finish_entry(current))
            current = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line in ("---", "***"):
            continue
        kind = _section_kind(line)
        if kind is not None:
            flush()
            section = kind
            continue
        if section is None or section == "ignore":
            continue

        bullet = bool(_BULLET_RE.match(line))
        content = _BULLET_RE.sub("", line).strip()
        bold = _BOLD_RE.match(line)
        is_bold_header = bool(bold) and not bullet

        if section == "combined":
            # A line labelled 言語/语言/Languages is language data; a line
            # whose segments are mostly languages is too; else it is skills.
            label = content.split("：")[0].split(":")[0] if ("：" in content or ":" in content) else ""
            if _section_kind(label) == "语言" or re.search(
                    r"^(言語|语言|語学|languages?)\b", label, re.I):
                blob = content.split("：", 1)[-1].split(":", 1)[-1] if label else content
                facts.extend(_language_entries(blob if blob != content else content, lang))
            elif _language_entries(content, lang) and len(_language_entries(content, lang)) >= 2 \
                    and not _skills_in_text(content):
                facts.extend(_language_entries(content, lang))
            elif _language_entries(content, lang) and re.search(
                    r"(母語|母语|native|日常会話|日常会话|JLPT|TOEIC)", content, re.I) \
                    and len(_split_top_level(content, seps=r"[;；]")) > 1:
                facts.extend(_language_entries(content, lang))
            else:
                facts.append(_skill_entry(content, lang))
            continue

        if section == "技能":
            facts.append(_skill_entry(content, lang))
            continue

        if section == "语言":
            facts.extend(_language_entries(content, lang))
            continue

        if section == "证书":
            entry = _new_entry("证书", content, lang)
            entry["title"] = _strip_dates(content) or content
            entry["org"] = ""
            facts.append(_finish_entry(entry))
            continue

        # ---- entry-based sections: 工作经历 / 项目 / 教育 ----
        if section == "教育" and bullet and not is_bold_header:
            # Each education bullet is its own entry.
            flush()
            current = _new_entry("教育", content, lang)
            continue
        if is_bold_header:
            flush()
            header_text = bold.group(1).strip()
            rest = bold.group(2).strip()
            if rest:
                header_text = (header_text + " " + rest).strip()
            current = _new_entry(section, header_text, lang)
            continue
        if bullet:
            if current is None:
                # A lone bullet with no header (e.g. one-line project list).
                current = _new_entry(section, content, lang)
            else:
                current["_details"].append(content)
            continue
        # Plain line: a header if we have no open entry or it carries a date
        # range / bold-like structure; otherwise a detail line.
        if current is None:
            current = _new_entry(section, content, lang)
        elif _find_dates(content)[2] is not None and current["_details"]:
            flush()
            current = _new_entry(section, content, lang)
        else:
            current["_details"].append(content)

    flush()

    out = []
    for f in facts:
        if not f.get("title") or not (f.get("details") or f.get("tags")):
            continue
        out.append({k: str(f.get(k, "")) for k in
                    ("kind", "title", "org", "start", "end", "details", "tags", "lang")})
    return out


# Friendly alias.
parse_resume_text = parse_resume_facts
