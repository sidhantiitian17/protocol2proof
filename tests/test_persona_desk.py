import unittest
from protocol2proof.service import StudyCatalog


class PersonaDeskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog=StudyCatalog()

    def desk(self, persona, version="2", **opts):
        from protocol2proof.persona_desk import persona_desk
        return persona_desk(self.catalog,"lantern",version,persona,**opts)

    def test_five_distinct_role_tasks_match_the_ledger_and_not_an_auth_grant(self):
        expected={
            "clinical-data-manager":({"ecrf","collation","edit_checks"},"form_oid"),
            "clinical-medical-experts":({"protocol_obligation"},"population"),
            "central-monitor":({"dta","dmp","reports"},"report_link_status"),
            "statistician":({"cdash","sdtm"},"target_where"),
            "trial-leads":({"family_readiness"},"unresolved"),
        }
        for role,(families,specialized_field) in expected.items():
            with self.subTest(role=role):
                v=self.desk(role,limit=100)
                self.assertEqual({r["family"] for r in v["rows"]},families)
                self.assertTrue(any(specialized_field in r["facts"] for r in v["rows"]))
                self.assertTrue(all(r["citations"] for r in v["rows"]))
                self.assertTrue(v["read_only"])
                self.assertFalse(v["authorization_role"])
                self.assertFalse(v["clinical_signoff"])
        lead=self.desk("trial-leads")
        self.assertEqual({r["id"]:r["facts"]["unresolved"] for r in lead["rows"]},
                         self.catalog.view("lantern","2")["readiness"]["unresolved_by_family"])
        self.assertTrue(all(r["facts"]["amendment_changed"] is None for r in lead["rows"]))
        authorized=self.desk("trial-leads",comparison_version="1")
        self.assertTrue(any(r["facts"]["amendment_changed"] for r in authorized["rows"]))
        self.assertNotEqual(lead["view_sha256"],authorized["view_sha256"])

    def test_filter_and_pagination_bound_without_granting_other_roles(self):
        r=self.desk("statistician",focus="attention",offset=0,limit=1)
        p=self.desk("statistician",focus="attention",offset=1,limit=1,expected_view_sha256=r["view_sha256"])
        self.assertNotEqual(p["rows"][0]["id"],r["rows"][0]["id"])
        self.assertEqual(p["config_sha256"],r["config_sha256"])
        self.assertTrue(all(c["requires_attention"] for c in p["rows"]+r["rows"]))
        for role,v,focus in (("central-monitor","2","attention"),("statistician","1","attention"),("statistician","2","all")):
            with self.subTest(role=role,v=v,focus=focus),self.assertRaises(ValueError):
                self.desk(role,version=v,focus=focus,expected_view_sha256=r["view_sha256"])
        for role,kwargs in (("admin",{}),("statistician",{"limit":0}),("trial-leads",{"limit":101}),
                            ("central-monitor",{"offset":True}),("clinical-data-manager",{"focus":"approve"})):
            with self.subTest(role=role),self.assertRaises(ValueError):self.desk(role,**kwargs)

    def test_encounter_filter_uses_obligation_evidence_and_never_rescopes_an_aggregate(self):
        view=self.catalog.view("lantern","2")
        obs={r["id"]:r for r in view["study"]["obligations"]}
        r=self.desk("clinical-data-manager",encounter_id="intake",limit=100)
        for row in r["rows"]:
            self.assertTrue(any(obs[oid]["encounter_id"]=="intake" for oid in row["obligation_ids"]))
        self.assertTrue(any(row["family"]=="collation" for row in r["rows"]))
        self.assertEqual(r["scope_note"],"Rows touching the selected encounter; multi-visit rows retain full scope.")
        self.assertNotEqual(r["config_sha256"], self.desk("clinical-data-manager")["config_sha256"])
        with self.assertRaises(ValueError): self.desk("clinical-data-manager",encounter_id="no-such-visit")
        with self.assertRaises(ValueError): self.desk("trial-leads",encounter_id="intake")

    def test_current_version_desk_does_not_even_read_prior_data(self):
        from unittest.mock import patch
        catalog=StudyCatalog()
        compiled=catalog._compiled
        seen=[]
        def current_only(study,version):
            seen.append(version)
            self.assertEqual(version,"2")
            return compiled(study,version)
        with patch.object(catalog,"_compiled",side_effect=current_only):
            from protocol2proof.persona_desk import persona_desk
            for slug in ("clinical-data-manager","clinical-medical-experts","central-monitor","statistician","trial-leads"):
                result=persona_desk(catalog,"lantern","2",slug)
                self.assertEqual(result["config"]["comparison_version"],None)
        self.assertTrue(seen)
