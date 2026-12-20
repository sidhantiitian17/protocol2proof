import copy
import unittest

from protocol2proof import review


def ledger(route="both"):
    return {"study_id": "S1", "version": "1", "obligations": [
        {"id": "o1", "route": route, "visit_label": "Visit 1", "concept": "Pulse",
         "unit": "bpm", "evidence": ["Sheet1!B2"]}
    ]}


def row(name="r1"):
    return {"id": name, "obligation_ids": ["o1"], "visit_label": "Visit 1",
            "evidence": ["Sheet1!B2"], "classification": "New", "review_state": "pending"}


def artifacts():
    return {family: [row(family + ("-" + review._digest(["S1","o1"])[:20] if family in {"ecrf","cdash"} else "-1"))] for family in ("ecrf", "cdash", "collation", "dta","edit_checks","dmp","sdtm")}


def build():
    return {**ledger(), "ledger": ledger(), "artifacts": artifacts()}


class VerificationTests(unittest.TestCase):
    def test_deleted_required_family_is_not_verified_by_survivors(self):
        data = artifacts()
        del data["dta"]
        result = review.verify(ledger(), data)
        self.assertFalse(result["ok"])
        self.assertIn(("MISSING_ARTIFACT", "dta", "o1"), [
            (x["code"], x["family"], x["obligation_id"]) for x in result["issues"]])

    def test_draft_pass_is_not_approval(self):
        result = review.verify(ledger(), artifacts())
        self.assertTrue(result["ok"])
        self.assertTrue(result["draft_only"])

    def test_orphan_wrong_route_and_bad_evidence_are_reported(self):
        data = artifacts()
        data["reports"] = [dict(row("orphan"), obligation_ids=["nonexistent"])]
        data["cdash"][0]["evidence"] = []
        codes = {x["code"] for x in review.verify(ledger("EDC"), data)["issues"]}
        self.assertTrue({"ORPHAN_OBLIGATION", "WRONG_ROUTE", "MISSING_EVIDENCE"} <= codes)

    def test_wrong_generated_value_vs_valid_source_amendment(self):
        data = artifacts()
        data["ecrf"][0]["unit"] = "kg"
        self.assertIn("SEMANTIC_MISMATCH", {x["code"] for x in review.verify(ledger(), data)["issues"]})
        amended = ledger()
        amended["obligations"][0]["unit"] = "kg"
        self.assertTrue(review.verify(amended, data)["ok"])

    def test_flat_unknown_route_never_approved(self):
        data = {"reports": [dict(row(), review_state="approved")]}
        codes = {x["code"] for x in review.verify(ledger("unknown"), data)["issues"]}
        self.assertTrue({"UNRESOLVED_ROUTE", "UNVERIFIED_APPROVAL"} <= codes)


class AmendmentTests(unittest.TestCase):
    def test_identity_is_family_and_id_not_position_or_version(self):
        before = build()
        after = copy.deepcopy(before)
        after["version"] = "2"
        after["artifacts"]["ecrf"][0]["unit"] = "bpm"
        after["artifacts"]["cdash"] = [row("replacement")]
        result = review.compare(before, after)
        self.assertEqual([("ecrf", before["artifacts"]["ecrf"][0]["id"], ["unit"])], [
            (r["family"], r["id"], r["changed_fields"]) for r in result["modified"]])
        self.assertEqual(["replacement"], [r["id"] for r in result["added"]])
        self.assertEqual([before["artifacts"]["cdash"][0]["id"]], [r["id"] for r in result["removed"]])
        self.assertEqual(5, len(result["unchanged"]))

    def test_carry_requires_identical_row_evidence_and_dependency(self):
        before = build()
        before["ledger"]["obligations"].append(dict(ledger()["obligations"][0], id="o2"))
        before["artifacts"]["dta"][0]["obligation_ids"] = ["o2"]
        decisions = [review.approval_record(r, "DM", "Synthetic example checked",
                                            review.dependencies_for(before, family, r))
                     for family in ["ecrf", "dta"] for r in before["artifacts"][family]]
        after = copy.deepcopy(before)
        after["ledger"]["obligations"][0]["evidence"] = ["Sheet1!C2"]
        status = {r["row_id"]: r["status"] for r in review.compare(before, after, decisions)["approvals"]}
        self.assertEqual({"dta-1": "preserved", before["artifacts"]["ecrf"][0]["id"]: "stale"}, status)
        del after["ledger"]["obligations"][0]
        self.assertEqual("stale", review.compare(before, after, decisions)["approvals"][0]["status"])

    def test_uncertain_and_unbound_rows_cannot_receive_approval(self):
        data = build()
        r = data["artifacts"]["ecrf"][0]
        for args in [(dict(r, classification=None), {"stub": True}),
                     (dict(r, evidence=[]), {"stub": True}), (r, None)]:
            with self.subTest(row=args[0]), self.assertRaises(ValueError):
                review.approval_record(args[0], "DM", "Reviewed", args[1])

    def test_cross_study_comparison_uses_components_not_local_ids(self):
        x, y = build(), build()
        y["study_id"] = y["ledger"]["study_id"] = "S2"
        y["ledger"]["obligations"][0]["id"] = "another-naming-system"
        y["ledger"]["obligations"].append(dict(y["ledger"]["obligations"][0],
                                                id="second", concept="Temperature", unit="C"))
        result = review.compare(x, y)["cross_study"]
        self.assertEqual(["Pulse"], [r["component"]["concept"] for r in result["shared"]])
        self.assertEqual(["Temperature"], [r["component"]["concept"] for r in result["only_after"]])
        self.assertEqual([], result["only_before"])


class WitnessTests(unittest.TestCase):
    def test_source_pointer_replacement_detected_even_when_nonempty(self):
        data = artifacts()
        data["dta"][0]["evidence"] = ["NOT_THE_SOURCE"]
        self.assertIn("SOURCE_EVIDENCE_NOT_CITED", {x["code"] for x in review.verify(ledger(), data)["issues"]})

    def test_wrong_calendar_window_does_not_equal_source_amendment(self):
        source = ledger()
        source["obligations"][0].update(target_day=8, window_before=2, window_after=1)
        data = artifacts()
        data["edit_checks"] = [dict(row("schedule"), kind="visit_window", lower_day=7, upper_day=9)]
        codes = {x["code"] for x in review.verify(source, data)["issues"]}
        self.assertIn("SEMANTIC_MISMATCH", codes)
        data["edit_checks"][0]["lower_day"] = 6
        self.assertTrue(review.verify(source, data)["ok"])

    def test_collation_visit_and_dmp_report_links_have_witnesses(self):
        data = artifacts()
        data["collation"][0]["visits"] = [dict(obligation_ids=["o1"], visit_label="Wrong")]
        data["dmp"] = [dict(row("d"), report_id="R1", report_link_status="matched", threshold=None, unit=None)]
        issues = review.verify(ledger(), data)["issues"]
        self.assertTrue({"VISIT_SLOT_MISMATCH", "MISSING_LINKED_REPORT"} <= {x["code"] for x in issues})
        self.assertNotIn(("dmp","unit"),[(x.get("family"),x.get("field")) for x in issues])

    def test_library_rule_dependency_is_required_and_its_change_stales_decision(self):
        old = build()
        row0 = old["artifacts"]["ecrf"][0]
        row0.update(library_id="LIB01", classification="Reused", evidence=["Sheet1!B2","CAT!A2"])
        with self.assertRaises(ValueError):
            review.dependencies_for(old, "ecrf", row0)
        old["library"] = {"collection": [{"id": "LIB01", "revision": "A", "evidence": ["CAT!A2"]}]}
        decision = review.approval_record(row0, "DM", "Checked", review.dependencies_for(old, "ecrf", row0))
        new = copy.deepcopy(old)
        new["library"]["collection"][0]["revision"] = "B"
        self.assertEqual("stale", review.compare(old, new, [decision])["approvals"][0]["status"])

    def test_semantic_mutation_keeps_source_change_distinct_from_corruption(self):
        before, after = build(), build()
        after["artifacts"]["ecrf"][0]["unit"] = "lbs"
        result = review.compare(before, after)
        self.assertEqual("source_unchanged", result["modified"][0]["source_status"])
        after["ledger"]["obligations"][0]["unit"] = "lbs"
        self.assertEqual("source_changed", review.compare(before,after)["modified"][0]["source_status"])


class IndependentGateTests(unittest.TestCase):
    def sample(self, broken=False):
        from protocol2proof import demo
        from protocol2proof.service import compile_study, FAMILIES
        p = demo.protocol()
        if broken:
            p["study"]["versions"][0]["studyDesigns"][0]["scheduleTimelines"][0]["instances"][0]["encounterId"] = "missing"
        b = compile_study(p, demo.library())
        return {"ledger":b["study"],"artifacts":{k:b["artifacts"][k] for k in FAMILIES},"library":demo.library()}

    def test_unresolved_encounter_blocks_both_verify_and_approval(self):
        b = self.sample(broken=True)
        self.assertFalse(review.verify(b["ledger"], b["artifacts"])["ok"])
        r = next(r for r in b["artifacts"]["ecrf"] if r["encounter_id"]=="missing")
        with self.assertRaises(ValueError):
            review.approval_record(r,"QA","fixture",review.dependencies_for(b,"ecrf",r))

    def test_required_downstream_families_survive_paired_deletion(self):
        for families in [("dmp","reports"), ("sdtm",), ("edit_checks",)]:
            b = self.sample()
            for k in families:
                del b["artifacts"][k]
            self.assertFalse(review.verify(b["ledger"],b["artifacts"])["ok"], families)

    def test_extra_and_replacement_ecrf_cannot_borrow_legitimate_evidence(self):
        for mode in ("extra","renamed","question","field"):
            b = self.sample()
            r = b["artifacts"]["ecrf"][0]
            if mode=="extra":
                b["artifacts"]["ecrf"].append(dict(r,id="invented"))
            elif mode=="renamed":
                r["id"]="invented"
            else:
                r[{"question":"question","field":"field_oid"}[mode]]="invented"
            self.assertFalse(review.verify(b["ledger"],b["artifacts"])["ok"], mode)

    def test_two_corrupt_projections_cannot_overrule_original_catalog(self):
        b = self.sample()
        for f in ("cdash","ecrf"):
            for row in b["artifacts"][f]:
                row["question"]="invented"
        self.assertFalse(review.verify(b["ledger"],b["artifacts"],b["library"])["ok"])

    def test_cleared_and_substituted_named_dependencies_refuse(self):
        b = self.sample()
        r = b["artifacts"]["ecrf"][0]
        for catalog in ({}, {"library_id":{"id":"wrong","evidence":["wrong"]}}):
            dep = review.dependencies_for(b,"ecrf",r)
            dep["catalog"]=catalog
            with self.assertRaises(ValueError):
                review.approval_record(r,"QA","fixture",dep)

    def test_dta_vendor_code_is_checked_against_original_named_record(self):
        b = self.sample()
        r = next(r for r in b["artifacts"]["dta"] if r["vendor_code"])
        r["vendor_code"]="WRONG"
        self.assertIn("CATALOG_PROJECTION_MISMATCH", [
            x["code"] for x in review.verify(b["ledger"],b["artifacts"],b["library"])["issues"]])

    def test_approval_rejects_dependency_whose_evidence_is_uncited_or_source_is_empty(self):
        b=self.sample()
        r=b["artifacts"]["ecrf"][0]
        for key in ("source","catalog"):
            deps=review.dependencies_for(b,"ecrf",r)
            if key=="source":
                deps[key][r["obligation_ids"][0]]={}
            else:
                deps[key]["library_id"]=dict(deps[key]["library_id"], evidence=["unrelated source"])
            with self.assertRaises(ValueError):
                review.approval_record(r,"QA","fixture",deps)

    def test_uncited_assertions_fail_but_null_drafts_pass(self):
        b=self.sample()
        self.assertTrue(review.verify(b["ledger"],b["artifacts"],b["library"])["ok"])
        for family,field,value in (("dmp","threshold",42),("sdtm","sdtm_target","ZZ.XINVALID")):
            a=copy.deepcopy(b["artifacts"])
            a[family][0][field]=value
            res=review.verify(b["ledger"],a,b["library"])
            self.assertIn("UNSUPPORTED_CATALOG_ASSERTION",[i["code"] for i in res["issues"]],family)

    def test_dmp_assertion_requires_applicable_numeric_catalog_threshold(self):
        b=self.sample()
        item=b["library"]["dmp"][0]
        r=next(r for r in b["artifacts"]["dmp"] if r["item_id"]==item["id"])
        r.update(threshold=42,threshold_unit="points");item["threshold"]=42
        def issues():
            return [i["code"] for i in review.verify(b["ledger"],b["artifacts"],b["library"])["issues"]]
        self.assertNotIn("UNSUPPORTED_CATALOG_ASSERTION", issues())
        for value in (True,float("nan"),float("inf"),"42",70):
            with self.subTest(value=value):
                r["threshold"]=value
                self.assertIn("UNSUPPORTED_CATALOG_ASSERTION", issues())
        r["threshold"]=42
        item["specimen"]="contradictory"
        self.assertIn("UNSUPPORTED_CATALOG_ASSERTION", issues())

    def test_sdtm_assertion_requires_exact_approved_evidenced_mapping(self):
        b=self.sample()
        r=next(x for x in b["artifacts"]["sdtm"] if x["concept"]=="Comfort score")
        mapping=dict(id="SYNTHETIC-MAP",concept="Comfort score",domain="QS",variable="QSORRES",
                     approved=True,origin="Synthetic CRF",method="direct",evidence=["fixture:catalog/QS"])
        b["library"]["sdtm"]=[mapping]
        r.update(mapping_id=mapping["id"],sdtm_target="QS.QSORRES",origin=mapping["origin"],method=mapping["method"])
        r["evidence"].extend(mapping["evidence"])
        def issues():
            return [i["code"] for i in review.verify(b["ledger"],b["artifacts"],b["library"])["issues"]]
        self.assertNotIn("UNSUPPORTED_CATALOG_ASSERTION",issues())
        for key,value in (("approved",False),("method","wrong"),("variable","QSOTHER"),("domain","ZZ"),
                          ("origin",""),("unit","kg"),("evidence",[])):
            with self.subTest(key=key):
                old=mapping.get(key)
                mapping[key]=value
                self.assertIn("UNSUPPORTED_CATALOG_ASSERTION",issues())
                mapping[key]=old
