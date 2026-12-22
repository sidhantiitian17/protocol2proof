"""Real authenticated HTTP, SQLite and generator; only synthetic catalogue input is patched."""
import unittest
from unittest.mock import patch
from protocol2proof import demo
from protocol2proof.service import StudyCatalog
import test_shared_workbench as existing


class NovelLink(unittest.TestCase):
    client=existing.WorkspaceReview.client
    login=existing.WorkspaceReview.login
    setUp=existing.WorkspaceReview.setUp

    def test_individual_form_approval_adds_only_sourced_link_then_revocation_removes_it(self):
        # Concept title nominates this form. A different collection route and unit
        # deliberately do not support a strict result field/SDTM mapping.
        original=demo.library
        oid='SYNTH.REVIEW.TRACK'
        def library():
            lib=original()
            lib['collection'].append(dict(lib['collection'][0], id='synth-track',concept='Twilight panel',
                form_oid=oid,field_oid='SYNTH.UNSUPPORTED',unit='hours',question='Synthetic collection timing?'))
            return lib
        with patch.object(demo,'library',library):
            strict=StudyCatalog().build('lantern','1')['artifacts']['ecrf']
            self.assertNotIn(oid,[r.get('form_oid') for r in strict])
            c,h=self.login(); base='/shared/lantern/1/'
            def fetch():
                pin=c.get(base+'decision-snapshot').json()['sha256']
                r=c.get(base+'approved-artifacts',params=dict(snapshot_sha256=pin,preview='true'))
                self.assertEqual(r.status_code,200,r.text)
                pins=dict(snapshot_sha256=pin,generation_sha256=r.json()['generation_sha256'])
                d=c.get(base+'approved-artifacts',params=pins)
                self.assertEqual(d.status_code,200,d.text)
                return d.json(),pins
            def decide(state):
                prop=next(r for r in c.get(base+'proposals').json()['proposals'] if oid in r['forms'])
                self.assertEqual(prop['activity_id'],'ag')
                body={k:prop[k] for k in ('activity_id','proposal_sha256','revision')}
                if state=='approved':body['selected_forms']=[oid]
                r=c.post(base+'proposal-decision',headers=h,json=dict(body,state=state,reason='Individual synthetic source review.'))
                self.assertEqual(r.status_code,200,r.text)
            before,bpins=fetch()
            self.assertFalse(before['reviewed_links']['crf_rows'])
            decide('approved')
            after,apins=fetch()
            self.assertNotEqual(bpins,apins)
            self.assertEqual(c.get(base+'approved-artifacts',params=bpins).status_code,409)
            linked=after['reviewed_links']
            self.assertEqual([(r['activity_id'],r['form_oid']) for r in linked['crf_rows']],[('ag',oid)])
            self.assertEqual([(r['activity_id'],r['form_oid'],r['encounter_id']) for r in linked['schedule_rows']],[('ag',oid,'follow')])
            self.assertFalse(any(after['artifacts'].values()),'No technical row was approved.')
            decide('rejected')
            removed,_=fetch()
            self.assertFalse(removed['reviewed_links']['crf_rows'])
            self.assertFalse(removed['reviewed_links']['schedule_rows'])
            self.assertEqual(c.get(base+'approved-artifacts',params=apins).status_code,409)
