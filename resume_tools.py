import io
import json
import re
import html
from pathlib import Path
from docx import Document
from docx.shared import Pt
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, ListFlowable, ListItem


def parse_uploaded_file(uploaded):
    name=uploaded.name.lower()
    raw=uploaded.getvalue()
    if name.endswith('.pdf'):
        reader=PdfReader(io.BytesIO(raw))
        return '\n'.join((p.extract_text() or '') for p in reader.pages).strip()
    if name.endswith('.docx'):
        d=Document(io.BytesIO(raw))
        return '\n'.join(p.text for p in d.paragraphs if p.text.strip()).strip()
    if name.endswith(('.txt','.md')):
        return raw.decode('utf-8',errors='ignore').strip()
    raise ValueError('暂不支持该文件类型')


def safe_filename(s):
    s=re.sub(r'[<>:"/\\|?*\x00-\x1F]+','_',s or '')
    s=re.sub(r'\s+','_',s).strip('._ ')
    return s[:90] or 'Resume'


def _bullet_lines(text):
    out=[]
    for line in (text or '').splitlines():
        x=line.strip().lstrip('-•* ')
        if x: out.append(x)
    return out


def resume_docx_bytes(profile, job, selected, language, summary='', rewritten=None):
    rewritten=rewritten or {}
    d=Document()
    d.styles['Normal'].font.size=Pt(10)
    d.add_heading(profile.get('display_name') or 'Candidate',0)
    contact=' | '.join(x for x in [profile.get('email',''),profile.get('phone','')] if x)
    if contact: d.add_paragraph(contact)
    target={'English':'Target','中文':'目标岗位','日本語':'応募職種'}.get(language,'Target')
    d.add_paragraph(f"{target}: {job.get('title','')} · {job.get('company','')}")
    if summary:
        h={'English':'Professional Summary','中文':'个人概述','日本語':'職務要約'}.get(language,'Professional Summary')
        d.add_heading(h,level=1); d.add_paragraph(summary)
    for e in selected:
        d.add_heading(f"{e.get('kind','')} · {e.get('title','')}",level=1)
        meta=' | '.join(x for x in [e.get('org',''),e.get('start',''),e.get('end','')] if x)
        if meta: d.add_paragraph(meta)
        lines=rewritten.get(str(e.get('id')),[]) or _bullet_lines(e.get('details',''))
        for line in lines:
            d.add_paragraph(line,style='List Bullet')
    b=io.BytesIO(); d.save(b); return b.getvalue()


def resume_pdf_bytes(profile, job, selected, language, summary='', rewritten=None):
    rewritten=rewritten or {}
    b=io.BytesIO()
    font='Helvetica'
    if language=='日本語':
        try: pdfmetrics.registerFont(UnicodeCIDFont('HeiseiMin-W3')); font='HeiseiMin-W3'
        except Exception: pass
    elif language=='中文':
        try: pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light')); font='STSong-Light'
        except Exception: pass
    styles=getSampleStyleSheet()
    base=ParagraphStyle('Base',parent=styles['BodyText'],fontName=font,fontSize=9.5,leading=13,spaceAfter=4)
    h1=ParagraphStyle('H1',parent=base,fontSize=17,leading=21,spaceAfter=6)
    h2=ParagraphStyle('H2',parent=base,fontSize=11.5,leading=15,spaceBefore=6,spaceAfter=4)
    doc=SimpleDocTemplate(b,pagesize=A4,rightMargin=18*mm,leftMargin=18*mm,topMargin=16*mm,bottomMargin=16*mm)
    esc=lambda x: html.escape(str(x or ''))
    story=[Paragraph(esc(profile.get('display_name') or 'Candidate'),h1)]
    contact=' | '.join(x for x in [profile.get('email',''),profile.get('phone','')] if x)
    if contact: story.append(Paragraph(esc(contact),base))
    story.append(Paragraph(esc(f"{job.get('title','')} · {job.get('company','')}"),base)); story.append(Spacer(1,5))
    if summary:
        story += [Paragraph(esc({'English':'Professional Summary','中文':'个人概述','日本語':'職務要約'}.get(language,'Summary')),h2),Paragraph(esc(summary),base)]
    for e in selected:
        story.append(Paragraph(esc(f"{e.get('kind','')} · {e.get('title','')}"),h2))
        meta=' | '.join(x for x in [e.get('org',''),e.get('start',''),e.get('end','')] if x)
        if meta: story.append(Paragraph(esc(meta),base))
        lines=rewritten.get(str(e.get('id')),[]) or _bullet_lines(e.get('details',''))
        if lines:
            story.append(ListFlowable([ListItem(Paragraph(esc(x),base)) for x in lines],bulletType='bullet',leftIndent=14))
    doc.build(story)
    return b.getvalue()
