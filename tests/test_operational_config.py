import json
import unittest
from unittest.mock import Mock
from protocol2proof import operational_config as cfg
from protocol2proof.service import StudyCatalog

def settings(**changes):
    base = {"schema":"p2p.ops.v1","selections":[{"study":"lantern","version":"1"}],
            "show_families":["dta","ecrf"],"max_unresolved_rows":0}
    return dict(base,**changes)

class OperationalConfig(unittest.TestCase):
    def test_same_semantics_same_pin_change_requires_repin(self):
        a=settings()
        b=settings(show_families=["ecrf","dta"])
        self.assertEqual(cfg.pin(a),cfg.pin(b))
        self.assertNotEqual(cfg.pin(a),cfg.pin(settings(max_unresolved_rows=500)))
        with self.assertRaisesRegex(ValueError,"pin mismatch"):
            cfg.run(settings(max_unresolved_rows=500),cfg.pin(a),Mock())

    def test_real_draft_changes_presentation_and_budget_not_underlying_build(self):
        low=settings(); high=settings(show_families=["cdash"],max_unresolved_rows=500)
        catalog=StudyCatalog()
        l=cfg.run(low,cfg.pin(low),catalog); h=cfg.run(high,cfg.pin(high),catalog)
        self.assertEqual(l["status"],"OVER_BUDGET"); self.assertEqual(h["status"],"WITHIN_BUDGET")
        self.assertEqual(set(h["studies"][0]["families"]),{"cdash"})
        a=l["studies"][0]; b=h["studies"][0]
        self.assertEqual(a["build_sha256"],b["build_sha256"])
        self.assertEqual(a["all_families_unresolved"],b["all_families_unresolved"])
        self.assertEqual(a["build_config_sha256"],cfg.pin(low)); self.assertNotEqual(l["run_sha256"],h["run_sha256"])
        self.assertFalse(h["clinical_approval"])

    def test_unknown_version_or_path_or_clinical_knob_refused_before_build(self):
        catalog=Mock(wraps=StudyCatalog())
        bad=settings(selections=[{"study":"lantern","version":"1"},{"study":"absent","version":"1"}])
        with self.assertRaisesRegex(ValueError,"not registered"): cfg.run(bad,cfg.pin(bad),catalog)
        catalog.build.assert_not_called()
        for obj in (settings(threshold=30), settings(selections=[{"study":"../private","version":"1"}]),
                    settings(show_families=["ecrf","ecrf"]), settings(max_unresolved_rows=True),
                    settings(kit="/tmp/input"), settings(show_families=[])):
            with self.assertRaises(ValueError): cfg.pin(obj)
        with self.assertRaises(ValueError): cfg.parse(b'{"schema":1,"schema":2}')

    def test_declared_source_pin_checked_even_for_registered_synthetic_key(self):
        c=settings(selections=[{"study":"lantern","version":"1","source_sha256":"0"*64}])
        with self.assertRaisesRegex(ValueError,"source pin mismatch"):
            cfg.run(c,cfg.pin(c),StudyCatalog())
        cat=Mock()
        cat.list.return_value={"studies":[{"id":"reserved","versions":["1"],"source":"private_participant_kit"}]}
        c=settings(selections=[{"study":"reserved","version":"1"}])
        with self.assertRaisesRegex(ValueError,"original source digest"):
            cfg.run(c,cfg.pin(c),cat)
        cat.build.assert_not_called()
