from pathlib import Path
import re
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

base = Path(__file__).resolve().parents[1]
source = base/'outputs/08-零售主题单人实施路线.md'
out = base/'outputs/货架缺货核验与补货协同Agent 单人实施路线.docx'
doc = Document()
sec = doc.sections[0]
sec.page_height, sec.page_width = Cm(29.7), Cm(21)
sec.top_margin = sec.bottom_margin = Cm(1.9)
sec.left_margin = sec.right_margin = Cm(2)
for name in ['Normal','Title','Subtitle','Heading 1','Heading 2']:
    s = doc.styles[name]
    s.font.name = 'Microsoft YaHei'
    s._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
    s.font.color.rgb = RGBColor(0,0,0)
normal = doc.styles['Normal']
normal.font.size = Pt(10.5)
normal.paragraph_format.line_spacing = 1.2
normal.paragraph_format.space_after = Pt(6)
for name,size in [('Title',23),('Heading 1',15),('Heading 2',12)]:
    doc.styles[name].font.size=Pt(size)
doc.styles['Heading 1'].paragraph_format.space_before=Pt(14)
doc.styles['Heading 1'].paragraph_format.space_after=Pt(7)

def clean(t):
    return t.replace('**','').replace('`','')

def add_text(t,style=None):
    p=doc.add_paragraph(style=style)
    for i,part in enumerate(re.split(r'(\*\*.*?\*\*|`[^`]+`)',t)):
        r=p.add_run(clean(part))
        if part.startswith('**'):r.bold=True
        if part.startswith('`'):r.font.name='Consolas'
    return p

def table(rows):
    n=len(rows[0]); t=doc.add_table(rows=0, cols=n)
    widths = [2.8,3.4,4.4,6.4] if n==4 else [5,9,3]
    t.autofit=False
    for c,w in zip(t.columns,widths):c.width=Cm(w)
    for ri,row in enumerate(rows):
        cells=t.add_row().cells
        for ci,(c,txt) in enumerate(zip(cells,row)):
            c.width=Cm(widths[ci]); c.vertical_alignment=1
            tcpr=c._tc.get_or_add_tcPr()
            borders=OxmlElement('w:tcBorders')
            for edge in ['top','left','bottom','right']:
                el=OxmlElement('w:'+edge);el.set(qn('w:val'),'single');el.set(qn('w:sz'),'4');el.set(qn('w:color'),'D9D9D9');borders.append(el)
            tcpr.append(borders)
            shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E7EDF3' if ri==0 else 'FFFFFF');tcpr.append(shade)
            p=c.paragraphs[0];p.paragraph_format.space_before=Pt(4);p.paragraph_format.space_after=Pt(4)
            p.paragraph_format.line_spacing=1.1
            r=p.add_run(clean(txt));r.font.size=Pt(9);r.bold=ri==0
        trpr=t.rows[-1]._tr.get_or_add_trPr()
        nr=OxmlElement('w:cantSplit');trpr.append(nr)
        if ri==0:trpr.append(OxmlElement('w:tblHeader'))
    doc.add_paragraph().paragraph_format.space_after=Pt(0)

lines=source.read_text(encoding='utf-8').splitlines()
i=0
while i<len(lines):
    line=lines[i]
    if line.startswith('# '):
        doc.add_paragraph('货架缺货核验与补货协同Agent',style='Title')
        doc.add_paragraph('单人实施与学习路线',style='Subtitle')
        add_text('从现有YOLO模型出发，逐步完成接口、业务规则、AgentArts编排和运行验证。先在本机跑通，再按实际需要部署。')
    elif line.startswith('## '):
        title=re.sub(r'^\d+\.\s*','',line[3:])
        title=re.sub(r'[：:？?（）()]',' ',title).strip()
        doc.add_paragraph(title,style='Heading 1')
    elif line.startswith('```'):
        block=[];i+=1
        while i<len(lines) and not lines[i].startswith('```'):
            block.append(lines[i]);i+=1
        for txt in block:
            p=doc.add_paragraph()
            p.paragraph_format.space_after=Pt(0)
            p.paragraph_format.line_spacing=1.05
            p.paragraph_format.keep_with_next=txt!=block[-1]
            r=p.add_run(txt or ' ');r.font.name='Consolas';r.font.size=Pt(9)
            r._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
    elif line.startswith('|'):
        rows=[]
        while i<len(lines) and lines[i].startswith('|'):
            if not re.match(r'^\|[\s:|\-]+$',lines[i]):rows.append([c.strip() for c in lines[i].strip('|').split('|')])
            i+=1
        table(rows);continue
    elif line.startswith('- '):
        add_text('• '+line[2:])
    elif line.strip():add_text(line)
    i+=1
doc.core_properties.title='货架缺货核验与补货协同Agent 单人实施路线'
doc.core_properties.author=''
doc.save(out)
print(out)
