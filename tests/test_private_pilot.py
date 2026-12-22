import copy
import json
import unittest
from protocol2proof import demo, clinical_edge_eval as edge
from protocol2proof.blind_validation import digest
from protocol2proof.private_pilot import issue, evaluate

class PrivatePilotTests(unittest.TestCase):
    def setUp(self):
        self.raw=json.dumps(demo.protocol()).encode()
        self.lib=demo.library()
        self.plan={'budget':1,'seed':'synthetic-pilot'}
        p,self.ballots=issue(self.raw,self.lib,self.plan,['one','two'])
        self.pin=digest(p)
        self.assertEqual(set(self.ballots[0]['attestation'].values()),{False})
        for b in self.ballots:
            b['attestation']={k:True for k in b['attestation']}
            for r in b['rows']:
                r.update(disposition='none_applicable',reason='Synthetic test decision',evidence=p['obligations'][0]['evidence'][:1])
        self.ballots[1]['rows'][0]['disposition']='unknown'
        self.j={'pilot_sha256':self.pin,'adjudicator':'three','decisions':[copy.deepcopy(self.ballots[0]['rows'][0])]}
    def go(self,**kw):
        args=dict(raw=self.raw,lib=self.lib,plan=self.plan,pin=self.pin,ballots=self.ballots,
                  ballot_pins=list(map(digest,self.ballots)),judgment=self.j,judgment_pin=digest(self.j))
        return evaluate(**dict(args,**kw))
    def test_scored_subset_and_denominators(self):
        r=self.go()
        self.assertEqual(r['disagreements'],1)
        self.assertEqual(r['denominators'],dict(selected=5,unselected=15,resolved=5,unknown=0,independently_expert_verified=0))
        self.assertEqual(set(r['scores']['families']),set(edge.FAMILIES))
        self.assertFalse(r['scores']['clinical_signoff'])
    def test_wrong_pin_source_or_unsigned_refused(self):
        for kw in [dict(pin='0'*64),dict(raw=self.raw+b' '),dict(ballot_pins=['wrong']*2),dict(judgment_pin='wrong')]:
            with self.subTest(kw=kw), self.assertRaises(ValueError): self.go(**kw)
        self.ballots[0]['attestation']['blinded']=False
        with self.assertRaises(ValueError): self.go()
    def test_unresolved_or_spurious_decision_refused(self):
        self.j['decisions']=[]
        with self.assertRaises(ValueError): self.go()

    def test_blind_pack_exposes_source_scope_not_predictions_or_approvals(self):
        self.lib['collection'][0].update(population='SYN-ADULTS',arm_id='SYN-B',cohort_id='SYN-C',
                                         recommendation='DO NOT LEAK',approved=True)
        pack,_=issue(self.raw,self.lib,self.plan,['a','b'])
        t=next(t for t in pack['targets']['field'].values() if t.get('arm_id')=='SYN-B')
        self.assertEqual((t['population'],t['cohort_id']),('SYN-ADULTS','SYN-C'))
        self.assertNotIn('recommendation',t); self.assertNotIn('approved',t)
        self.assertIn('design_context',pack['obligations'][0]['source_scope'])

    def test_actual_cli_round_trip_and_private_output(self):
        import subprocess, sys, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            def run(*args,success=True):
                proc=subprocess.run([sys.executable,'-m','protocol2proof.private_pilot',*map(str,args)],
                                    capture_output=True,text=True)
                self.assertEqual(proc.returncode==0,success,proc.stderr)
                return proc.stdout.strip()
            def put(at,obj): at.write_text(json.dumps(obj))
            def get(at): return json.loads(at.read_bytes())
            protocol=path/'protocol.json';protocol.write_bytes(self.raw)
            library=path/'library.json';put(library,self.lib)
            common=['--protocol',protocol,'--library',library,'--budget','1','--seed','synthetic-pilot']
            out=path/'issue'
            pins=json.loads(run('issue',*common,'--reviewers','one','two','--out',out))
            pack=get(out/'source-pack.json'); pin=pins['source-pack.json']
            self.assertEqual(run('pin',out/'source-pack.json'),pin)
            for name in pins:
                self.assertEqual((out/name).stat().st_mode&0o777,0o600)
            self.assertEqual(out.stat().st_mode&0o777,0o700)
            ballots=[out/'ballot-A.json',out/'ballot-B.json']
            for i,bfile in enumerate(ballots):
                b=get(bfile)
                for row in b['rows']:
                    catalogue=pack['targets'][row['family']]
                    if catalogue:
                        key,t=next(iter(catalogue.items()))
                        row.update(disposition='classified',choices={key:{'state':'required','evidence':t['evidence'][:1]}})
                    else: row.update(disposition='none_applicable')
                    row.update(reason='Artificial fixture for software checks',evidence=pack['obligations'][0]['evidence'][:1])
                if i: b['rows'][0].update(disposition='unknown',choices={})
                b['attestation']={k:True for k in b['attestation']}
                put(bfile,b)
            judgment=out/'judgment-template.json'
            put(judgment,dict(pilot_sha256=pin,adjudicator='three',decisions=[get(ballots[0])['rows'][0]]))
            args=['evaluate',*common,'--pack-pin',pin,'--ballots',*ballots,'--ballot-pins',*[run('pin',b) for b in ballots],
                  '--judgment',judgment,'--judgment-pin',run('pin',judgment)]
            result=path/'result';run(*args,'--out',result)
            receipt=get(result/'private-result.json')
            self.assertEqual(receipt['disagreements'],1)
            self.assertEqual(len(receipt['reference']['rows']),5)
            self.assertTrue(any(x['required_edges'] for x in receipt['scores']['families'].values()))
            self.assertEqual(receipt['denominators']['independently_expert_verified'],0)
            protocol.write_text(json.dumps(demo.protocol(2)))
            bad=path/'wrong-version';run(*args,'--out',bad,success=False)
            self.assertFalse(bad.exists())
