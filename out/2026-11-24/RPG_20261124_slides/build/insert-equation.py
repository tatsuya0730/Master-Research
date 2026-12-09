from pathlib import Path
import zipfile
from lxml import etree as E
root=Path(__file__).parent/'update-v3'
src=root/'candidate.pptx'
out=root/'equation.pptx'
ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main','p':'http://schemas.openxmlformats.org/presentationml/2006/main','a14':'http://schemas.microsoft.com/office/drawing/2010/main','m':'http://schemas.openxmlformats.org/officeDocument/2006/math','w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
def node(tag,**attrs):
    p,t=tag.split(':');return E.Element('{'+ns[p]+'}'+t,{('{'+ns[k.split(':')[0]]+'}'+k.split(':')[1] if ':' in k else k):v for k,v in attrs.items()})
def run(text):
    r=node('m:r');pr=node('w:rPr');fonts=node('w:rFonts',**{'w:ascii':'Cambria Math','w:hAnsi':'Cambria Math'});pr.append(fonts);pr.append(node('w:sz',**{'w:val':'60'}));r.append(pr);t=node('m:t');t.text=text;r.append(t);return r
changed=[]
reference=zipfile.ZipFile(root.parent.parent/'deliverables'/'進捗報告_1125_実験結果更新版_v4.pptx')
preserved={n:reference.read(n) for n in reference.namelist() if n.startswith(('ppt/charts/','ppt/slides/charts/','ppt/embeddings/'))}
with zipfile.ZipFile(src) as zin,zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as zout:
    for info in zin.infolist():
        data=zin.read(info.filename)
        if info.filename in preserved:
            data=preserved.pop(info.filename)
        if info.filename=='[Content_Types].xml':
            ct=E.fromstring(data);oldct=E.fromstring(reference.read(info.filename));known={(e.tag,e.get('PartName'),e.get('Extension')) for e in ct}
            for e in oldct:
                key=(e.tag,e.get('PartName'),e.get('Extension'))
                if key not in known and (e.get('Extension') or (e.get('PartName') or '').startswith(('/ppt/charts/','/ppt/slides/charts/','/ppt/embeddings/'))):ct.append(e)
            data=E.tostring(ct,xml_declaration=True,encoding='UTF-8',standalone=True)
        if info.filename.startswith('ppt/slides/slide') and info.filename.endswith('.xml'):
            doc=E.fromstring(data)
            for sp in doc.findall('.//p:sp',ns):
                tx=sp.find('p:txBody',ns)
                if tx is None:continue
                text=''.join(tx.itertext())
                if 'exp[−(a + bz)]' not in text:continue
                for para in tx.findall('a:p',ns):tx.remove(para)
                para=node('a:p');pp=node('a:pPr',algn='ctr');para.append(pp)
                am=E.Element('{'+ns['a14']+'}m',nsmap={'a14':ns['a14'],'m':ns['m'],'w':ns['w']});omp=node('m:oMathPara');om=node('m:oMath')
                acc=node('m:acc');ap=node('m:accPr');ap.append(node('m:chr',**{'m:val':'̂'}));acc.append(ap);ae=node('m:e');ae.append(run('p'));acc.append(ae);om.append(acc);om.append(run(' = '))
                frac=node('m:f');num=node('m:num');num.append(run('1'));den=node('m:den');den.append(run('1 + exp[−(a + bz)]'));frac.extend([num,den]);om.append(frac);omp.append(om);am.append(omp);para.append(am);para.append(node('a:endParaRPr',lang='ja-JP',sz='3000'));tx.append(para)
                # Give the built-up fraction enough room.
                off=sp.find('p:spPr/a:xfrm/a:off',ns);ext=sp.find('p:spPr/a:xfrm/a:ext',ns)
                if off is not None:off.set('y',str(round(440*9525)))
                if ext is not None:ext.set('cy',str(round(110*9525)))
                changed.append(info.filename)
            data=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
        zout.writestr(info,data)
    for name,data in preserved.items():zout.writestr(name,data)
assert len(changed)==1,changed
print('Inserted editable Office equation:',changed[0])

