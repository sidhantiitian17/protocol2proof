"""One visit selector cannot identify two separate study designs."""
from copy import deepcopy
import unittest
from protocol2proof import demo
from protocol2proof.service import compile_study, _envelope
from protocol2proof.whatif import preview_window


class EncounterScopeTests(unittest.TestCase):
    def test_same_encounter_id_in_two_designs_requires_disambiguation(self):
        payload,lib=demo.protocol(),demo.library()
        designs=payload["study"]["versions"][0]["studyDesigns"]
        arm=deepcopy(designs[0]); arm["id"]="SECOND-DESIGN"; designs.append(arm)
        base=_envelope(compile_study(payload,lib),lib)
        before=deepcopy(base)
        with self.assertRaisesRegex(ValueError,"single study design"):
            preview_window(base,{"encounter_id":"follow","window_before":3,"window_after":5})
        self.assertEqual(before,base)
