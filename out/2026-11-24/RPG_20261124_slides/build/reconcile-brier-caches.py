from pathlib import Path
import sys,zipfile,copy,json
from decimal import Decimal
from lxml import etree as E
sys.path.insert(0,'C:/Users/tatsu/.codex/plugins/cache/openai-primary-runtime/presentations/26.1116.12020/skills/presentations/container_tools')
import native_quantitative_chart_gate as gate
root=Path(__file__).parent/'brier-summary'
ns=gate.NS
changed={};count=0;maxdiff=Decimal(0)
with zipfile.ZipFile(root/'candidate.pptx') as z:
    types=gate._content_types(z)
    for part,kind in types.items():
        if kind!=gate.CHART_CONTENT_TYPE:continue
        doc=E.fromstring(z.read(part));external=doc.find('c:externalData',ns)
        if external is None:continue
        rels=gate._relationships(z,part)
        target=rels[external.get('{'+ns['r']+'}id')]['target']
        workbook=gate._workbook_cells(z,target)
        touched=False
        for reference in doc.findall('.//c:numRef',ns):
            formula=reference.find('c:f',ns).text
            cells=gate._referenced_cells(workbook,formula,label='preserved original chart')
            pts=reference.findall('c:numCache/c:pt',ns)
            assert len(pts)==len(cells)
            for point in pts:
                cell=cells[int(point.get('idx'))];value=point.find('c:v',ns)
                assert cell.kind=='number'
                delta=abs(Decimal(value.text)-cell.value)
                assert delta<=Decimal('1e-12'),(part,formula,delta)
                if delta:
                    maxdiff=max(maxdiff,delta);count+=1;touched=True
                    value.text=format(cell.value,'f')
        if touched:changed[part]=E.tostring(doc,xml_declaration=True,encoding='UTF-8',standalone=True)
    with zipfile.ZipFile(root/'candidate-reconciled.pptx','w',zipfile.ZIP_DEFLATED) as out:
        for info in z.infolist():out.writestr(copy.copy(info),changed.get(info.filename,z.read(info.filename)))
(root/'cache-audit.json').write_text(json.dumps({'cache_parts':len(changed),'numeric_values':count,'maximum_difference':str(maxdiff),'source_workbooks_unchanged':True},indent=2),encoding='utf-8')
print('Reconciled Excel decimal precision:',count,'values; maximum difference',maxdiff)
