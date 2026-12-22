"""Diagnostic parity is not operational authority."""
import unittest

class NominationParity(unittest.TestCase):
    def test_tests_first_for_unapproved_coverage_decision_and_ablation(self):
        from protocol2proof.nomination_compat import research_decider
        def ext(k,v):return dict(url="https://nest3.0/usdm-ext/"+k,valueString=v)
        fs={"SPECTRA":dict(name="Amber spectrometry",keywords="amber",description="amber reading",
            domain="AX",is_log=False,fields=[dict(question="What is the classified tone?",short_question="Amber tone")])}
        activity=dict(id="a",name="Amber spectrometry",biomedicalConceptIds=["b"],
                      extensionAttributes=[ext("category","Measurement"),ext("dataSource","Site / EDC")])
        b=dict(id="b",name="Amber",extensionAttributes=[ext("targetSdtmDomain","AX")],
               properties=[dict(name="Amber tone")])
        choose=research_decider(fs,{},guards=False)
        self.assertEqual(choose(activity,{"b":b})[0],["SPECTRA"])
        b["properties"]=[dict(name="Unrelated wavelength registration")]
        self.assertEqual(choose(activity,{"b":b})[0],["NEW:a"])
        choose=research_decider(fs,{},guards=False,disabled={"field_coverage"})
        self.assertEqual(choose(activity,{"b":b})[0],["SPECTRA"])

    def test_policy_must_be_pinned_and_separate_from_reference(self):
        from protocol2proof.nomination_compat import read_recipe
        from protocol2proof.recall_dev import canonical,digest
        data=canonical(dict(schema="diagnostic-recipe/1",collection_form="F",exposure_form="G",
                            log_only={"LOG":"synthetic study policy"},citation="synthetic independent config"))
        self.assertEqual(read_recipe(data,digest(data))["collection_form"],"F")
        with self.assertRaises(ValueError):read_recipe(data,"0"*64)

    def test_wrong_venue_catalogue_binding_is_not_a_collection_hypothesis(self):
        from protocol2proof.nomination_compat import research_decider
        def form(title,domain):
            return {"name":title,"domain":domain,"description":"","keywords":"","is_log":False,"fields":[]}
        fs={"RESULT":form("Analyte result values","LB"),"SHIP":form("Specimen Collection","LB"),
            "OTHER":form("Device dispensing record","DA"),"DOSE":form("Trial dosing","EX")}
        for cfg in ({"collection_form":"RESULT"},{"collection_form":"OTHER"},{"exposure_form":"OTHER"}):
            with self.assertRaises(ValueError):research_decider(fs,cfg)
        with self.assertRaises(ValueError):research_decider({"NEW:x":fs["SHIP"]},{})
        research_decider(fs,{"collection_form":"SHIP","exposure_form":"DOSE"})

    def test_diagnostic_source_prediction_rejects_reference_options(self):
        from unittest.mock import patch
        from protocol2proof import nomination_compat
        with patch("sys.stderr"), patch("sys.argv",["nomination_compat","fake.zip","--recipe","cfg","--recipe-sha256","x",
                               "--predict","SYN-100","--cohort","sealed","--cohort-sha256","y"]):
            with self.assertRaises(SystemExit): nomination_compat.main()
