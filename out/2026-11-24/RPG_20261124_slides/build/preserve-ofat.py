from pathlib import Path
import zipfile
from lxml import etree as E
root=Path(__file__).parent/'ofat'
with zipfile.ZipFile(root/'source-v3.pptx') as original:
    preserved={n:original.read(n) for n in original.namelist() if n.startswith(('ppt/slides/charts/','ppt/charts/','ppt/embeddings/'))}
    oldct=E.fromstring(original.read('[Content_Types].xml'))
    with zipfile.ZipFile(root/'candidate.pptx') as zin,zipfile.ZipFile(root/'preserved.pptx','w',zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data=zin.read(info.filename)
            if info.filename in preserved:data=preserved.pop(info.filename)
            if info.filename=='[Content_Types].xml':
                ct=E.fromstring(data);known={(e.tag,e.get('PartName'),e.get('Extension')) for e in ct}
                for e in oldct:
                    key=(e.tag,e.get('PartName'),e.get('Extension'))
                    if key not in known and (e.get('Extension') or (e.get('PartName') or '').startswith(('/ppt/slides/charts/','/ppt/charts/','/ppt/embeddings/'))):ct.append(e)
                data=E.tostring(ct,xml_declaration=True,encoding='UTF-8',standalone=True)
            zout.writestr(info,data)
        for n,data in preserved.items():zout.writestr(n,data)
print('Preserved source chart workbooks')
