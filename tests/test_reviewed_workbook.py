"""Read back generated XLSX cells, not just HTTP status or JSON snapshots."""
import unittest
from test_sponsor_link_sets import fixture, rows, attest

class ReviewedWorkbook(unittest.TestCase):
    def test_unconfigured_families_remain_empty_and_no_map_survives_xlsx(self):
        with fixture() as client:
            q=client.get('/api/crosswalk').json()
            unmapped=next(r for r in q['rows'] if r['state']=='documented_no_map')
            self.assertEqual(200,attest(client,q,unmapped))
            sheets=rows(client,q['build_id'])
            self.assertTrue({'Edit Checks','DMP','Reports'} <= sheets.keys())
            self.assertTrue(all(not sheets[k] for k in ('Edit Checks','DMP','Reports','SDTM')))
            row,=sheets['eCRF']
            self.assertEqual('documented_no_map',row['state'])
            self.assertEqual(unmapped['reason'],row['reason'])
            self.assertEqual(unmapped['decision_id'],row['decision_id'])
            self.assertIn(unmapped['reason'],sheets['Collation'][0]['contributing_decisions'])

    def make_inputs(self, *, study="SYNTH-LANTERN", corrupt=False):
        from hashlib import sha256
        from protocol2proof.crosswalk import _bytes
        oid="obl-a06d40b7889b29a90946daba64ca29aff67778dbd3687aadcbd315162a6e35df"
        rule=dict(id="illustrative-review",study_id=study,version="1.0",
            obligation_id=oid,mapping_id="map-s-intake",item_id="plan-comfort",report_id="comfort-review",
            null_report_reason=None,source_revision="1",source_ref="/study/versions/0/biomedicalConcepts/0",
            item_ref="fixture:library/dmp/plan-comfort",report_ref="fixture:library/reports/comfort-review",
            reviewer_role="Fictional data steward",scope=dict(encounter_id="intake",condition=None,
                population="illustrative cohort",timing="at intake",measure="Comfort score",unit="points",
                acquisition=dict(channel="EDC",form_oid="SYN.QS",field_oid="SYN.COMFORT")),
            threshold=dict(operator=">",value=91))
        raw=_bytes(dict(study_id="SYNTH-LANTERN",version="1.0",revision="1",rules=[rule]))
        pin=dict(id="synthetic-rules",authority="Synthetic sponsor",revision="1",sha256=sha256(raw).hexdigest())
        return {("SYNTH-LANTERN","1.0"):(pin,raw+(b" " if corrupt else b""))}

    def test_complete_synthetic_chain_exact_xlsx_cells_and_partial_refusal(self):
        import io,json
        from protocol2proof.sponsor_workbook import workbook
        from openpyxl import load_workbook
        inputs=self.make_inputs()
        with fixture(rule_inputs=inputs) as c:
            view=c.get('/api/crosswalk').json(); bid=view['build_id']; grp=[r for r in view['rows'] if r.get('link_set_id')]
            self.assertEqual(200,attest(c,view,grp[0]))
            partial=rows(c,bid)
            self.assertTrue(all(partial[k]==[] for k in ('DMP','Edit Checks','Reports')))
            self.assertEqual(1,len(partial['Unresolved rules']))
            for r in view['rows']:
                if r!=grp[0] and r['state']=='evidence_checked':
                    self.assertEqual(200,attest(c,view,r))
            full=rows(c,bid)
            self.assertFalse(full['Unresolved rules'])
            self.assertTrue(all(full[k] for k in ('eCRF','CDASH','Collation','DTA','SDTM','DMP','Edit Checks','Reports')))
            expected_digest=inputs[("SYNTH-LANTERN","1.0")][0]["sha256"]
            for name in ('DMP','Edit Checks','Reports'):
                row,=full[name]
                self.assertEqual(expected_digest,row['rule_source_sha256'])
                self.assertEqual('1.0',row['version']);self.assertEqual(bid,row['build_id'])
                self.assertEqual('plan-comfort',row['item_id']);self.assertEqual('comfort-review',row['report_id'])
                self.assertEqual('fixture:library/dmp/plan-comfort',row['item_ref'])
                self.assertEqual('/study/versions/0/biomedicalConcepts/0',row['source_ref'])
                self.assertFalse(row['clinical_signoff'])
                self.assertEqual(('>',91),tuple(json.loads(row['threshold'])[k] for k in ('operator','value')))
            self.assertEqual('manual_review_only',full['Edit Checks'][0]['action'])
            self.assertEqual('Comfort score review',full['Reports'][0]['label'])
            draft=c.get('/api/sponsor-draft',params={'build_id':bid}).json()
            book=load_workbook(io.BytesIO(workbook(draft)),read_only=True)
            for name,expected in full.items():
                lines=iter(book[name].values);headers=next(lines)
                self.assertEqual(expected,[dict(zip(headers,line)) for line in lines])
            book.close()
        with fixture(rule_inputs=self.make_inputs(study="FOREIGN")) as c:
            view=c.get('/api/crosswalk').json()
            self.assertNotEqual(bid,view['build_id'])
            self.assertEqual(409,c.get('/api/sponsor-draft.xlsx',params={'build_id':bid}).status_code)
            for r in view['rows']:
                if r['state']=='evidence_checked': self.assertEqual(200,attest(c,view,r))
            read=rows(c,view['build_id'])
            self.assertFalse(read['Edit Checks'] or read['DMP'] or read['Reports'])
            self.assertEqual(1,len(read['Unresolved rules']))
        with fixture(rule_inputs=self.make_inputs(corrupt=True)) as c:
            self.assertEqual(400,c.get('/api/crosswalk').status_code)

    def test_operator_rule_files_separately_pinned_and_optional(self):
        import json, tempfile
        from pathlib import Path
        from protocol2proof.reviewed_rule_export import configured_rule_inputs
        self.assertEqual({},configured_rule_inputs({}))
        key=('SYNTH-LANTERN','1.0'); pin,raw=self.make_inputs()[key]
        with tempfile.TemporaryDirectory() as folder:
            a,b=(Path(folder)/v for v in ('pin.json','source.json'))
            a.write_text(json.dumps(dict(study_id=key[0],version=key[1],source=pin)))
            b.write_bytes(raw)
            env={'P2P_RULE_PIN':str(a),'P2P_RULE_SOURCE':str(b)}
            self.assertEqual((pin,raw),configured_rule_inputs(env)[key])
            with self.assertRaises(ValueError):configured_rule_inputs({'P2P_RULE_PIN':str(a)})
            b.write_bytes(raw+b' ')
            with self.assertRaises(ValueError):configured_rule_inputs(env)

    def test_clean_install_explicit_synthetic_tutorial_is_not_legacy_lantern(self):
        import io
        from fastapi.testclient import TestClient
        from openpyxl import load_workbook
        from protocol2proof.api import create_app
        with TestClient(create_app()) as c:
            params={"study":"lantern-workbook","version":"1"}
            self.assertIn(params["study"],[s["id"] for s in c.get('/api/studies').json()['studies']])
            q=c.get('/api/crosswalk',params=params).json();bid=q['build_id']
            self.assertEqual(0,len(c.get('/api/sponsor-draft',params=dict(params,build_id=bid)).json()['rows']))
            for row in q['rows']:
                if row['state']=='evidence_checked':
                    response=c.post('/api/crosswalk-review',params=params,json=dict(build_id=bid,review_key=row['review_key'],reviewer='Tutorial only',reason='Read synthetic evidence',attest=True))
                    self.assertEqual(200,response.status_code)
            res=c.get('/api/sponsor-draft.xlsx',params=dict(params,build_id=bid));self.assertEqual(200,res.status_code)
            b=load_workbook(io.BytesIO(res.content),read_only=True)
            self.assertTrue(all(b[name].max_row>1 for name in ('eCRF','CDASH','Collation','DTA','SDTM','Edit Checks','DMP','Reports')))
            self.assertEqual('SYNTH-LANTERN-WORKBOOK',dict(zip(*list(b['Status'].values)))['study_id'])
            b.close()
