"""Session-bound, version-pinned individual proposal decisions; never clinical signoff."""
from contextlib import closing
from pathlib import Path
from functools import lru_cache
import hashlib
import json
from fastapi import HTTPException,Request
from fastapi.responses import JSONResponse, Response
from .recall_dev import canonical,digest,StudyScope,_Kit
from .nomination_compat import diagnostic_activity_report,read_recipe
from .no_bc_diagnostic import load_routes

def selected_forms(row, choice):
    allowed=row["approvable_forms"]
    if choice is None and row["tier"]=="BC" and len(allowed)==len(row["forms"])==1:
        choice=list(allowed)
    if (not isinstance(choice,list) or not choice or
        not all(isinstance(x,str) and x in allowed for x in choice) or len(set(choice))!=len(choice)):
        raise HTTPException(409,"Individually select supported nominated catalogue forms")
    return sorted(choice)

def file_hash(path):
    h=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()

def _stable_xlsx(buffer):
    """Normalize generated OOXML packaging, never worksheet contents."""
    from io import BytesIO
    from xml.etree.ElementTree import fromstring, tostring
    from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

    core_name='docProps/core.xml'
    result=BytesIO()
    with ZipFile(buffer) as source, ZipFile(result,'w',compression=ZIP_DEFLATED,compresslevel=6) as out:
        names=source.namelist()
        if core_name not in names or len(names)!=len(set(names)):
            raise ValueError('Unexpected generated workbook structure')
        for name in sorted(names):
            data=source.read(name)
            if name==core_name:
                root=fromstring(data)
                for prop in ('created','modified'):
                    fields=root.findall(f'{{http://purl.org/dc/terms/}}{prop}')
                    if len(fields)!=1:
                        raise ValueError('Unexpected generated workbook timestamp properties')
                    fields[0].text='2000-01-01T00:00:00Z'
                # The xsi:type QName uses the dcterms prefix as a value, so
                # retain that namespace explicitly when serializing.
                namespaces={
                    'cp':'http://schemas.openxmlformats.org/package/2006/metadata/core-properties',
                    'dc':'http://purl.org/dc/elements/1.1/',
                    'dcterms':'http://purl.org/dc/terms/',
                    'xsi':'http://www.w3.org/2001/XMLSchema-instance',
                }
                # Avoid globally changing ElementTree's process-wide prefix registry.
                # Re-emit the known dcterms XPath element with an explicit namespace
                # declaration for the original QName-valued xsi:type attribute.
                root.set('xmlns:dcterms',namespaces['dcterms'])
                data=tostring(root,encoding='utf-8')
            member=ZipInfo(name,date_time=(2000,1,1,0,0,0))
            member.create_system=3
            member.external_attr=0o600 << 16
            out.writestr(member,data,compress_type=ZIP_DEFLATED,compresslevel=6)
    return result.getvalue()


def _approved_xlsx(report):
    from io import BytesIO
    from openpyxl import Workbook
    from .export import CORE, SHEETS, _add_sheet

    book=Workbook()
    book.remove(book.active)
    metadata={k:v for k,v in report.items() if k not in {'artifacts','unresolved','reviewed_links'}}
    metadata['notice']='Reviewed design projection only; not clinical or sponsor approval.'
    _add_sheet(book,'Metadata',('key','value'),[{'key':k,'value':v} for k,v in sorted(metadata.items())])
    for family,title in SHEETS.items():
        rows=report['artifacts'][family]
        fields=set().union(*(set(r) for r in rows))
        _add_sheet(book,title,(*CORE,*sorted(fields-set(CORE))),rows)
    if 'reviewed_links' in report:
        for key,title in (('crf_rows','Reviewed CRF'),('schedule_rows','Schedule Candidates')):
            rows=report['reviewed_links'][key]
            cols=tuple(sorted(set().union(*(set(r) for r in rows)))) or ('id',)
            _add_sheet(book,title,cols,rows)
    _add_sheet(book,'Unresolved',('family','row_id','code'),report['unresolved'])
    buffer=BytesIO()
    book.save(buffer)
    return _stable_xlsx(buffer)


def attach(app,catalog,access,config,db_open,valid_text):
    allow=set(config['studies']) if config else set()
    if config:
        if file_hash(config['kit'])!=config['kit_sha256']:raise ValueError('Selected kit digest mismatch')
        def read(key,load):
            if isinstance(config[key],dict):return config[key]  # constructor already validated the original pinned bytes
            with open(config[key],'rb') as f:return load(f.read(65537),config[key+'_sha256'])
        recipe=read('recipe',read_recipe); routes=read('routes',load_routes)
        kit=_Kit(Path(config['kit']))
        known={s['id']+':'+v for s in catalog.list()['studies'] if s['source']=='private_participant_kit' for v in s['versions']}
        if not allow or not allow<=known:raise ValueError('Select explicit participant study versions')

    @lru_cache(maxsize=12)
    def prepared(study,version):
        private=study+':'+version in allow
        src,lib,_,_=catalog._inputs(study,version)
        source_pin=digest(canonical(src))
        acts=src['study']['versions'][0]['studyDesigns'][0]['activities']
        if private:
            ds,_=diagnostic_activity_report(src,kit.library(),recipe,scope=StudyScope(study,version),routes=routes,include_class=True)
        else:
            concepts={b['id']:b['name'] for b in src['study']['versions'][0]['biomedicalConcepts']}
            ds=[]
            for ix,a in enumerate(acts):
                opts=[c for c in lib['collection'] if c.get('concept') in {concepts[b] for b in a.get('biomedicalConceptIds',[])}]
                ds.append(dict(activity_id=a['id'],forms=sorted({o['form_oid'] for o in opts}),tier='BC' if opts else 'PENDING',why='Synthetic catalogue concept match' if opts else 'No source-supported nomination',alternatives=[],citation=None,source_activity=f'/study/versions/0/studyDesigns/0/activities/{ix}'))
        catalogue_ids=set(kit.library()) if private else {r.get('form_oid') for r in lib['collection']}
        rows=[]
        for a,d in zip(acts,ds,strict=True):
            refs=[d['source_activity']]; cite=d.get('citation')
            row=dict(activity_id=a['id'],name=a['name'],forms=d['forms'],tier=d['tier'],alternatives=d['alternatives'],source_refs=refs,citation=cite,why=d['why'],can_approve=bool(d['forms']),clinical_signoff=False)
            eligible=sorted({f for f in d['forms'] if f in catalogue_ids and not f.startswith(('NEW:','proposed-form-'))}) if d['tier']!='PENDING' else []
            row.update(approvable_forms=eligible, can_approve=bool(eligible),
                       selection_required=d['tier']!='BC' or len(eligible)!=1 or len(d['forms'])!=1)
            row['proposal_sha256']=digest(canonical([study,version,source_pin,row]))
            rows.append(row)
        return src,source_pin,rows

    with closing(db_open(access.root)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS proposal_history(workspace TEXT,study TEXT,version TEXT,proposal TEXT,revision INTEGER,state TEXT,reason TEXT,reviewer TEXT,PRIMARY KEY(workspace,study,version,proposal,revision))')
        if "selection" not in {r[1] for r in db.execute("PRAGMA table_info(proposal_history)")}:
            db.execute("ALTER TABLE proposal_history ADD COLUMN selection TEXT")


    def view(db,a,s,v):
        catalog._unchanged()
        if s+':'+v not in allow and (s,v) in catalog._members:raise HTTPException(403)
        src,pin,base=prepared(s,v)
        values={p:(rev,st,why,user,sel) for p,rev,st,why,user,sel in db.execute('SELECT proposal,revision,state,reason,reviewer,selection FROM proposal_history WHERE workspace=? AND study=? AND version=? ORDER BY revision',(a['workspace'],s,v))}
        result=[]
        for r in base:
            rev,st,why,user,encoded=values.get(r['proposal_sha256'],(0,'pending','','',None))
            chosen=json.loads(encoded) if encoded else []
            if st=='approved' and (not chosen or not set(chosen)<=set(r['approvable_forms'])):st='pending';chosen=[]
            result.append(dict(r,selected_forms=chosen,revision=rev,state=st,reason=why,reviewer=user))
        vers=src['study']['versions'][0]
        identifier=vers.get('studyIdentifiers') or []
        sid=identifier[0].get('text') if identifier else None
        return dict(study=s,version=v,source_study=sid or src['study'].get('name') or src['study']['id'],source_version=vers['versionIdentifier'],source_sha256=pin,proposals=result)

    def snapshot(v):
        return dict(schema='decision-snapshot/1',study=v['source_study'],version=v['source_version'],source_sha256=v['source_sha256'],decisions=[dict({k:r[k] for k in ('activity_id','state','reviewer','revision','proposal_sha256','reason','source_refs')}, forms=r['selected_forms'] if r['state']=='approved' else []) for r in v['proposals']])

    @app.get('/shared/{study}/{version}/proposals')
    def proposals(study:str,version:str,req:Request):
        a=access.authorize(req,study,version)
        with closing(db_open(access.root)) as db:return view(db,a,study,version)

    @app.post('/shared/{study}/{version}/proposal-decision')
    async def decide(study:str,version:str,req:Request):
        a=access.authorize(req,study,version,write=True)
        if req.headers.get('content-type','').split(';')[0]!='application/json':raise HTTPException(415)
        data=bytearray()
        async for chunk in req.stream():
            if len(data)+len(chunk)>16384:raise HTTPException(413)
            data.extend(chunk)
        def pairs(kv):
            if len(kv)!=len(dict(kv)):raise ValueError()
            return dict(kv)
        try:b=json.loads(data,object_pairs_hook=pairs)
        except (ValueError,RecursionError):raise HTTPException(400)
        if not isinstance(b,dict) or (set(b)-{'selected_forms'})!={'activity_id','proposal_sha256','revision','state','reason'} or not all(valid_text(b[k]) for k in ('activity_id','proposal_sha256','reason','state')) or not b['reason'].strip() or b['state'] not in ('approved','rejected','pending') or type(b['revision']) is not int:raise HTTPException(400)
        with closing(db_open(access.root)) as db,db:
            db.execute('BEGIN IMMEDIATE')
            data=view(db,a,study,version);row=next((r for r in data['proposals'] if r['activity_id']==b['activity_id']),None)
            if not row or row['proposal_sha256']!=b['proposal_sha256'] or row['revision']!=b['revision']:raise HTTPException(409,'Source or revision changed')
            if b['state']=='approved' and not row['can_approve']:raise HTTPException(409,'Pending proposal has no form')
            if b['state']!='approved' and 'selected_forms' in b:raise HTTPException(400)
            selection=selected_forms(row,b.get('selected_forms')) if b['state']=='approved' else []
            db.execute('INSERT INTO proposal_history (workspace,study,version,proposal,revision,state,reason,reviewer,selection) VALUES (?,?,?,?,?,?,?,?,?)',(a['workspace'],study,version,row['proposal_sha256'],row['revision']+1,b['state'],b['reason'],a['user'],json.dumps(selection)))
            return dict(row,selected_forms=selection,revision=row['revision']+1,reviewer=a['user'],reason=b['reason'],state=b['state'])

    @app.get('/shared/{study}/{version}/decision-snapshot')
    def get_snapshot(study:str,version:str,req:Request):
        a=access.authorize(req,study,version)
        with closing(db_open(access.root)) as db:s=snapshot(view(db,a,study,version))
        return {'snapshot':s,'sha256':digest(canonical(s))}

    @app.get('/shared/{study}/{version}/approved-artifacts')
    def artifacts(study:str,version:str,snapshot_sha256:str,req:Request,
                  generation_sha256:str|None=None,preview:bool=False,format:str='json'):
        from .review_generation import generate_reviewed_artifacts
        a=access.authorize(req,study,version)
        if (format not in {'json','xlsx'} or
            (preview and (generation_sha256 is not None or format!='json')) or
            (not preview and generation_sha256 is None)):
            raise HTTPException(422,'Use preview=true, or supply a generation pin and supported format')
        with closing(db_open(access.root)) as db,db:
            db.execute('BEGIN')
            snap=snapshot(view(db,a,study,version))
            if digest(canonical(snap))!=snapshot_sha256:
                raise HTTPException(409,'Activity review changed')
            build=catalog.build(study,version)
            queue=access.store(a).queue(build)
            records=sorted(queue['rows'],key=lambda r:(r['family'],r['row_id']))
            approved=[{k:r['record'][k] for k in ('family','row_id','binding','reviewer')}
                      for r in records if r['state']=='accepted' and not r['blockers']]
            approvals=dict(schema='artifact-row-snapshot/1',build_id=queue['build_id'],rows=approved)
            approval_pin=digest(canonical(approvals))
            technical_pin=digest(canonical(dict(build_id=queue['build_id'],rows=[{
                k:r[k] for k in ('family','row_id','state','expected_token','blockers')
            } for r in records])))
            src,_,_=prepared(study,version)
            out=generate_reviewed_artifacts(src,build,snap,snapshot_sha256=snapshot_sha256,
                row_approvals=approvals,row_approvals_sha256=approval_pin)
            generation=digest(canonical(['approved-download/1',a['workspace'],study,version,technical_pin,out]))
            if not preview and generation!=generation_sha256:
                raise HTTPException(409,'Technical review or generation changed')
            out.update(generation_sha256=generation,technical_evidence_sha256=technical_pin)
        headers={'Cache-Control':'private, no-store','X-Generation-SHA256':generation}
        if preview:return JSONResponse(out,headers=headers)
        headers['Content-Disposition']=f'attachment; filename="reviewed-draft.{format}"'
        if format=='xlsx':
            try:
                content=_approved_xlsx(out)
            except ValueError:
                raise HTTPException(422,'Reviewed artifact values cannot be represented losslessly in XLSX')
            return Response(content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                            headers=headers)
        return JSONResponse(out,headers=headers)

    from .proposal_amend_service import attach as attach_amendment
    attach_amendment(app,catalog,access,db_open,view)
