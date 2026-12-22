"""Synthetic sources only. No field/visit or clinical labels from a study."""
import hashlib
import io
import unittest
from docx import Document

from protocol2proof.ingest import load_protocol
from protocol2proof.reconcile import compare_docx
from protocol2proof.provenance import value_issues
from test_ingest import example, ext
from test_reconcile import document, ledger, table


class ExplicitFacets(unittest.TestCase):
    def test_source_without_new_metadata_preserves_existing_approval_binding(self):
        self.assertTrue(all("source_facets" not in row for row in load_protocol(example())["obligations"]))

    def test_declared_text_scoped_to_its_owner_with_exact_pointer(self):
        p = example()
        v = p["study"]["versions"][0]
        a, b = v["studyDesigns"][0]["activities"][0], v["biomedicalConcepts"][0]
        a["extensionAttributes"] += [ext("category", "Scheduling"), ext("m11Section", "9.2")]
        b["extensionAttributes"] += [ext("panel", "Fixture Panel"), ext("fastingRequired", "No")]
        out = load_protocol(p)
        x, y = out["obligations"][:2]
        self.assertEqual(set(x["source_facets"]), {"activity_category","m11_section","panel","fasting_required"})
        self.assertNotIn("panel", y["source_facets"])
        self.assertEqual(x["source_facets"]["fasting_required"]["value"], "No")  # not Boolean coercion
        for facet in x["source_facets"].values():
            self.assertEqual(facet["status"], "declared")
            ref, = facet["evidence"]
            self.assertTrue(out["source_coordinates"][ref])
            node = p
            for part in ref[1:].split("/"):
                node = node[int(part)] if isinstance(node,list) else node[part]
            self.assertEqual(node,facet["value"])
        self.assertEqual(x["condition_scopes"], y["condition_scopes"])

    def test_no_ambiguous_malformed_or_foreign_source_promotion(self):
        p=example()
        c=p["study"]["versions"][0]["biomedicalConcepts"][0]
        c["extensionAttributes"] += [ext("panel","A"),ext("panel","B"),ext("fastingRequired", True),
            {"url":"https://other.site/usdm-ext/category","valueString":"invented"}]
        x=load_protocol(p)["obligations"][0]["source_facets"]
        self.assertEqual(x["panel"]["status"],"ambiguous")
        self.assertEqual(len(x["panel"]["evidence"]),2)
        self.assertEqual(x["fasting_required"]["status"],"invalid")
        for k in x: self.assertNotIn("value",x[k])
        self.assertNotIn("activity_category",x)

    def test_no_cited_facet_value_or_owner_can_be_replaced_in_derived_row(self):
        p=example()
        a=p["study"]["versions"][0]["studyDesigns"][0]["activities"][0]
        a["extensionAttributes"] += [ext("category","Schedule scope")]
        row=load_protocol(p)["obligations"][0]
        self.assertFalse(list(value_issues(row,p)))
        row["source_facets"]["activity_category"]["value"]="Injected"
        self.assertTrue(any(k=="source_facets" for _,k in value_issues(row,p)))
        row["source_facets"]["activity_category"]["value"]="Schedule scope"
        row["source_facets"]["activity_category"]["evidence"]=row["evidence"][:1]
        self.assertTrue(any(k=="source_facets" for _,k in value_issues(row,p)))


class ExplicitM11(unittest.TestCase):
    def read(self, paragraphs, version="1"):
        d=Document(io.BytesIO(document(version=version)))
        for text in paragraphs:d.add_paragraph(text)
        buf=io.BytesIO();d.save(buf);raw=buf.getvalue()
        return compare_docx(raw, ledger()), raw

    def test_capture_neutral_verbatim_names_in_both_positive_and_negative_clauses(self):
        text=("At the scheduled visit record source details. Prior values are not recorded on the Amber History form; "
              "new values are recorded on the Blue Event form when needed.")
        out,raw=self.read([text])
        mentions=out["form_mentions"]
        self.assertEqual(mentions["docx_sha256"],hashlib.sha256(raw).hexdigest())
        self.assertEqual([m["text"] for m in mentions["rows"]],["Amber History form","Blue Event form"])
        for m in mentions["rows"]:
            self.assertEqual(text[slice(*m["span"])],m["text"])
            self.assertEqual(m["paragraph_sha256"],hashlib.sha256(text.encode()).hexdigest())
            self.assertEqual(m["status"],"mention_only")
            self.assertEqual(m["paragraph_ref"],"paragraph:1")
            for field in ("form_oid","visit_id","activity_id","approved"):self.assertNotIn(field,m)
        self.assertEqual(out["readiness"],"schedule_cells_match")

    def test_generic_forms_and_document_mismatch_not_positive_evidence(self):
        x,_=self.read(["Events are recorded on a dedicated form."])
        self.assertEqual(x["form_mentions"]["rows"],[])
        x,_=self.read(["Results are entered on the Blue Event form."],version="different")
        self.assertFalse(x.get("form_mentions",{}).get("rows"))

    def test_event_method_preserves_verbatim_event_scope_and_timing_but_not_visit(self):
        d=Document(io.BytesIO(document()))
        table(d,[["Event Type","Reportable Period Start","Reportable Period End","Timing for Reporting to Sponsor","Method"],
                 ["Amber thing","First contact","End of follow-up","Within source interval","Amber form / phone"]])
        table(d,[["Event Type","Method","Method"],["Ambiguous","Blue form","Amber form"]])
        table(d,[["Event Type","Reportable Period Start","Reportable Period End","Timing for Reporting to Sponsor","Method"],
                 ["","First contact","End","Immediately","Ghost form"]])
        out=io.BytesIO();d.save(out)
        m,=compare_docx(out.getvalue(),ledger())["form_mentions"]["reporting_methods"]
        self.assertEqual(m["status"],"reporting_method_only")
        self.assertEqual(m["cells"]["method"],{"text":"Amber form / phone","ref":"table:6/row:2/col:5"})
        self.assertEqual(m["cells"]["event_type"]["text"],"Amber thing")
        self.assertEqual(m["cells"]["reportable_period_end"]["text"],"End of follow-up")
        self.assertFalse({"form_oid","visit_id","approved"} & m.keys())
