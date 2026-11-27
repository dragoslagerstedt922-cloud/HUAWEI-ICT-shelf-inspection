from pathlib import Path
from zipfile import ZipFile
import pypdfium2 as pdf
from PIL import Image, ImageChops
from docx import Document

root=Path(__file__).resolve().parents[1]
d=pdf.PdfDocument(root/'work/recap-check.pdf')
out=root/'work/recap_render'
changed=[]
for i,p in enumerate(d):
    f=out/('page-'+str(i+1)+'.png')
    new=p.render(scale=1.3).to_pil().convert('RGB')
    old=Image.open(f).convert('RGB')
    if old.size!=new.size or ImageChops.difference(old,new).getbbox():
        changed.append(i+1)
    new.save(f)
print('pages',len(d),'changed pages',changed)
file=next((root/'outputs').glob('*20261112.docx'))
assert ZipFile(file).testzip() is None
doc=Document(file)
print('tables',len(doc.tables),'size',file.stat().st_size)
