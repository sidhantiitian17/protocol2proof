"""A sourced item-level collection restriction is a veto, not a form-use grant."""
import unittest
from protocol2proof.collection import build_collection
from protocol2proof.crosswalk_prep import _compatible

def item(field="HEIGHT", **kwargs):
    return dict(id="SYN."+field,form_oid="SYN",form_name="Synthetic measure",
                field_oid=field,concept="Synthetic measure",route="edc",evidence=["library!2"],
                **kwargs)

def ob(i, label):
    return dict(id=i,concept="Synthetic measure",activity_name="Synthetic measure",
                encounter_id=i,visit_label=label,route="EDC",evidence=["schedule!"+i])

def fixture():
    return item(collection_note_raw="Collect at screening only.",
                source_cells={"Collection rule / note":"library!N2"})

def build(rows, obs, partial):
    return build_collection(dict(study_id="X",obligations=obs),
        dict(collection=rows,collection_semantics_partial=partial))

class ExclusiveVisit(unittest.TestCase):
    def test_reuse_veto_and_positive_screening_control(self):
        obs=[ob("a","Visit 1 – Screening"),ob("b","Day 1"),ob("c","Re-screening"),
             ob("d","Screening or follow-up"),ob("e",None)]
        r=build([fixture()],obs,False)["ecrf"]
        self.assertEqual([True,False,False,False,False],[x["classification"]=="Reused" for x in r])
        self.assertTrue(all(x["classification"] is None and not x["field_oid"] for x in r[1:]))
        self.assertIn("library!N2",r[0]["evidence"])
        self.assertEqual([True,False,False,False,False],[_compatible(o,fixture()) for o in obs])

    def test_cache_cannot_borrow_a_screening_hint_at_followup_in_either_order(self):
        for labels in (("Screening","Follow-up"),("Follow-up","Screening")):
            rows=build([fixture()],[ob(str(i),s) for i,s in enumerate(labels)],True)["ecrf"]
            self.assertEqual([s=="Screening" for s in labels],[bool(r["candidate_forms"]) for r in rows])
            self.assertTrue(all(r["field_oid"] is None for r in rows))

    def test_unmistakable_screening_restriction_never_leaks_followup(self):
        for note in ("Collect only at screening.", "Collected at screening only.",
                     "Only collect this item at screening.", "Screening only.",
                     "Only collected during screening.", "At screening only.",
                     "Do not collect after screening."):
            with self.subTest(note=note):
                x=fixture();x["collection_note_raw"]=note
                row=build([x],[ob("late","Follow-up")],False)["ecrf"][0]
                self.assertIsNone(row["classification"])
                self.assertFalse(_compatible(ob("late","Follow-up"),x))
        for note in ("Collect only at screening.", "Collected at screening only.",
                     "Only collect this item at screening.", "Screening only."):
            with self.subTest(note=note):
                x=fixture();x["collection_note_raw"]=note
                self.assertTrue(_compatible(ob("scr","Screening"),x))
        for note in ("Screening only if eligible.", "Only collected during screening if selected.",
                     "Do not collect after screening.", "Collect only at week 3."):
            with self.subTest(note=note):
                x=fixture();x["collection_note_raw"]=note
                self.assertFalse(_compatible(ob("scr","Screening"),x))

    def test_an_independent_field_is_not_vetoed_by_its_sibling(self):
        other=item("OTHER")
        r=build([fixture(),other],[ob("x","Follow-up")],False)["ecrf"][0]
        self.assertEqual("OTHER", r["field_oid"])
        self.assertNotIn("library!N2",r["evidence"])

    def test_verifier_rejects_preexisting_followup_reuse_after_scope_change(self):
        from protocol2proof import demo
        from protocol2proof.service import compile_study, FAMILIES
        from protocol2proof.review import verify
        p=demo.protocol(); lib=demo.library(); before=compile_study(p,lib)
        lib["collection"][0].update(collection_note_raw="Collect at screening only.",
                                    source_cells={"Collection rule / note":"fixture:source-note"})
        stale=verify(before["study"],{k:before["artifacts"][k] for k in FAMILIES},lib,source_payload=p)
        self.assertFalse(stale["ok"])
        self.assertTrue(any(i["code"]=="CATALOG_SCOPE_MISMATCH" for i in stale["issues"]))

    def test_verifier_requires_cited_screening_witness_on_item_reuse(self):
        from protocol2proof import demo
        from protocol2proof.service import compile_study,FAMILIES
        from protocol2proof.review import verify
        p=demo.protocol();lib=demo.library()
        p["study"]["versions"][0]["studyDesigns"][0]["encounters"][0]["label"]="Screening"
        lib["collection"][0].update(collection_note_raw="Collect at screening only.",
                                    source_cells={"Collection rule / note":"fixture:scope-literal"})
        b=compile_study(p,lib)
        arts={k:b["artifacts"][k] for k in FAMILIES}
        self.assertFalse(any(i["code"] in {"UNSUPPORTED_CITATION","CATALOG_SCOPE_MISMATCH"}
                             for i in b["verification"]["issues"]))
        for f in ("ecrf","cdash"):
            r=next(r for r in arts[f] if r.get("library_id"))
            r["evidence"]=[e for e in r["evidence"] if e!="fixture:scope-literal"]
        self.assertTrue(any(i["code"]=="CATALOG_PROJECTION_MISMATCH" for i in
                            verify(b["study"],arts,lib,source_payload=p)["issues"]))

    def test_required_is_not_exclusive_and_extra_qualifiers_never_ignored(self):
        nonexclusive=item(collection_note_raw="Required at post-baseline assessments.")
        self.assertTrue(_compatible(ob("a","Screening"),nonexclusive))
        self.assertTrue(_compatible(ob("a","Screening"),item(collection_note_raw="Required if not collected.")))
        for note in ("Collect at screening only; if locally eligible.", "Collect at screening or week 3 only."):
            with self.subTest(note=note):
                x=fixture();x["collection_note_raw"]=note
                self.assertFalse(_compatible(ob("x","Screening"),x))
        x=fixture();x["source_cells"]={}
        self.assertFalse(_compatible(ob("x","Screening"),x))

if __name__=="__main__":unittest.main()
