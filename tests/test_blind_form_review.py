import copy
import json
import unittest

from protocol2proof import demo
from protocol2proof.blind_validation import digest
from protocol2proof import form_review as fr


class BlindFormReview(unittest.TestCase):
    def setUp(self):
        self.source=json.dumps(demo.protocol()).encode()
        self.library=demo.library()
        self.pack=fr.prepare(self.source,self.library)
        self.pin=digest(self.pack)

    def ballot(self, reviewer):
        b=fr.blank_ballot(self.pack,self.pin,reviewer)
        for row,ob in zip(b["rows"], self.pack["obligations"]):
            row.update(disposition="classified", choices={"LANTERN.QS":"required"},
                       evidence=[ob["evidence"][0]], reason="Authored synthetic requirement")
        return b

    def settle(self,a,b,decisions=None):
        return fr.adjudicate(self.pack,self.pin,a,digest(a),b,digest(b),"third",decisions or [])

    def test_export_all_obligations_blind_and_no_default_label(self):
        self.assertEqual(len(self.pack["obligations"]),4)
        self.assertNotIn("candidate",json.dumps(self.pack).lower())
        blank=fr.blank_ballot(self.pack,self.pin,"first")
        self.assertTrue(all(row["disposition"] is None for row in blank["rows"]))
        with self.assertRaises(ValueError): self.settle(blank,self.ballot("second"))

    def test_conflict_needs_independent_reasoned_adjudication_and_frozen_denominators(self):
        a,b=self.ballot("first"),self.ballot("second")
        b["rows"][0].update(disposition="unknown",choices={})
        with self.assertRaises(ValueError): self.settle(a,b)
        row={**b["rows"][0],"reason":"Unresolved pending external confirmation"}
        out=self.settle(a,b,[row])
        self.assertEqual(out["denominators"],{"obligations":4,"classified":3,"no_form":0,"unknown":1,"conflicts":1})
        self.assertFalse(out["clinical_signoff"])
        self.assertEqual(out["ballot_sha256"],[digest(a),digest(b)])
        score=fr.score(self.source,self.library,out,digest(out),self.pin)
        self.assertEqual(score["reference_required"],3)
        self.assertEqual(score["unknown_obligations"],1)
        self.assertFalse(score["clinical_signoff"])
        with self.assertRaises(ValueError): fr.score(self.source+b' ',self.library,out,digest(out),self.pin)

    def test_missing_duplicate_foreign_evidence_and_unrecognized_choices_refuse(self):
        for change in (lambda r:r.pop(),lambda r:r.append(r[0]),lambda r:r[0].update(evidence=["/foreign"]),
                       lambda r:r[0].update(choices={"FAKE":"required"}),lambda r:r[0].update(choices={"LANTERN.QS":"maybe"})):
            with self.subTest(change=change):
                a,b=self.ballot("first"),self.ballot("second");change(a["rows"])
                with self.assertRaises(ValueError): self.settle(a,b)

    def test_changed_pack_ballot_and_reused_reviewer_refuse(self):
        a,b=self.ballot("first"),self.ballot("second")
        with self.assertRaises(ValueError): fr.blank_ballot({**self.pack,"version":"2"},self.pin,"a")
        with self.assertRaises(ValueError): fr.adjudicate(self.pack,self.pin,a,"bad",b,digest(b),"third",[])
        for other,adj in ((" FIRST ","third"),("second","First")):
            b=self.ballot(other)
            with self.assertRaises(ValueError): fr.adjudicate(self.pack,self.pin,a,digest(a),b,digest(b),adj,[])

    def test_disagreement_dossier_exports_only_disputed_rows_for_adjudicator(self):
        a,b=self.ballot("first"),self.ballot("second")
        b["rows"][1].update(disposition="no_form", choices={})
        out=fr.disputes(self.pack,self.pin,a,digest(a),b,digest(b),"third")
        self.assertEqual(out["total_obligations"],4)
        self.assertEqual(len(out["disputes"]),1)
        d=out["disputes"][0]
        self.assertEqual(d["obligation"]["id"],b["rows"][1]["obligation_id"])
        self.assertEqual(d["first"]["choices"],{"LANTERN.QS":"required"})
        self.assertEqual(d["second"]["disposition"],"no_form")
        self.assertIsNone(d["blank_resolution"]["disposition"])
