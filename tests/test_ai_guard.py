"""What the app refuses from a model: changed units, flipped meaning, lost conditions, unrelated CDASH names, remote "local" servers."""
import json
import unittest
from unittest.mock import patch

from protocol2proof import ai_guard
from protocol2proof.ai_core import CoreFailed, Local, problem_with, short_problems

PASSAGES = {k: {"title": "", "source": "", "text": v} for k, v in (
    ("p1", "Blood pressure is measured at Week 8. The dose is 10 mg once daily."), ("p2", "Pregnant participants are not eligible. The visit window is ±3 days."))}


def say(text, *sources):
    return {"text": text, "sources": list(sources)}


class Answers(unittest.TestCase):
    def test_a_supported_sentence_passes(self):
        self.assertEqual(problem_with(say("The dose is 10 mg once daily.", "p1"), PASSAGES), "")
        self.assertEqual(problem_with(say("Pregnant participants are not eligible.", "p2"), PASSAGES), "")

    def test_a_changed_unit_is_refused(self):
        self.assertTrue(problem_with(say("The dose is 10 g once daily.", "p1"), PASSAGES))
        self.assertTrue(problem_with(say("Blood pressure is measured at Day 8.", "p1"), PASSAGES))
        self.assertTrue(problem_with(say("The visit window is ±3 weeks.", "p2"), PASSAGES))

    def test_the_opposite_meaning_is_refused(self):
        self.assertTrue(problem_with(say("Pregnant participants are eligible.", "p2"), PASSAGES))
        self.assertTrue(problem_with(say("Blood pressure is not measured at Week 8.", "p1"), PASSAGES))


    def test_an_invented_name_is_refused(self):
        self.assertTrue(problem_with(say("The top recruiter is the University of Michigan Hospital.", "p1"), PASSAGES))
        self.assertEqual(problem_with(say("Blood Pressure is measured at Week 8.", "p1"), PASSAGES), "")


class ShortCriteria(unittest.TestCase):
    FULL = ("Adequate organ function at screening, defined as haemoglobin ≥ 9 g/dL, platelets ≥ 100 × 10^9/L, ALT and AST ≤ 2.5 × ULN, "
            "and ALP ≤ 2.5 × ULN unless the elevation is due to bone metastases confirmed by the investigator")

    def test_every_condition_kept_is_accepted(self):
        self.assertEqual(short_problems(self.FULL, "Adequate organ function: haemoglobin ≥ 9 g/dL, platelets ≥ 100 × 10^9/L, ALT and AST ≤ 2.5 × ULN, ALP ≤ 2.5 × ULN unless due to bone metastases"), [])

    def test_a_missing_exception_limit_or_unit_is_refused(self):
        self.assertTrue(short_problems(self.FULL, "Adequate organ function: haemoglobin ≥ 9 g/dL, platelets ≥ 100 × 10^9/L, ALT and AST ≤ 2.5 × ULN, ALP ≤ 2.5 × ULN"))
        self.assertTrue(short_problems(self.FULL, "Adequate organ function: haemoglobin ≥ 9 g/dL, ALT and AST ≤ 2.5 × ULN, ALP ≤ 2.5 × ULN unless due to bone metastases"))
        self.assertTrue(short_problems(self.FULL, "Adequate organ function: haemoglobin ≥ 9 g/L, platelets ≥ 100 × 10^9/L, ALT and AST ≤ 2.5 × ULN, ALP ≤ 2.5 × ULN unless due to bone metastases"))


class Cdash(unittest.TestCase):
    def test_a_name_from_another_domain_is_refused(self):
        self.assertTrue(ai_guard.cdash_related("VSORRES", "VS", "VSORRES"))
        self.assertFalse(ai_guard.cdash_related("AETERM", "VS", "VSORRES"))
        self.assertFalse(ai_guard.cdash_related("VSDAT", "LB", "LBORRES"))


class LocalServer(unittest.TestCase):
    def test_only_this_computer_may_be_the_local_server(self):
        client = Local(model="m")
        for url in ("http://example.com:8080", "https://127.0.0.1.example.com:80", "http://10.0.0.5:8080", "file:///etc/passwd"):
            with patch.dict("os.environ", {"P2P_LOCAL_AI": url}), patch("protocol2proof.ai_core.build_opener") as opener:
                with self.assertRaises(CoreFailed):
                    client._call("test_cases", {"checks": []})
                opener.assert_not_called()


if __name__ == "__main__":
    unittest.main()
