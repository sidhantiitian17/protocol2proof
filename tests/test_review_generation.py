import unittest
from protocol2proof.review_generation import generate_reviewed_artifacts
from protocol2proof.service import compile_demo
from protocol2proof.demo import protocol, library
from protocol2proof.workflow import _assess,_hash,_envelope
from protocol2proof.review import FAMILIES

class GenerationTests(unittest.TestCase):
    def test_no_review_means_no_authoritative_output_and_amendment_refuses(self):
        source=protocol(1); compiled=compile_demo()
        build={"ledger":compiled["study"],"artifacts":compiled["artifacts"]}
        study,version=(compiled["study"][k] for k in ("study_id","version"))
        snapshot=dict(schema="decision-snapshot/1",study=study,version=version,source_sha256=_hash(source),decisions=[])
        approvals=dict(schema="artifact-row-snapshot/1",build_id=_hash(_envelope(build)),rows=[])
        options=dict(snapshot_sha256=_hash(snapshot),row_approvals=approvals,row_approvals_sha256=_hash(approvals))
        out=generate_reviewed_artifacts(source,build,snapshot,**options)
        self.assertEqual(set(out["artifacts"]),set(FAMILIES))
        self.assertFalse(any(out["artifacts"].values()))
        self.assertTrue(out["unresolved"])
        with self.assertRaises(ValueError):generate_reviewed_artifacts(protocol(2),build,snapshot,**options)
        with self.assertRaises(ValueError):generate_reviewed_artifacts(source,build,dict(snapshot,decisions=[{}]),**options)

    def test_exact_activity_form_and_row_bindings_are_both_required(self):
        source=protocol(1)
        compiled=compile_demo()
        build=dict(compiled,library=library())
        ledger=compiled["study"]
        env=_envelope(build); bid=_hash(env); rows=_assess(env,bid)
        snapshot=dict(schema="decision-snapshot/1",study=ledger["study_id"],version=ledger["version"],
                      source_sha256=_hash(source),decisions=[])
        approved=dict(schema="artifact-row-snapshot/1",build_id=bid,
            rows=[dict(family=f,row_id=i,binding=v["binding"],reviewer="synthetic reviewer")
                  for (f,i),v in rows.items()])
        def run():
            return generate_reviewed_artifacts(source,build,snapshot,snapshot_sha256=_hash(snapshot),
                        row_approvals=approved,row_approvals_sha256=_hash(approved))
        no_forms=run()
        self.assertEqual(no_forms["artifacts"]["ecrf"],[])
        self.assertEqual(no_forms["artifacts"]["collation"],[])
        obligations={r["id"]:r for r in ledger["obligations"]}
        accepted={}
        for r in build["artifacts"]["ecrf"]:
            for key in r["obligation_ids"]:
                o=obligations[key]; aid=o["activity_id"]
                record=accepted.setdefault(aid,dict(activity_id=aid,forms=[],state="approved",
                    reviewer="synthetic reviewer",revision=1,proposal_sha256="a"*64,
                    reason="Synthetic positive",source_refs=o["evidence"][:1]))
                if r["form_oid"] not in record["forms"]:
                    record["forms"].append(r["form_oid"])
        snapshot["decisions"]=list(accepted.values())
        actual=run()
        self.assertGreater(len(actual["artifacts"]["ecrf"]),0)
        self.assertGreater(len(actual["artifacts"]["collation"]),0)
        self.assertEqual(actual["artifacts"]["sdtm"],[])
        self.assertEqual(actual["artifacts"]["dmp"],[])
        self.assertEqual(actual["artifacts"]["dta"],[])
        self.assertTrue(any(v["family"]=="dta" and v["code"]=="ACTIVITY_REVIEW_REQUIRED"
                            for v in actual["unresolved"]))
        vendor=next(r for r in build["artifacts"]["dta"] if not rows["dta",r["id"]]["blockers"])
        o=obligations[vendor["obligation_ids"][0]]
        snapshot["decisions"].append(dict(activity_id=o["activity_id"],forms=[],state="approved",
            reviewer="synthetic reviewer",revision=1,proposal_sha256="b"*64,reason="Reviewed vendor obligation",
            source_refs=o["evidence"][:1]))
        self.assertEqual(len(run()["artifacts"]["dta"]),1)
        self.assertFalse(actual["clinical_approval"])
        approved["rows"][0]["binding"]="a"*64
        with self.assertRaises(ValueError):run()
