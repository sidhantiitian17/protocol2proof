import unittest
from protocol2proof.research_nominations import nominate
from test_recall_matcher import design, form as base_form


def form(name, domain="AX", log=False, **kw):
    if "fields" not in kw and kw.get("questions"):
        kw["fields"]=[dict(id="Q"+str(i),question=q,datatype="text",role="direct_collection",evidence=["catalogue:field:"+str(i)])
                      for i,q in enumerate(kw["questions"])]
    return base_form(name,domain,log,**kw)


def infer(doc, forms, **kw):
    return nominate(doc, forms, study="DEMO", version="1", **kw)


def with_bc(name, label, domain, questions, route="EDC"):
    doc=design(name, route)
    version=doc["study"]["versions"][0]
    a=version["studyDesigns"][0]["activities"][0]
    a["biomedicalConceptIds"]=["C"]
    version["biomedicalConcepts"]=[{"id":"C","name":label,
      "properties":[{"id":f"P{i}","name":q,"datatype":"text","isEnabled":True} for i,q in enumerate(questions)],
      "extensionAttributes":[{"url":"https://nest3.0/usdm-ext/"+k,"valueString":v}
       for k,v in [("targetSdtmDomain",domain),("proposedTestCode","DEMO-CODE")]]}]
    return doc


class ResearchNominations(unittest.TestCase):
    def test_weighted_keywords_and_review_only(self):
        rows=infer(design("Haematology review"),{"P":form("Panel collection",keywords="hematology"),"Q":form("Other measure")})
        row,=rows
        self.assertEqual((row["id"],row["cells"]),("P",["E","F"]))
        self.assertTrue(row["review_only"])
        self.assertFalse(row["clinical_signoff"])

    def test_ambiguous_unknown_and_condition_remain_pending(self):
        for route in ("EDC","unclear"):
            p=infer(design("Amber count",route),{"P":form("Amber count"),"Q":form("Amber count")})
            self.assertTrue(p)
            self.assertTrue(all(r["cells"]==[] and r["pending"]==["E","F"] for r in p))
        d=design("Amber count")
        d["study"]["versions"][0]["conditions"]=[{"id":"C","text":"Only for cohort blue","appliesToIds":["I2"]}]
        row,=infer(d,{"P":form("Amber count")})
        self.assertEqual(row["cells"],["E"])
        self.assertEqual(row["pending"],["F"])

    def test_coverage_same_domain_and_disabled(self):
        d=with_bc("Amber densitometry","Amber density","AX",["Amber subtype","Amber location"])
        fs={"GOOD":form("Densitometry record",questions=["What is the Amber subtype?","Amber location"]),
              "WRONG":form("Amber density","ZZ",questions=["Amber subtype","Amber location"])}
        row,=infer(d,fs)
        self.assertEqual(row["id"],"GOOD")
        self.assertTrue(any(p["basis"]=="research_field_coverage" for p in row["provenance"]))
        self.assertFalse(any(p["basis"]=="research_field_coverage" for r in infer(d,fs,disabled={"field_coverage"}) for p in r["provenance"]))

    def test_unsupported_biomedical_concept_does_not_fall_through_to_text(self):
        d=with_bc("Amber density","Amber density","AX",["Amber subtype","Amber location"])
        f={"WEAK":form("Amber density",questions=["Different question"])}
        row,=infer(d,f)
        self.assertEqual(row["kind"],"proposed_new")
        self.assertEqual(row["domain"],"ax")
        self.assertEqual(row["cells"],["E","F"])
        self.assertEqual(row["pending"],["LOGS"])
        row,=infer(d,f,disabled=["field_coverage"])
        self.assertEqual(row["id"],"WEAK")
        self.assertEqual(row["cells"],["E","F"])

    def test_multiple_concepts_cannot_hide_an_unsupported_member(self):
        d=with_bc("Amber density","Amber density","AX",["Amber subtype","Amber location"])
        v=d["study"]["versions"][0]
        v["studyDesigns"][0]["activities"][0]["biomedicalConceptIds"].append("OTHER")
        v["biomedicalConcepts"].append({"id":"OTHER","name":"Second concept","properties":[
            {"id":"OP1","name":"Additional criterion","datatype":"text","isEnabled":True},
            {"id":"OP2","name":"Identifier state","datatype":"text","isEnabled":True}],
            "extensionAttributes":[{"url":"https://nest3.0/usdm-ext/targetSdtmDomain","valueString":"AX"}]})
        f={"ONE_ONLY":form("Amber density",questions=["Amber subtype","Amber location"])}
        row,=infer(d,f)
        self.assertEqual(row["kind"],"proposed_new")
        self.assertEqual(row["cells"],["E","F"])
        v["biomedicalConcepts"][-1]["extensionAttributes"][0]["valueString"]="DIFF"
        rows=infer(d,f)
        self.assertTrue(rows)
        self.assertTrue(all(not r["cells"] and r["pending"] for r in rows))

    def test_short_question_aliases_never_double_count_types_or_one_oid(self):
        d=with_bc("Amber densitometry","Amber density","AX",["Amber subtype","Amber location"])
        v=d["study"]["versions"][0]
        v["biomedicalConcepts"][0]["properties"][0]["label"]="A separately worded source label"
        fields=[{"id":"Q1","question":"Enter category", "short_question":"Amber subtype",
                 "datatype":"text","role":"direct_collection","evidence":["catalogue:1"]},
                {"id":"Q2","question":"Enter region", "short_question":"Amber location",
                 "datatype":"text","role":"direct_collection","evidence":["catalogue:2"]}]
        row,=infer(d,{"FORM":form("Amber density",fields=fields)})
        self.assertEqual(row["id"],"FORM")
        self.assertEqual({m["field_oid"] for m in row["provenance"][0]["field_witnesses"]},{"Q1","Q2"})
        for change in ({"id":"Q1"},{"datatype":"date"},{"role":"derived_read_only"}):
            row,=infer(d,{"FORM":form("Amber density",fields=[fields[0],dict(fields[1],**change)])})
            self.assertEqual(row["kind"],"proposed_new",change)

    def test_versioned_family_does_not_cross_criterion_editions(self):
        d=design("RECIST 1.1 lesion identification and measurement")
        fs={"ID":form("Lesion inventory","TU",keywords="RECIST 1.1"),
            "MEAS":form("Lesion readings","TR",keywords="RECIST 1.1"),
            "OLD":form("Lesion images","TR",keywords="RECIST 1.0")}
        self.assertEqual({r["id"] for r in infer(d,fs) if r["cells"]},{"ID","MEAS"})
        self.assertFalse(any(w["basis"]=="research_lesion_bundle" for r in infer(d,fs,disabled=["lesion_bundle"]) for w in r["provenance"]))

    def test_vendor_lab_only_nominates_collection_if_declared(self):
        fs={"TRACK":form("Laboratory Sample Collection","LB",questions=["Was a laboratory sample collected?","Collection date"]),
            "RESULT":form("Central analyte results","LB",questions=["Alpha concentration","Alpha result"])}
        d=with_bc("Serum sample collection","Alpha concentration","LB",["Alpha concentration","Alpha result"],"central laboratory")
        row,=infer(d,fs)
        self.assertEqual((row["id"],row["cells"]),("TRACK",["E","F"]))
        self.assertFalse(any(r["cells"] for r in infer(d,fs,disabled=["lab_route"])))
        d["study"]["versions"][0]["studyDesigns"][0]["activities"][0]["name"]="Central analyte results"
        row,=infer(d,fs)
        self.assertEqual((row["id"],row["cells"]),("TRACK",["E","F"]))
        self.assertEqual(row["provenance"][0]["basis"],"research_lab_collection_hypothesis")
        a=d["study"]["versions"][0]["studyDesigns"][0]["activities"][0]
        a["extensionAttributes"][0]["valueString"]="central laboratory or unknown vendor"
        self.assertFalse(any(r["cells"] for r in infer(d,fs)))
        a["extensionAttributes"][0]["valueString"]="central laboratory"
        a["name"]="Central analyte results without sample collection"
        self.assertFalse(any(r["cells"] for r in infer(d,fs)))

    def test_lab_collection_title_cannot_hide_result_fields(self):
        d=with_bc("Central analyte results","Alpha concentration","LB",["Alpha concentration","Alpha result"],"central laboratory")
        f={"TRACK":form("Laboratory Sample Collection","LB",questions=["Was a sample collected?", "Serum result concentration"])}
        self.assertFalse(any(r["cells"] for r in infer(d,f)))

    def test_known_imaging_external_review_is_not_unknown_route(self):
        d=design("RECIST 1.1 lesion identification and measurement","Site imaging; BICR (external)")
        fs={"A":form("Lesion inventory","TU",keywords="RECIST 1.1"),
            "B":form("Lesion measurement","TR",keywords="RECIST 1.1")}
        self.assertEqual({r["id"] for r in infer(d,fs) if r["cells"]},{"A","B"})
        d["study"]["versions"][0]["studyDesigns"][0]["activities"][0]["extensionAttributes"][0]["valueString"]="BICR or EDC"
        self.assertFalse(any(r["cells"] for r in infer(d,fs)))

    def test_ordinary_medications_are_not_advanced_therapies(self):
        rows=infer(design("Medication therapy review"),{"SPECIALIZED":form("Gene therapy medications","AX")})
        self.assertTrue(all(not r["cells"] for r in rows))

    def test_explicit_log_only_and_unknown_option(self):
        d=design("Amber density")
        f={"P":form("Amber density",log=True)}
        row,=infer(d,f,log_only={"P":"policy:declared"})
        self.assertEqual(row["cells"],["LOGS"])
        with self.assertRaises(ValueError): infer(d,f,disabled=["fields?"])

    def test_potential_new_is_locally_scoped_no_guessed_logs(self):
        row,=infer(design("A newly declared parameter"),{})
        self.assertEqual(row["kind"],"proposed_new")
        self.assertEqual(row["cells"],["E","F"])
        self.assertEqual(row["pending"],["LOGS"])
