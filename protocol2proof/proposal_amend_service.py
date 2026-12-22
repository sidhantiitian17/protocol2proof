"""Read-only preview; even identical content needs a new revision's decision."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
from fastapi import HTTPException, Request
from .recall_dev import canonical, digest
from .review_amendment import compare_amendment, witness

def _manifest(catalog, account, study, version, view):
    src, lib, doc, _=catalog._inputs(study,version)
    ver=src['study']['versions'][0]
    # Conservative dependency fence: do not assume an unparsed amendment is irrelevant.
    # Only the explicit revision identifier is discounted, never document content.
    stable={**src,'study':{**src['study'],'versions':[{k:v for k,v in ver.items() if k!='versionIdentifier'}]}}
    fence=digest(canonical(stable))
    activities=ver['studyDesigns'][0]['activities']
    obs=catalog.build(study,version)['ledger']['obligations']
    manifest=dict(workspace=account['workspace'],study=view['source_study'],version=view['source_version'],
                  source_sha256=view['source_sha256'],catalogue_sha256=digest(canonical(lib)),rows=[])
    decisions={}
    for activity,r in zip(activities,view['proposals'],strict=True):
        key=r['activity_id']
        if activity['id']!=key:raise ValueError('activity identity mismatch')
        deps=[o for o in obs if o['activity_id']==key]
        row=dict(key=key,activity=activity,form=r['forms'],scope=fence,
                 evidence=[r['source_refs'],r['citation'],r['tier'],r['why'],r['alternatives'],sha256(doc).hexdigest() if doc else None],
                 fields=deps,route=[o.get('route') for o in deps if o.get('route')],schedule=[o.get('instance_id') for o in deps if o.get('instance_id')])
        manifest['rows'].append(row)
        if r['state']=='approved':decisions[key]=witness(manifest,row)
    return manifest,decisions

def attach(app,catalog,access,db_open,view):
    @app.get('/shared/{study}/{version}/proposal-amendment/{next_version}')
    def preview(study:str,version:str,next_version:str,req:Request):
        a=access.authorize(req,study,version)
        access.authorize(req,study,next_version)
        versions=next(s['versions'] for s in catalog.list()['studies'] if s['id']==study)
        if versions.index(next_version)!=versions.index(version)+1:raise HTTPException(400,'Adjacent forward version required')
        with closing(db_open(access.root)) as db:
            db.execute('BEGIN')
            prior,approved=_manifest(catalog,a,study,version,view(db,a,study,version))
            current,_=_manifest(catalog,a,study,next_version,view(db,a,study,next_version))
            statuses=compare_amendment(prior,current,approved)
        return dict(statuses=statuses,counts=dict(Counter(statuses.values())),prior_sha256=digest(canonical(prior)),
                    current_sha256=digest(canonical(current)),approvals_transferred=0,clinical_signoff=False)
