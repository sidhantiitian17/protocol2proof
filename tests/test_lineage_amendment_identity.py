"""Regression at the package ZIP boundary: IDs used for display are not amendment identities."""
from io import BytesIO
from zipfile import ZipFile
import unittest

from openpyxl import load_workbook
from protocol2proof import delivery

EMPTY = ("Visits Form_by_Visit Occurrences Forms Fields Codelists EditChecks TestCases Endpoints "
         "DMP_Items ReviewReports DTA_Concepts DTA_Study DTA_Summary DTA_Visit_Map DTA_Requirements "
         "DTA_Variables DTA_Reconciliation DTA_Conversions SDTM_Datasets SDTM_Variables SDTM_Codelists").split()
A, B = "NA" + "A"*64, "NA" + "B"*64
LIB = {key: ([], []) for key in ("forms", "variables", "datasets")}


def draft(forms=(), checks=(), timepoint=None):
    tables = {k: ([], []) for k in [*EMPTY, *delivery.TRIAL]}
    def put(key, rows):
        rows = list(rows)
        tables[key] = list(rows[0]) if rows else [], rows
    put("Forms", ({"FormOID": oid, "FormName": label, "Source Activity IDs": activity, "Classification": "New", "Review State": "Suggested"}
                  for oid, label, activity in forms))
    put("EditChecks", ({"Check ID": oid, "Check": label, "Source Activity IDs": activity, "Classification": "New"}
                       for oid, label, activity in checks))
    if timepoint:
        put("Endpoints", [{"Endpoint ID": "EP-01", "Level":"Primary", "Endpoint":"Synthetic", "Timepoint":timepoint, "Visits":"V1", "Activity IDs":"ACT-01", "Forms":""}])
        put("DMP_Items", [{"ItemID":"QTL-003", "PrimaryDomain":"ALL", "Data Review Check":"Missing primary endpoint data"}])
    return tables, []


def status(old, new, rules=None):
    data = delivery.package("SYN", "2", *new, [], LIB, activities={}, before=old, rules=rules)
    with ZipFile(BytesIO(data)) as z:
        book = load_workbook(BytesIO(z.read(next(n for n in z.namelist() if n.endswith("_Lineage.xlsx")))), read_only=True)
        vals = iter(book["Artifacts"].values)
        cols = next(vals)
        rows = [dict(zip(cols, row)) for row in vals]
        book.close()
    return {r["Artifact ID"]: r["Change status"] for r in rows}


class AmendmentIdentity(unittest.TestCase):
    def test_inserted_generated_form_does_not_inherit_previous_short_id_lineage(self):
        b = (B, "Cardiac assessment", "ACT-01")
        a = (A, "Cardinal assessment", "ACT-02")
        old, new = draft([b]), draft([a,b])
        self.assertEqual(status(old,new,(old,new)), {"CARDASSE":"Added", "CARDASS2":"Unchanged"})

    def test_removed_form_does_not_donate_its_short_id_to_a_replacement(self):
        old = draft([(B, "Cardiac assessment", "ACT-01")])
        new = draft([(A, "Cardinal assessment", "ACT-02")])
        self.assertEqual(status(old,new,(old,new)), {"CARDASSE":"Added"})

    def test_same_form_with_different_source_is_changed(self):
        old, new = (draft([("F", "Assessment", src)]) for src in ("ACT-01", "ACT-99"))
        self.assertEqual(status(old, new, (old,new)), {"F":"Changed"})

    def test_same_check_text_with_different_source_is_changed(self):
        old = draft(checks=[("STUDY-EC-001", "Verify timing", "ACT-01")])
        new = draft(checks=[("STUDY-EC-002", "Verify timing", "ACT-99")])
        self.assertEqual(status(old, new, (old,new)), {"STUDY-EC-002":"Changed"})

    def test_duplicate_check_text_is_disambiguated_by_source_not_number_or_order(self):
        base = ("STUDY-EC-001", "Verify timing", "ACT-01")
        old = draft(checks=[base])
        new = draft(checks=[("STUDY-EC-001", "Verify timing", "ACT-02"), ("STUDY-EC-002", *base[1:])])
        self.assertEqual(status(old, new, (old,new)), {"STUDY-EC-001":"Added", "STUDY-EC-002":"Unchanged"})

    def test_indistinguishable_checks_are_not_compared(self):
        old = draft(checks=[("STUDY-EC-001", "Verify timing", "ACT-01"),
                            ("STUDY-EC-002", "Verify timing", "ACT-01")])
        new = draft(checks=[("STUDY-EC-003", "Verify timing", "ACT-01")])
        self.assertEqual(status(old, new, (old, new)), {"STUDY-EC-003": "Not compared"})

    def test_reordered_sources_and_renumbered_fields_do_not_invent_changes(self):
        old = draft([("F", "Assessment", "ACT-02, ACT-01")])
        new = draft([("F", "Assessment", "ACT-01, ACT-02")])
        field = lambda oid: {"FormOID": "F", "FieldOID": oid, "Classification": "New", "Short Question Text": "Synthetic"}
        cols = list(field(A))
        old[0]["Fields"] = cols, [field(B)]
        new[0]["Fields"] = cols, [field(A), field(B)]
        self.assertEqual(status(old, new), {"F": "Unchanged", "F.F01": "Added", "F.F02": "Unchanged"})

    def test_enriched_endpoint_wording_does_not_move_rules_endpoint(self):
        old, new = draft(timepoint="Week 1"), draft(timepoint="Week 2")
        self.assertEqual(status(old, new, (old,old)), {"QTL-003":"Unchanged"})
        self.assertEqual(status(old, old, (old,new)), {"QTL-003":"Affected: EP-01 changed"})
