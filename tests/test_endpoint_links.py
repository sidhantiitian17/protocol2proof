"""Endpoints in the lineage, the graph and a proposed change, and short forms of long eligibility text."""
import unittest

from protocol2proof import ai_core, delivery, draft_changes, draft_design, draft_values

T = lambda *rows: (list(rows[0]) if rows else [], list(rows))


def tables(week="Week 26"):
    end = lambda e, level, acts, forms: {"Endpoint ID": e, "Level": level, "Endpoint": f"HbA1c at {week}", "Timepoint": week, "Activity IDs": acts, "Visits": "Visit 7", "Forms": forms}
    item = lambda i, domain, text, **more: {"ItemID": i, "PrimaryDomain": domain, "Data Review Check": text, **more}
    return {
        "Endpoints": T(end("EP-01", "Primary Endpoint", "ACT-16", "LBC"), end("EP-02", "Secondary Endpoint", "ACT-12", "VS")),
        "Forms": T({"FormOID": "LBC", "Primary SDTM Domain": "LB"}, {"FormOID": "VS", "Primary SDTM Domain": "VS"}),
        "Visits": T({"USDM Encounter ID": "ENC-07", "Visit": "Visit 7"}, {"USDM Encounter ID": "ENC-08", "Visit": "Visit 8"}),
        "DMP_Items": T(item("STUDY-CDP-001", "LB", "Review HbA1c", **{"Selected Because": "measures EP-01", "ReportID": "STUDY-CDP-001"}),
                       item("KRI-CMT-001", "LB", "HbA1c missing at primary and key secondary visits", ReportID="KRI-CMT-001"),
                       item("QTL-003", "ALL", "Missing primary endpoint data"), item("CDP-004", "QS", "Primary endpoint assessment value"),
                       item("MR-DS-004", "ALL", "Review the primary reason for withdrawal")),
        "ReviewReports": T({"ReportID": "KRI-CMT-001", "Report": "Missing HbA1c"}, {"ReportID": "STUDY-CDP-001", "Report": "Listing"})}


class Links(unittest.TestCase):
    def test_only_items_about_a_primary_endpoint_are_linked(self):
        self.assertEqual(draft_design.endpoint_links(tables()), {(t, i): ["EP-01"] for t, i in (
            ("DMP_Items", "STUDY-CDP-001"), ("ReviewReports", "STUDY-CDP-001"), ("DMP_Items", "KRI-CMT-001"), ("ReviewReports", "KRI-CMT-001"), ("DMP_Items", "QTL-003"))})

    def test_a_moved_endpoint_or_its_visit_flags_items_that_keep_their_wording(self):
        for edit, wanted in (({"kind": "endpoint", "id": "EP-01"}, {"KRI-CMT-001", "QTL-003"}), ({"kind": "visit", "id": "ENC-07"}, {"KRI-CMT-001", "QTL-003"}),
                             ({"kind": "visit", "id": "ENC-08"}, set()), ({"kind": "endpoint", "id": "EP-02"}, set()), ({"kind": "participants", "count": 3}, set())):
            self.assertEqual({r["id"] for r in draft_changes.look_again(tables(), edit, {})}, wanted, edit)

    def test_the_lineage_row_names_the_endpoint_and_says_when_it_is_affected(self):
        def rows(before):
            out = {**{k: ([], []) for k in delivery.KEYS}, **tables("Week 34")}
            for name in ("DMP_Items", "ReviewReports"):
                links = draft_design.endpoint_links(out)
                key = delivery.KEYS[name][0]
                out[name] = out[name][0], [{**r, "Classification": "Reused", "_activities": ["ACT-16"], "_endpoints": links.get((name, r[key]), [])} for r in out[name][1]]
            out["Fields"] = [], [{"FormOID": "LBC", "FieldOID": "LBORRES", "Classification": "Reused", "Source Activity IDs": "ACT-16"}]
            out["Forms"] = [], []
            old = {**{k: ([], []) for k in delivery.KEYS}, **tables(before)}
            return {r["Artifact ID"]: r for r in delivery.trace(out, {"ACT-16": "8.3"}, old) if r["Artifact"] != "Review report"}
        moved, same = rows("Week 26"), rows("Week 34")
        self.assertEqual([moved["KRI-CMT-001"][k] for k in ("Protocol source", "Section", "Affected if", "Change status")], ["EP-01, ACT-16", "3.1, 8.3", "EP-01 changes", "Affected: EP-01 changed"])
        self.assertEqual(same["KRI-CMT-001"]["Change status"], "Unchanged")
        self.assertEqual((moved["LBC.LBORRES"]["Endpoints"], moved["LBC.LBORRES"]["Affected if"]), ("EP-01", ""))
        self.assertEqual(moved["MR-DS-004"]["Endpoints"], "")

    def test_ai_wording_is_not_reported_as_a_protocol_change(self):
        def draft(*fields):
            out = {**{k: ([], []) for k in delivery.KEYS}, "Endpoints": ([], [])}
            out["Fields"] = ["FormOID", "FieldOID", "SDTM"], [{"FormOID": "F", "FieldOID": i, "SDTM": s, "Classification": "New", "Source Activity IDs": "ACT-16"} for i, s in fields]
            return out
        rules = draft(("A", "PENDING"), ("B", "one")), draft(("A", "PENDING"), ("B", "two"), ("C", "PENDING"))
        now = draft(("A", "VS.VSORRES"), ("B", "two"), ("C", "VS.VSDTC"), ("AI", "VS.VSPOS"))
        for earlier in (rules[0], draft(("A", "VS.VSSTRESC"), ("B", "one"))):          # the earlier version without AI, and with other AI wording
            got = {r["Artifact ID"]: r["Change status"] for r in delivery.trace(now, {}, earlier, rules)}
            self.assertEqual(got, {"F.A": "Unchanged", "F.B": "Changed", "F.C": "Added", "F.AI": "Not compared"})

    def test_a_new_visit_that_shifts_check_numbers_changes_no_other_check(self):
        def draft(*texts):
            rows = [{"Check ID": f"STUDY-EC-{n:03}", "Check": t, "Classification": "New", "Source": "ENC-01"} for n, t in enumerate(texts, 1)]
            return {**{k: ([], []) for k in delivery.KEYS}, "Endpoints": ([], []), "EditChecks": (["Check ID", "Check"], rows)}
        old, new = draft("visit 1", "visit 2"), draft("visit 1", "visit 1A", "visit 2")
        for rules in (None, (old, new)):
            got = {r["Artifact ID"]: r["Change status"] for r in delivery.trace(new, {}, old, rules)}
            self.assertEqual(got, {"STUDY-EC-001": "Unchanged", "STUDY-EC-002": "Added", "STUDY-EC-003": "Unchanged"})


class ShortText(unittest.TestCase):
    FULL = "Platelets ≥ 100 at Screening (for example " + "a long explanation " * 10 + ")"

    def test_a_short_form_may_not_change_a_number_or_a_sign(self):
        ok = lambda text: ai_core.shortened(self.FULL, text)
        self.assertTrue(ok("Platelets ≥ 100 at Screening (see protocol)"))
        for bad in ("", "Platelets ≥ 150 at Screening", "Platelets < 100 at Screening", "x" * 201):
            self.assertFalse(ok(bad), bad)
        full = "Chemotherapy finished at least 2 weeks before randomisation, recovered to grade 1 or lower, 4 or more nodes" + " and more" * 20
        self.assertTrue(ai_core.shortened(full, "Chemotherapy finished ≥ 2 weeks before randomisation, grade ≤ 1, ≥ 4 nodes"))
        full = "Node-negative disease of grade 3, with at least one lesion with uptake greater than liver" + " and more" * 20
        self.assertTrue(ai_core.shortened(full, "N0, G3, ≥ 1 lesion with uptake > liver"))
        self.assertFalse(ai_core.shortened(full, "N0, G2, ≥ 1 lesion with uptake > liver"))
        self.assertFalse(ai_core.shortened(full, "Chemotherapy finished ≤ 2 weeks before randomisation"))
        self.assertFalse(ai_core.shortened(full, "Chemotherapy finished ≥ 4 weeks before randomisation, 1 node, ≥ 1 week"))

    def test_the_protocol_wording_stays_beside_the_short_form(self):
        row = {"IETESTCD": "IN04", "IETEST": self.FULL}
        gap = {"table": "SDTM_TI", "ident": ["IN04"], "column": "IETEST", "key": "SDTM_TI|IN04|IETEST", "state": "filled", "value": "Short", "entered": {"reviewer": "AI core (m)"}}
        base = {"SDTM_TI": (["IETESTCD", "IETEST"], [row]), "DTA_Summary": ([], []), "DTA_Visit_Map": ([], []), "DTA_Concepts": ([], [])}
        columns, (got,) = draft_values.apply(base, [gap])["SDTM_TI"]
        self.assertEqual((got["IETEST"], got["Full Text"], got["Short Text By"]), ("Short", self.FULL, "AI core (m), not reviewed"))
        self.assertEqual(columns, ["IETESTCD", "IETEST", "Full Text", "Short Text By"])
        self.assertEqual(row["IETEST"], self.FULL)


if __name__ == "__main__":
    unittest.main()
