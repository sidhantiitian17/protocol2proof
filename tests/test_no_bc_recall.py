"""Synthetic controls: no reference labels, study fixtures, or sponsor crosswalks."""
from copy import deepcopy
from io import BytesIO
import unittest

from docx import Document
from protocol2proof.recall_no_bc import nominate_no_bc, read_m11_paragraphs


def obligation(name="Docetaxel administration", section="12.2", **changes):
    root = "/study/versions/0/studyDesigns/0/activities/0"
    return dict(dict(activity_id="CURR", activity_name=name, concept_id=None, design_id="D",
        encounter_id="E", instance_id="I", timeline_id="T", route="EDC", source="EDC",
        evidence=[root], route_evidence=[root+"/extensionAttributes/0/valueString"],
        description_evidence=[root+"/description"], condition_scopes=[], description="",
        source_facets={"m11_section":{"status":"declared","value":section,"evidence":[root+"/extensionAttributes/1/valueString"]},
                       "activity_category":{"status":"declared","value":"Trial intervention","evidence":[root+"/extensionAttributes/2/valueString"]}},
    ), **changes)


def forms(**mapping):
    return {oid:dict(name=name, domain=domain, route="EDC", is_log=False, evidence=[f"catalogue:{oid}"])
            for oid, (name, domain) in mapping.items()}


def infer(ob, cat, paragraphs=()):
    row,=nominate_no_bc(ob, cat, study="SYNTHETIC", version="3", paragraphs=paragraphs)
    return row


def docx(ob, sentences, *, section="12.2", v="3", activity_id=None, duplicate_title=False, style="Heading 2"):
    doc = Document()
    cover = doc.add_table(rows=1, cols=2)
    for cell,text in zip(cover.rows[0].cells,("Item","Entry")): cell.text=text
    for key,value in [("Sponsor Protocol Identifier","SYNTHETIC"),("Version Number",v)]:
        for cell,text in zip(cover.add_row().cells,(key,value)): cell.text=text
    appendix = doc.add_table(rows=1, cols=2)
    for cell,text in zip(appendix.rows[0].cells,("USDM activity ID","Activity")): cell.text=text
    for cell,text in zip(appendix.add_row().cells,(activity_id or ob["activity_id"],ob["activity_name"])): cell.text=text
    if duplicate_title:
        for cell,text in zip(appendix.add_row().cells,("RIVAL",ob["activity_name"])): cell.text=text
    doc.add_paragraph(section+" Current protocol procedures",style)
    for s in sentences: doc.add_paragraph(s)
    b=BytesIO();doc.save(b);return b.getvalue()


class NoBCGate(unittest.TestCase):
    def test_only_exact_distinctive_title_no_ranking_no_oid_guess(self):
        ob=obligation()
        cat=forms(CURRENT=("Docetaxel administration","EX"), WRONG=("Gene therapy administration","EX"))
        row=infer(ob,cat)
        self.assertEqual((row["form_oid"],row["evidence_class"]),("CURRENT","exact_source_title"))
        self.assertEqual(row["status"],"pending")
        self.assertTrue(row["review_only"])
        self.assertFalse(row["clinical_signoff"])
        self.assertNotIn("cells",row)
        self.assertEqual(infer(ob,{"WRONG":cat["WRONG"]})["form_oid"],None)
        cat["ANOTHER"] = deepcopy(cat["CURRENT"])
        self.assertEqual(infer(ob,cat)["reason"],"ambiguous_exact_form")
        generic=obligation("Study assessment", source_facets={})
        self.assertEqual(infer(generic,forms(NA=("Study assessment","EX")))["form_oid"],None)

    def test_positive_bound_description_and_hard_clinical_guard(self):
        good=obligation(description="Record on the Treatment Exposure form.")
        cat=forms(TREAT=("Treatment Exposure","EX"))
        self.assertEqual(infer(good,cat)["evidence_class"],"bound_usdm_description")
        wrong=obligation(description="Record on the Gene Therapy Administration form.")
        self.assertEqual(infer(wrong,forms(GENE=("Gene Therapy Administration","EX")))["form_oid"],None)
        current=obligation("Current breast surgery",description="Record on the Family History form.",source_facets={})
        self.assertEqual(infer(current,forms(FAM=("Family History","MH")))["form_oid"],None)

    def test_deny_parenthetical_conditions_negation_historical_other_activity(self):
        cat=forms(TREAT=("Treatment Exposure","EX"), EXACT=("Docetaxel administration","EX"))
        for description in ("Do not record on the Treatment Exposure form.",
                            "If the patient is eligible, record on the Treatment Exposure form.",
                            "Record on the Treatment Exposure form for cohort Blue.",
                            "A previous activity is recorded on the Treatment Exposure form.",
                            "Do not use for current doses. Record on the Treatment Exposure form.",
                            "Record on the Treatment Exposure form only as needed."):
            self.assertIsNone(infer(obligation(description=description),cat)["form_oid"],description)
        self.assertIsNone(infer(obligation(condition_scopes=[{"text":"Cohort specific"}]),cat)["form_oid"])

    def test_m11_exact_bound_witness_and_same_study_section(self):
        ob=obligation()
        cat=forms(TREAT=("Treatment Exposure","EX"))
        ledger={"study_id":"SYNTHETIC","version":"3","obligations":[ob]}
        claim="Docetaxel administration is recorded on the Treatment Exposure form."
        paragraphs=read_m11_paragraphs(docx(ob,[claim]),ledger)
        row=infer(ob,cat,paragraphs)
        self.assertEqual(row["evidence_class"],"bound_m11_assignment")
        self.assertRegex(row["evidence"][-1],r"m11:[a-f0-9]{64}/paragraph:2$")
        for altered_doc in (docx(ob,[claim],v="2"),docx(ob,[claim],section="12.3"),
                            docx(ob,[claim],activity_id="OTHER"),docx(ob,[claim],duplicate_title=True),
                            docx(ob,[claim],style="Normal"),docx(ob,[claim.replace("Docetaxel","Other")]),
                            docx(ob,[claim.replace("is","is not",1)])):
            self.assertIsNone(infer(ob,cat,read_m11_paragraphs(altered_doc,ledger))["form_oid"])
        self.assertIsNone(infer(ob,cat,[{"text":claim,"ref":"paragraph:2"}])["form_oid"])
        self.assertIsNone(infer(dict(ob,activity_id="OTHER"),cat,paragraphs)["form_oid"])

    def test_heading_history_cohort_must_not_support_current_procedure(self):
        act=obligation()
        claim="Docetaxel administration is recorded on the Treatment Exposure form."
        ledger={"study_id":"SYNTHETIC","version":"3","obligations":[act]}
        original=docx(act,[claim])
        cat=forms(TREAT=("Treatment Exposure","EX"))
        for heading in ("12.2 Prior treatment records", "12.2 Paediatric patients", "12.2 Family History"):
            doc=Document(BytesIO(original))
            doc.paragraphs[0].text=heading
            b=BytesIO();doc.save(b)
            self.assertIsNone(infer(act,cat,read_m11_paragraphs(b.getvalue(),ledger))["form_oid"],heading)

    def test_document_conflicts_cannot_fall_back_to_exact_title_or_ignore_neighbors(self):
        ob=obligation()
        claim="Docetaxel administration is recorded on the Treatment Exposure form."
        exact_negative="Docetaxel administration is not recorded on the Docetaxel administration form."
        ledger={"study_id":"SYNTHETIC","version":"3","obligations":[ob]}
        cat=forms(TREAT=("Treatment Exposure","EX"), EXACT=("Docetaxel administration","EX"))
        for paragraphs in (["The following applies only to participants in the pediatric cohort.",claim],
                           [claim,"Do not use the Treatment Exposure form for current participants."],
                           [exact_negative]):
            result=infer(ob,cat,read_m11_paragraphs(docx(ob,paragraphs),ledger))
            self.assertIsNone(result["form_oid"],paragraphs)
            self.assertEqual(result["reason"],"documented_scope_conflict")
        # A contrary sentence about another form is not a veto.
        ps=["Do not use the Dermatology History form for current participants.",claim]
        self.assertEqual(infer(ob,cat,read_m11_paragraphs(docx(ob,ps),ledger))["form_oid"],"TREAT")

    def test_ancestor_veto_and_independent_sibling_positive(self):
        ob=obligation()
        claim="Docetaxel administration is recorded on the Treatment Exposure form."
        ledger={"study_id":"SYNTHETIC","version":"3","obligations":[ob]}
        cat=forms(TREAT=("Treatment Exposure","EX"), EXACT=("Docetaxel administration","EX"))
        doc=Document(BytesIO(docx(ob,[claim])))
        doc.paragraphs[0].insert_paragraph_before("12 Prior or discontinued interventions",style="Heading 1")
        b=BytesIO();doc.save(b)
        item=infer(ob,cat,read_m11_paragraphs(b.getvalue(),ledger))
        self.assertIsNone(item["form_oid"])
        self.assertEqual(item["reason"],"documented_scope_conflict")

        doc=Document(BytesIO(docx(ob,[claim])))
        doc.paragraphs[0].insert_paragraph_before("12 Current interventions",style="Heading 1")
        doc.paragraphs[1].insert_paragraph_before("12.1 Prior or discontinued interventions",style="Heading 2")
        doc.paragraphs[2].insert_paragraph_before("The following applies only to previous interventions.")
        b=BytesIO();doc.save(b)
        self.assertEqual(infer(ob,cat,read_m11_paragraphs(b.getvalue(),ledger))["form_oid"],"TREAT")

    def test_orphan_pending_and_foreign_route_or_bc(self):
        row=infer(obligation(),{})
        self.assertIsNone(row["form_oid"])
        self.assertEqual(row["evidence_class"],"orphan")
        self.assertEqual(row["reason"],"no_documented_catalogue_match")
        self.assertEqual(nominate_no_bc(obligation(evidence=[]),{},study="SYNTHETIC",version="3"),[])
        self.assertEqual(nominate_no_bc(obligation(concept_id="BC-1"),{},study="SYNTHETIC",version="3"),[])
        unsafe=infer(obligation(route="vendor",source="central laboratory"),forms(TREAT=("Docetaxel administration","EX")))
        self.assertIsNone(unsafe["form_oid"])
        self.assertEqual(unsafe["reason"],"collection_route_unverified")

    def test_conflicting_positive_sources_are_not_authority(self):
        ob=obligation(description="Record on the Treatment Exposure form.")
        ledger={"study_id":"SYNTHETIC","version":"3","obligations":[ob]}
        paras=read_m11_paragraphs(docx(ob,["Docetaxel administration is recorded on the Dose Delivery form."]),ledger)
        cat=forms(TREAT=("Treatment Exposure","EX"), DOSE=("Dose Delivery","EX"))
        row=infer(ob,cat,paras)
        self.assertEqual((row["form_oid"],row["reason"]),(None,"conflicting_documented_forms"))
