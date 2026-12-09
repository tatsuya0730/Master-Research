from pathlib import Path
from lxml import etree as E
import zipfile,posixpath,json,hashlib,copy

root=Path(__file__).parent/'brier-summary'
ns={'p':'http://schemas.openxmlformats.org/presentationml/2006/main',
    'r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
    'pr':'http://schemas.openxmlformats.org/package/2006/relationships',
    'ct':'http://schemas.openxmlformats.org/package/2006/content-types'}
def resolve(part,target):
    return posixpath.normpath(target.lstrip('/') if target.startswith('/') else posixpath.join(posixpath.dirname(part),target))
def relpart(part):return posixpath.dirname(part)+'/_rels/'+posixpath.basename(part)+'.rels'
def serialize(el):return E.tostring(el,xml_declaration=True,encoding='UTF-8',standalone=True)

with zipfile.ZipFile(root/'source-v3.pptx') as original,zipfile.ZipFile(root/'table-only.pptx') as table:
    presentation=E.fromstring(original.read('ppt/presentation.xml'))
    relationships=E.fromstring(original.read('ppt/_rels/presentation.xml.rels'))
    slides=presentation.find('p:sldIdLst',ns)
    old_count=len(slides)
    target_by_id={r.get('Id'):resolve('ppt/presentation.xml',r.get('Target')) for r in relationships}
    latest=json.loads((root/'latest-index.json').read_text(encoding='utf-8'))
    insert_after=next(e['slide'] for e in latest if any((im.get('match') or '').endswith('03_enemy_actions.png') for im in e['images']))
    previous=target_by_id[slides[insert_after-1].get('{'+ns['r']+'}id')]
    previous_rels=E.fromstring(original.read(relpart(previous)))
    layout=next(resolve(previous,r.get('Target')) for r in previous_rels if r.get('Type').endswith('/slideLayout'))
    notesmaster=next(resolve('ppt/presentation.xml',r.get('Target')) for r in relationships if r.get('Type').endswith('/notesMaster'))
    newslide='ppt/slides/slide_brier_summary.xml'
    newnotes='ppt/notesSlides/notesSlide_brier_summary.xml'
    assert newslide not in original.namelist()
    source_slide='ppt/slides/slide1.xml'
    sr=E.fromstring(table.read(relpart(source_slide)))
    source_notes=None
    for r in sr:
        if r.get('Type').endswith('/slideLayout'):r.set('Target',posixpath.relpath(layout,posixpath.dirname(newslide)))
        elif r.get('Type').endswith('/notesSlide'):
            source_notes=resolve(source_slide,r.get('Target'))
            r.set('Target',posixpath.relpath(newnotes,posixpath.dirname(newslide)))
        else:raise AssertionError(r.get('Type'))
    nr=E.fromstring(table.read(relpart(source_notes)))
    for r in nr:
        if r.get('Type').endswith('/notesMaster'):dest=notesmaster
        elif r.get('Type').endswith('/slide'):dest=newslide
        else:raise AssertionError(r.get('Type'))
        r.set('Target',posixpath.relpath(dest,posixpath.dirname(newnotes)))
    rid='rIdBrierSummary'
    assert rid not in target_by_id
    relationships.append(E.Element('{'+ns['pr']+'}Relationship',Id=rid,
        Type=ns['r']+'/slide',Target=posixpath.relpath(newslide,'ppt')))
    sid=E.Element('{'+ns['p']+'}sldId',id=str(max(int(e.get('id')) for e in slides)+1))
    sid.set('{'+ns['r']+'}id',rid);slides.insert(insert_after,sid)
    ct=E.fromstring(original.read('[Content_Types].xml'))
    srcct=E.fromstring(table.read('[Content_Types].xml'))
    types={r.get('PartName'):r.get('ContentType') for r in srcct if r.tag.endswith('Override')}
    for src,dst in [(source_slide,newslide),(source_notes,newnotes)]:
        ct.append(E.Element('{'+ns['ct']+'}Override',PartName='/'+dst,ContentType=types['/'+src]))
    changes={'ppt/presentation.xml':serialize(presentation),
             'ppt/_rels/presentation.xml.rels':serialize(relationships),
             '[Content_Types].xml':serialize(ct)}
    additions={newslide:table.read(source_slide),relpart(newslide):serialize(sr),
               newnotes:table.read(source_notes),relpart(newnotes):serialize(nr)}
    with zipfile.ZipFile(root/'candidate.pptx','w',zipfile.ZIP_DEFLATED) as output:
        for info in original.infolist():output.writestr(copy.copy(info),changes.get(info.filename,original.read(info.filename)))
        for name,data in additions.items():output.writestr(name,data)
    # Verify all original slides, figures, tables, charts and notes stayed byte-identical.
    with zipfile.ZipFile(root/'candidate.pptx') as output:
        preserved=[n for n in original.namelist() if n not in changes]
        assert all(original.read(n)==output.read(n) for n in preserved)
    (root/'merge-audit.json').write_text(json.dumps({'original_slides':old_count,
        'final_slides':len(slides),'new_slide_position':insert_after+1,'unchanged_original_parts':len(preserved),
        'source_sha256':hashlib.sha256((root/'source-v3.pptx').read_bytes()).hexdigest()},indent=2),encoding='utf-8')
    print('Inserted native Brier table at slide',insert_after+1,'. Original slide contents unchanged.')
