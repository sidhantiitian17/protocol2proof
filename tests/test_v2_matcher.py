"""Opt-in source witnesses with synthetic-only controls."""
import copy
import unittest

from protocol2proof.recall_matcher import predict
from test_recall_matcher import design, form


def ext(name, value):
    return {"url": "https://nest3.0/usdm-ext/" + name, "valueString": value}


def attach(doc, specs):
    v = doc["study"]["versions"][0]
    v["studyDesigns"][0]["activities"][0]["biomedicalConceptIds"] = [x["id"] for x in specs]
    v["biomedicalConcepts"] = specs
    return doc


def bc(id, name, fields, domain="AX", **attrs):
    return dict(id=id, name=name,
        extensionAttributes=[ext("targetSdtmDomain", domain)] + [ext(k, v) for k, v in attrs.items()],
        properties=[dict(id=f"{id}-{i}", name=question, label=question, datatype=dtype,
                         isEnabled=True, isRequired=True)
                    for i, (question, dtype) in enumerate(fields)])


def field(id, q, datatype, **kw):
    return dict(id=id, question=q, datatype=datatype, evidence=[f"catalogue:row:{id}"], **kw)


def run(doc, forms, toggles=None, **kw):
    return predict(doc, forms, study="DEMO", version="1",
                   v2=True, v2_components=toggles, **kw)


class SourceAdapters(unittest.TestCase):
    def test_all_linked_bcs_need_an_injective_typed_witness(self):
        doc = attach(design("Amber archive"), [
            bc("C1", "Amber staging", [("Amber staging class", "string"), ("Amber deposit grade", "integer")]),
            bc("C2", "Amber measurement", [("Amber cross section", "decimal"), ("Amber measurement date", "date")])])
        fields = [field("FA", "Amber staging class", "text"), field("FB", "Amber deposit grade", "integer"),
                  field("FC","Amber cross section", "float"), field("FD","Amber measurement date", "date")]
        forms = {"X": form("Amber staging and amber measurement", fields=fields, evidence=["catalogue:form"])}
        row, = run(doc, forms)
        self.assertEqual((row["id"], row["cells"]), ("X", ["E", "F"]))
        witness = row["provenance"][0]
        self.assertEqual(witness["basis"], "v2_typed_coverage")
        self.assertIn("catalogue:row:FA", witness["evidence"])
        self.assertIn("catalogue:row:FD", witness["evidence"])
        self.assertEqual({p["concept_id"] for p in witness["field_witnesses"]}, {"C1", "C2"})

        for mutated in (fields[:2], fields[:-1]+[field("FD", "Amber measurement date", "time")],
                        fields[:-1]+[field("FC", "Amber measurement date", "date")],
                        fields[:-1]+[field("FD", "Amber measurement date", "date", role="derived_read_only")],
                        fields[:-1]+[field("FD", "Amber measurement date", "date", domain="ZX")]):
            rows = run(doc, {"X": dict(forms["X"], fields=mutated)})
            self.assertTrue(all(r["id"]!="X" or not r["cells"] for r in rows))

        baseline = predict(doc, forms, study="DEMO", version="1")
        self.assertEqual(run(doc, forms, frozenset()), baseline)
        self.assertEqual(run(doc, forms, {"lab_route", "lesion_bundle"}), baseline)
        with self.assertRaises(ValueError):
            run(doc, forms, {"unregistered"})

    def test_generic_or_wrong_analyte_is_not_field_coverage(self):
        props = [("Concentration result", "decimal"), ("Upper reference limit", "decimal"),
                 ("Sample date", "date")]
        src = attach(design("Fasting calcium evaluation"), [bc("C", "Fasting calcium", props)])
        forms = {"X": form("Fasting glucose evaluation", fields=[field(f"F{i}", q, t) for i, (q, t) in enumerate(props)])}
        self.assertFalse(any(r["id"] == "X" and r["cells"] for r in run(src, forms)))
        # Even a fully generic exact metadata overlap can never decide reuse.
        forms["X"]["name"] = "Fasting calcium laboratory work"
        self.assertFalse(any(r["id"] == "X" and r["cells"] for r in run(src, forms)))

    def test_lab_sample_tracking_is_not_vendor_result(self):
        src = attach(design("Serum amber assay", source="Central laboratory (external)"),
                     [bc("C", "Serum amber", [], domain="LB", proposedTestCode="AMBER",
                         specimen="serum")])
        forms = {
            "COLL": form("Laboratory Sample Collection", domain="LB", description="Collection details for central laboratory samples.",
                         fields=[field("C","Was a laboratory sample collected?", "codelist"),
                                 field("D","What is the date of collection?", "date")]),
            "RESULT": form("Local Laboratory Results", domain="LB", fields=[field("R","Serum amber value","float")])
        }
        row, = run(src, forms)
        self.assertEqual((row["id"], row["cells"], row["pending"]), ("COLL", [], ["E","F"]))
        self.assertEqual(row["provenance"][0]["basis"], "v2_lab_collection")
        fixture = copy.deepcopy(src)
        activity = fixture["study"]["versions"][0]["studyDesigns"][0]["activities"][0]
        activity["description"] = "Site records sample collection in EDC."
        row, = run(fixture, forms)
        self.assertEqual((row["id"], row["cells"]), ("COLL", ["E", "F"]))
        self.assertEqual(run(src, forms, {"field_coverage"}), [])
        # Ambiguous rival tracking form, non-affirmative activity, or no specimen.
        self.assertEqual(run(src, {**forms, "COLL2":forms["COLL"]}), [])
        activity["description"] = "Site does not record sample collection in EDC."
        self.assertEqual(run(fixture, forms), [])
        fixture = copy.deepcopy(src)
        fixture["study"]["versions"][0]["biomedicalConcepts"][0]["extensionAttributes"].pop()
        self.assertEqual(run(fixture, forms), [])

    def test_criterion_bundle_uses_declared_four_roles_and_version(self):
        forms = {"X0": form("Tumor Identification RECIST 1.1", "TU"),
                 "X1": form("Target Lesion Measurements RECIST 1.1", "TR"),
                 "X2": form("Non-Target Lesion Assessment RECIST 1.1", "TR"),
                 "X3": form("New Lesion Assessment", "TU", keywords="RECIST 1.1"),
                 "OLD":form("Non-Target Lesion Assessment RECIST 1.0", "TR")}
        src = design("CT or MRI lesion identification and measurement (RECIST 1.1)")
        rows = run(src, forms)
        self.assertEqual({p["id"] for p in rows if p["cells"]}, {"X0","X1","X2","X3"})
        self.assertTrue(all(r["provenance"][0]["basis"]=="v2_lesion_bundle" for r in rows))
        specific = design("CT or MRI lesion identification and measurement (RECIST 1.1)", "Site imaging; BICR (external)")
        self.assertEqual({r["id"] for r in run(specific, forms) if r["pending"]}, {"X0","X1","X2","X3"})
        self.assertFalse(any(r["cells"] for r in run(specific, forms)))
        for name in ("No lesion identification and measurement (RECIST 1.1)",
                     "Non-specific imaging (RECIST 1.1)",
                     "Lesion identification and measurement (RECIST 1.10)",
                     "Lesion identification and measurement (RECIST 1.0 or RECIST 1.1)"):
            self.assertFalse(any(r["kind"]=="library" for r in run(design(name), forms)))
        self.assertFalse(any(r["id"].startswith("X") for r in run(src, {k:v for k,v in forms.items() if k!="X3"})))
        self.assertFalse(any(r["id"].startswith("X") for r in run(src, forms, {"field_coverage"})))

    def test_conflicting_catalogue_identity_and_conditional_use_are_not_emitted(self):
        doc = attach(design("Amber staging archive"),
                     [bc("C","Amber staging", [("Amber staging class","string"),("Amber lesion stage","integer")])])
        typed = form("Amber staging record", fields=[field("A","Amber staging class","text"),
                                                        field("B","Amber lesion stage","integer")])
        rows = run(doc, {"TYPED":typed, "EXACT":form("Amber staging archive")})
        self.assertTrue(all(not r["cells"] for r in rows))
        self.assertEqual({r["id"] for r in rows if r["pending"]}, {"TYPED","EXACT"})
        doc["study"]["versions"][0]["studyDesigns"][0]["activities"][0]["description"] = "Perform only if imaging is positive."
        row, = run(doc, {"TYPED":typed})
        self.assertEqual((row["cells"], row["pending"]), ([], ["E","F"]))

    def test_lab_whole_form_contains_no_hidden_result_destination(self):
        src = attach(design("Serum amber assay","Central laboratory (external)"),
                     [bc("C","Serum amber",[],domain="LB", proposedTestCode="AMBER",specimen="serum")])
        forms = {"HYBRID": form("Laboratory Sample Collection", "LB",
                     fields=[field("C","Was a laboratory sample collected?","codelist"),
                             field("D","Date of collection","date"),
                             field("R","Serum amber assay result","float",role="derived_read_only")])}
        self.assertFalse(run(src, forms))

    def test_no_bc_destination_guard_blocks_unsafe_trial_intervention(self):
        doc = design("Amber intervention")
        a = doc["study"]["versions"][0]["studyDesigns"][0]["activities"][0]
        a["extensionAttributes"].append(ext("category", "Trial intervention"))
        forms = {"WRONG": form("Amber intervention", "CM")}
        self.assertFalse(any(r["id"]=="WRONG" and r["cells"] for r in run(doc, forms)))
        self.assertEqual(predict(doc, forms, study="DEMO", version="1")[0]["cells"], ["E","F"])

if __name__ == "__main__":
    unittest.main()
