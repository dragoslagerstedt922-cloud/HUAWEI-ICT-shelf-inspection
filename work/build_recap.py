from pathlib import Path
import re
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

base=Path(__file__).resolve().parents[1]
doc=Document()
sec=doc.sections[0]
sec.page_width=Cm(21);sec.page_height=Cm(29.7)
sec.top_margin=sec.bottom_margin=Cm(1.7)
sec.left_margin=sec.right_margin=Cm(2)
sec.footer_distance=Cm(.8)
for name in ['Normal','Title','Subtitle','Heading 1','Heading 2']:
    st=doc.styles[name]
    st.font.name='Microsoft YaHei'
    st.font.color.rgb=RGBColor(0,0,0)
    st._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
for name,size in [('Normal',10),('Title',24),('Subtitle',12),('Heading 1',17),('Heading 2',12)]:
    doc.styles[name].font.size=Pt(size)
normal=doc.styles['Normal'].paragraph_format
normal.space_after=Pt(5);normal.line_spacing=1.12
for name in ['Heading 1','Heading 2']:
    pf=doc.styles[name].paragraph_format
    pf.space_before=Pt(10);pf.space_after=Pt(6);pf.keep_with_next=True
footer=sec.footer.paragraphs[0]
footer.alignment=2
r=footer.add_run('第 ');r.font.size=Pt(9)
f=OxmlElement('w:fldSimple');f.set(qn('w:instr'),'PAGE');footer._p.append(f)
footer.add_run(' 页').font.size=Pt(9)

def txt(t,style=None):
    p=doc.add_paragraph(t,style=style)
    return p

def add_table(rows):
    n=len(rows[0]);t=doc.add_table(rows=0,cols=n);t.autofit=False
    widths=([4.0,13.0] if n==2 else [4,4,9])
    for col,w in zip(t.columns,widths):col.width=Cm(w)
    for ri,row in enumerate(rows):
        cells=t.add_row().cells
        for ci,(cell,text) in enumerate(zip(cells,row)):
            cell.width=Cm(widths[ci]);cell.vertical_alignment=1
            pr=cell._tc.get_or_add_tcPr()
            borders=OxmlElement('w:tcBorders')
            for edge in ['top','bottom','left','right']:
                e=OxmlElement('w:'+edge)
                for k,v in [('val','single'),('sz','4'),('color','D9D9D9')]:e.set(qn('w:'+k),v)
                borders.append(e)
            pr.append(borders)
            margins=OxmlElement('w:tcMar')
            for edge,v in [('top','65'),('bottom','65'),('left','95'),('right','95')]:
                e=OxmlElement('w:'+edge);e.set(qn('w:w'),v);e.set(qn('w:type'),'dxa');margins.append(e)
            pr.append(margins)
            shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E5EDF5' if ri==0 else 'FFFFFF');pr.append(shade)
            p=cell.paragraphs[0];p.paragraph_format.space_after=Pt(0);p.paragraph_format.line_spacing=1.12
            r=p.add_run(text);r.font.size=Pt(9);r.bold=ri==0
        trpr=t.rows[-1]._tr.get_or_add_trPr();trpr.append(OxmlElement('w:cantSplit'))
        if ri==0:trpr.append(OxmlElement('w:tblHeader'))
    p=doc.add_paragraph();p.paragraph_format.space_after=Pt(0);p.paragraph_format.line_spacing=1

pages=(base/'work/recap.md').read_text(encoding='utf-8').split('===PAGE===')
for pi,page in enumerate(pages):
    start_paragraph=len(doc.paragraphs)
    lines=page.strip().splitlines();i=0
    while i<len(lines):
        line=lines[i]
        if line.startswith('# '):txt(line[2:],'Title')
        elif line.startswith('## '):txt(line[3:],'Heading 1')
        elif line.startswith('### '):txt(line[4:],'Heading 2')
        elif line.startswith('```'):
            block=[];i+=1
            while i<len(lines) and not lines[i].startswith('```'):
                block.append(lines[i]);i+=1
            for j,code in enumerate(block):
                p=doc.add_paragraph();pf=p.paragraph_format
                pf.space_before=Pt(0);pf.space_after=Pt(0);pf.line_spacing=1.05
                pf.keep_with_next=j<len(block)-1
                r=p.add_run(code or ' ');r.font.name='Consolas';r.font.size=Pt(8.6)
                r._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
            p=doc.add_paragraph();p.paragraph_format.space_after=Pt(0)
        elif line.startswith('|'):
            rows=[]
            while i<len(lines) and lines[i].startswith('|'):
                if not re.match(r'^\|[\s:|\-]+$',lines[i]):rows.append([x.strip() for x in lines[i].strip('|').split('|')])
                i+=1
            add_table(rows);continue
        elif line.strip():
            p=txt(line)
            if line.startswith('https://'):
                p.runs[0].font.size=Pt(8.7)
                p.paragraph_format.space_after=Pt(3)
        i+=1
    if pi:doc.paragraphs[start_paragraph].paragraph_format.page_break_before=True
doc.core_properties.title='货架巡检Agent开发进程与操作说明'
doc.core_properties.subject='阶段复盘与操作手册 截至2026年11月12日'
doc.core_properties.author=''
for root in [doc.styles.element, doc.element]:
    for border in list(root.iter(qn('w:pBdr'))):
        border.getparent().remove(border)
for p in doc.paragraphs:
    if p.style.name=='Title':
        borders=OxmlElement('w:pBdr')
        for edge in ['top','bottom','left','right']:
            item=OxmlElement('w:'+edge);item.set(qn('w:val'),'nil');borders.append(item)
        p._p.get_or_add_pPr().append(borders)
out=base/'outputs/货架巡检Agent开发进程与操作说明_20261112.docx'
doc.save(out)
print(out.name)
print('planned pages:',len(pages),'paragraphs:',len(doc.paragraphs),'tables:',len(doc.tables))
