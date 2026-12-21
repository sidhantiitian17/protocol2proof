"""Entirely synthetic source identifiers and organizations."""
import copy
import unittest
from test_ingest import example
from protocol2proof.ingest import load_protocol


class ScopedIdentity(unittest.TestCase):
    def setUp(self):
        self.p = example()
        self.p["study"]["id"] = None
        self.v = self.p["study"]["versions"][0]
        self.v["organizations"] = [{"id": "orgA"}, {"id": "orgB"}]
        self.v["studyIdentifiers"] = [
            {"id": "sid-A", "text": "LOCAL", "scopeId": "orgA"},
            {"id": "sid-B", "text": "REG", "scopeId": "orgB"}]

    def selected(self):
        return load_protocol(self.p, study_identifier=("orgA", "LOCAL"))

    def test_ambiguous_requires_explicit_scope_and_text_even_with_generic_study_id(self):
        self.p["study"]["id"] = "internal-record"
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            load_protocol(self.p)

    def test_selected_is_cited_and_all_alternatives_preserved(self):
        self.v["studyIdentifiers"].reverse()
        result = self.selected()
        self.assertEqual((result["study_id"],result["version"]),("LOCAL","1.0"))
        identity = result["study_identity"]
        self.assertEqual(identity["selected"]["evidence"], ["/study/versions/0/studyIdentifiers/1","/study/versions/0/organizations/0"])
        self.assertEqual({rec["id"] for rec in identity["identifiers"]},{"sid-A","sid-B"})
        self.assertIn(identity["selected"]["evidence"][0],result["source_coordinates"])

    def test_scope_resolution_and_uniqueness_required(self):
        for mutation in ("wrong-scope","duplicate","dangling","malformed"):
            with self.subTest(mutation=mutation):
                q=copy.deepcopy(self.p); v=q["study"]["versions"][0]; sel=("orgA","LOCAL")
                if mutation=="wrong-scope": sel=("orgB","LOCAL")
                if mutation=="duplicate": v["studyIdentifiers"].append(dict(v["studyIdentifiers"][0],id="different"))
                if mutation=="dangling": v["organizations"].pop(0)
                if mutation=="malformed": sel="LOCAL"
                with self.assertRaises(ValueError):
                    load_protocol(q,study_identifier=sel)

    def test_same_text_in_two_scopes_is_ambiguous(self):
        self.v["studyIdentifiers"][1]["text"]="LOCAL"
        with self.assertRaisesRegex(ValueError,"ambiguous"):
            load_protocol(self.p)

    def test_graph_carries_same_scoped_identity_as_ledger(self):
        from protocol2proof.occurrence_scope import build_occurrence_graph
        graph = build_occurrence_graph(self.p, study_identifier=("orgA", "LOCAL"))
        ledger = self.selected()
        self.assertEqual(graph["study_identity"], ledger["study_identity"])
        self.assertEqual(graph["source_sha256"],ledger["protocol_canonical_sha256"])

    def test_pinned_cli_inspection_binds_original_bytes_before_selection(self):
        import hashlib
        import json
        import tempfile
        from pathlib import Path
        from protocol2proof.study_metadata import inspect_file
        raw=json.dumps(self.p,indent=2).encode()
        sha=hashlib.sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"design.json"
            p.write_bytes(raw)
            report=inspect_file(p,sha,("orgA","LOCAL"))
            self.assertEqual((report["input_sha256"],report["cited_direct_activity_encounter_pairs"]),(sha,2))
            self.assertNotEqual(report["canonical_sha256"],sha)
            p.write_bytes(raw+b"\n")
            with self.assertRaisesRegex(ValueError,"input bytes"):
                inspect_file(p,sha,("orgA","LOCAL"))
