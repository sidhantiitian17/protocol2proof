from unittest import TestCase
from copy import deepcopy
from protocol2proof.ingest import _identity
from protocol2proof.field_queue import grouped_queue
from test_property_field_candidates import item, prop

class PacketTests(TestCase):
    def setUp(self):
        self.h="a"*64; self.lib={"files":{"f.xlsx":"b"*64},"collection":[item("A","Radial displacement",
            evidence=["f.xlsx#fields!2"],field_metadata_evidence={"data_type_raw":"f.xlsx#fields!C2"})]}
        self.ledger=dict(study_id="study",version="1",obligations=[self.ob(1),self.ob(2)])
    def ob(self,n):
        return dict(id=_identity("study","D","T",str(n),"A","C"),design_id="D",timeline_id="T",instance_id=str(n),activity_id="A",concept_id="C",visit_label="Visit "+str(n),
            encounter_id="E"+str(n),condition=None,evidence=["/occ/"+str(n)],route="EDC",concept="Prism Arc",domain="ZX",
            concept_properties=[prop("p","Radial displacement",evidence=["/prop/p"])])
    def runq(self):return grouped_queue(self.ledger,self.lib,protocol_sha256=self.h)
    def test_group_stable_permutations_but_all_occurrences_visible(self):
        q=self.runq();self.assertEqual((2,2,1),(q["edc_obligations"],q["candidate_occurrences"],len(q["rows"])))
        grp=q["rows"][0];self.assertEqual(["Visit 1","Visit 2"],[x["visit_label"] for x in grp["occurrences"]])
        self.assertEqual(self.h,grp["protocol_sha256"]);self.assertEqual(["b"*64],grp["library_sha256"])
        self.assertFalse(grp["importable"]);self.ledger["obligations"].reverse();self.assertEqual(q,self.runq())
    def test_condition_split_and_hash_binding(self):
        base=self.runq()["rows"][0]["group_id"];self.ledger["obligations"][1]["condition"]="If available"
        self.assertEqual(2,len(self.runq()["rows"]));self.h="c"*64
        self.assertNotIn(base,[g["group_id"] for g in self.runq()["rows"]])
    def test_missing_or_forged_evidence_and_duplicate_oid(self):
        self.ledger["obligations"][1]["id"]="forged"
        with self.assertRaises(ValueError): self.runq()
        self.ledger["obligations"]=[self.ob(1)]*2
        with self.assertRaises(ValueError): self.runq()
        self.ledger["obligations"]=[self.ob(1)]
        self.ledger["obligations"][0]["concept_properties"][0]["evidence"]=[]
        self.assertEqual((1,[]),(self.runq()["edc_obligations"],self.runq()["rows"]))
        self.h="bad"
        with self.assertRaises(ValueError): self.runq()
    def test_cross_study_and_conflicts(self):
        self.lib["collection"].append(dict(self.lib["collection"][0],id="F.X",field_oid="X"))
        q=self.runq()
        self.assertTrue(all(x["priority"]=="ambiguous" for x in q["rows"]))
        a={x["group_id"] for x in q["rows"]};self.ledger["study_id"]="other"
        for o in self.ledger["obligations"]:o["id"]=_identity("other","D","T",o["instance_id"],"A","C")
        self.assertTrue(a.isdisjoint(x["group_id"] for x in self.runq()["rows"]))
