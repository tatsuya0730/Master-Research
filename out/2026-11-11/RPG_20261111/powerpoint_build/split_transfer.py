"""Split the validated six-slide package for the live tool's 50k command limit."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree import ElementTree as ET
import posixpath

root = Path(__file__).resolve().parent
source = root.parent / 'powerpoint' / 'RPG_20261111_追加スライド.pptx'
ns = {'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
with ZipFile(source) as archive:
    files = {n: archive.read(n) for n in archive.namelist()}
for part, selected in [(1, {1, 2}), (2, {3, 4}), (3, {5, 6})]:
    deleted = set()
    presentation = ET.fromstring(files['ppt/presentation.xml'])
    rels = ET.fromstring(files['ppt/_rels/presentation.xml.rels'])
    relation_by_id = {r.attrib['Id']: r for r in rels}
    slides = presentation.find('p:sldIdLst', ns)
    for i, slide in enumerate(list(slides), 1):
        if i in selected:
            continue
        rid = slide.attrib['{'+ns['r']+'}id']
        relation = relation_by_id[rid]
        target = posixpath.normpath(posixpath.join('ppt', relation.attrib['Target'])).lstrip('/')
        if target.startswith('ppt/ppt/'):
            target = target[4:]
        deleted.add(target)
        relation_path = posixpath.join(posixpath.dirname(target), '_rels', posixpath.basename(target)+'.rels')
        if relation_path in files:
            deleted.add(relation_path)
            slide_rels = ET.fromstring(files[relation_path])
            for item in slide_rels:
                if item.attrib.get('Type', '').endswith('/notesSlide'):
                    note = posixpath.normpath(posixpath.join(posixpath.dirname(target), item.attrib['Target'])).lstrip('/')
                    deleted.add(note)
                    deleted.add(posixpath.join(posixpath.dirname(note), '_rels', posixpath.basename(note)+'.rels'))
        slides.remove(slide)
        rels.remove(relation)
    types = ET.fromstring(files['[Content_Types].xml'])
    for item in list(types):
        if item.attrib.get('PartName', '').lstrip('/') in deleted:
            types.remove(item)
    replacements = {'ppt/presentation.xml': ET.tostring(presentation, encoding='utf-8', xml_declaration=True),
                    'ppt/_rels/presentation.xml.rels': ET.tostring(rels, encoding='utf-8', xml_declaration=True),
                    '[Content_Types].xml': ET.tostring(types, encoding='utf-8', xml_declaration=True)}
    destination = root / f'transfer-{part}.pptx'
    with ZipFile(destination, 'w', compression=ZIP_DEFLATED, compresslevel=9) as out:
        for name, data in files.items():
            if name not in deleted:
                out.writestr(name, replacements.get(name, data))
    assert destination.stat().st_size * 4 / 3 + 1500 < 50000
    print(destination.name, destination.stat().st_size, 'bytes')
