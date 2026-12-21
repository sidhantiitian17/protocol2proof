"""A hand-labelled toy reference, intentionally independent of build output.
No human, private study, or regulatory validation is represented here.
"""
from copy import deepcopy
import hashlib,json,unittest
from protocol2proof import blind_validation as q


def digest(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True,allow_nan=False).encode()).hexdigest()

def pack(classes=('required','required','optional','not_applicable','insufficient_evidence')):
    keys=[dict(obligation_id='O'+str(i),item_id='I'+str(i),report_id='R'+str(i)) for i in range(len(classes))]
    universe=dict(schema='p2p-dmp-universe-1',study_id='ALDER',version='3',source_sha256='a'*64,edges=keys)
    def ref(k,status):
        return {**k,'status':status,'critical':k['obligation_id']=='O1','evidence':['manual:spec'],
                'votes':[{'reviewer':'toy-a','status':status},{'reviewer':'toy-b','status':status}]}
    labels=dict(schema='p2p-blinded-dmp-1',study_id='ALDER',version='3',source_sha256='a'*64,
                universe_sha256=digest(universe),adjudicator='toy-c',origin='synthetic_fixture',labels=[ref(k,s) for k,s in zip(keys,classes)])
    return universe,labels,keys

class BlindEvaluation(unittest.TestCase):
    def test_missing_positive_unknown_optional_and_false_positive_never_disappear(self):
        u,g,ks=pack();r=q.evaluate(u,g,[ks[i] for i in (0,2,3,4)],universe_sha256=digest(u),labels_sha256=digest(g))
        self.assertEqual((r['required_tp'],r['required_fn'],r['not_applicable_fp'],r['optional_emitted'],r['unknown_emitted']),(1,1,1,1,1))
        self.assertEqual((r['known_precision'],r['required_recall'],r['critical_misses'],r['verdict']),(0.5,0.5,1,'STOP'))
        self.assertEqual(r['label_denominators'],dict(required=2,optional=1,not_applicable=1,insufficient_evidence=1))
    def test_integrity_completion_independent_votes_and_scope_bound(self):
        u,g,ks=pack()
        for change in ('tamper','omitted','duplicate','one_reviewer','other_study','origin','no_evidence','unadjudicated_disagreement'):
            a=deepcopy(g);row=a['labels'][0]
            if change=='tamper':h='0'*64
            elif change=='omitted':a['labels'].pop()
            elif change=='duplicate':a['labels'].append(deepcopy(row))
            elif change=='one_reviewer':row['votes'][1]['reviewer']=row['votes'][0]['reviewer']
            elif change=='other_study':a['study_id']='OTHER'
            elif change=='origin':a['origin']='generated_by_system'
            elif change=='no_evidence':row['evidence']=[]
            else:row['votes'][0]['status']='not_applicable'
            with self.subTest(change=change),self.assertRaises(ValueError):
                q.evaluate(u,a,[],universe_sha256=digest(u),labels_sha256=h if change=='tamper' else digest(a))
    def test_unknown_truth_or_an_unlabelled_prediction_cannot_get_clean_verdict(self):
        u,g,k=pack(('insufficient_evidence',))
        r=q.evaluate(u,g,[],universe_sha256=digest(u),labels_sha256=digest(g));self.assertEqual(r['verdict'],'INCONCLUSIVE');self.assertIsNone(r['required_recall'])
        u,g,k=pack(('required',));other={**k[0],'item_id':'OTHER'}
        r=q.evaluate(u,g,k+[other],universe_sha256=digest(u),labels_sha256=digest(g))
        self.assertEqual((r['unlabelled_predictions'],r['verdict']),(1,'INCONCLUSIVE'))
        r=q.evaluate(u,g,k,universe_sha256=digest(u),labels_sha256=digest(g))
        self.assertEqual(r['verdict'],'SYNTHETIC_PASS');self.assertFalse(r['clinical_signoff'])
    def test_csv_like_row_cannot_turn_a_pending_report_reference_into_an_effective_link(self):
        art={'dmp':[dict(item_id='I',report_id='R',obligation_ids=['O'],report_link_status='unresolved'),
                    dict(item_id='J',report_id=None,obligation_ids=['Q'],report_link_status='not_required')],'reports':[]}
        self.assertEqual(q.predictions_from_artifacts(art),[dict(obligation_id='Q',item_id='J',report_id=None)])

class FrozenSourcePilot(unittest.TestCase):
    def test_source_clipping_or_unjustified_emitted_report_cannot_be_scored_as_success(self):
        with self.assertRaisesRegex(ValueError,'report'):
            q.predictions_from_artifacts({'dmp':[],'reports':[{'report_id':'EXTRA','obligation_ids':['other']}]})
    def test_independently_hand_labelled_lantern_scope_survives_api_workbook_and_scoring(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from fastapi.testclient import TestClient
        from protocol2proof.api import create_app
        from protocol2proof.service import StudyCatalog
        from protocol2proof import demo
        # Stable source identity for a single fictional intake questionnaire; no workbook output consulted.
        subject='obl-a06d40b7889b29a90946daba64ca29aff67778dbd3687aadcbd315162a6e35df'
        nextvisit='obl-d11c237b9e2cd671381f4d3944cbb33f325d1828b55ed264852486b51077e955'
        edge=lambda who:dict(obligation_id=who,item_id='MAN-5',report_id='REP-3')
        raw=json.dumps(demo.protocol(),sort_keys=True).encode()
        metadata=dict(study_id='SYNTH-LANTERN',version='1.0',source_sha256=hashlib.sha256(raw).hexdigest())
        u=dict(schema='p2p-dmp-universe-1',**metadata,edges=[edge(subject),edge(nextvisit)])
        _,g,_=pack(('required','not_applicable'));g.update(metadata,universe_sha256=digest(u))
        g['labels'][0].update(edge(subject),critical=True); g['labels'][1].update(edge(nextvisit),critical=False)
        lp=demo.library();lp['dmp']=[dict(id='MAN-5',report_id='REP-3',evidence=['fixture:pilot/item'],applicability_links=[
          dict(study_id='SYNTH-LANTERN',version='1.0',obligation_id=subject,concept='Comfort score',basis='reviewed_crosswalk',
               source_ref='/study/versions/0/studyDesigns/0/scheduleTimelines/0/instances/0',item_ref='fixture:pilot/item',
               evidence=['fixture:pilot/intake-decision'],reviewer='synthetic operator')])]
        lp['reports']=[dict(id='REP-3',label='Intake completeness draft',evidence=['fixture:pilot/report'])]
        class Pilot(StudyCatalog):
            def _read_inputs(self,study,version):
                return (json.loads(raw), lp, *super()._read_inputs(study,version)[2:])
        with TestClient(create_app(catalog=Pilot())) as client:
            response=client.get('/api/study'); self.assertEqual(response.status_code,200,response.text[:180])
            js=response.json()
            hits=[r for r in js['artifacts']['dmp'] if r.get('item_id')]
            self.assertEqual([(r['obligation_ids'],r['review_state']) for r in hits],[([subject],'pending')])
            reports=js['artifacts']['reports'];self.assertEqual([(r['report_id'],r['obligation_ids']) for r in reports],[('REP-3',[subject])])
            resp=client.get('/api/export');self.assertEqual(resp.status_code,200)
            w=load_workbook(BytesIO(resp.content),read_only=True)
            values=iter(w['Reports'].values);head=next(values);r=dict(zip(head,next(values)));w.close()
            self.assertEqual((r['report_id'],r['review_state']),('REP-3','pending'))
        out=q.evaluate_source(u,g,raw,lp,universe_sha256=digest(u),labels_sha256=digest(g))
        self.assertEqual((out['known_precision'],out['required_recall'],out['verdict']),(1.,1.,'SYNTHETIC_PASS'))
        self.assertEqual(out['library_sha256'],digest(lp))
        with self.assertRaisesRegex(ValueError,'Source bytes'):
            q.evaluate_source(u,g,raw+b' ',lp,universe_sha256=digest(u),labels_sha256=digest(g))

class StudyBinding(unittest.TestCase):
    """Synthetic inputs exercise the named-pilot guard; no genuine expert votes."""
    def test_named_evaluation_refuses_missing_or_replaced_source_catalogue(self):
        from protocol2proof import demo
        lib=demo.library(); raw=json.dumps(demo.protocol(),sort_keys=True).encode()
        u,g,k=pack(('required',));metadata=dict(study_id='SYNTH-LANTERN',version='1.0',source_sha256=hashlib.sha256(raw).hexdigest())
        u.update(metadata);g.update(metadata,origin='independently_adjudicated')
        for pin in (None,digest({**lib,'reports':[]})):
            a=deepcopy(u)
            if pin:a['library_sha256']=pin
            g['universe_sha256']=digest(a)
            with self.subTest(pin=pin),self.assertRaisesRegex(ValueError,'catalogue'):
                q.evaluate_source(a,g,raw,lib,universe_sha256=digest(a),labels_sha256=digest(g))
        u['library_sha256']=digest(lib);g['universe_sha256']=digest(u)
        # Authenticity of people is not tested; this is a file binding only.
        output=q.evaluate_source(u,g,raw,lib,universe_sha256=digest(u),labels_sha256=digest(g))
        self.assertEqual(digest(lib),output['library_sha256'])
        # An external list of attractive predictions is not evidence of what the build emitted.
        direct=q.evaluate(u,g,k,universe_sha256=digest(u),labels_sha256=digest(g))
        self.assertNotEqual('NAMED_PILOT_TARGET_MET',direct['verdict'])
