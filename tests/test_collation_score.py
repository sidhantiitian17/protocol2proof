"""Scoring a drafted form-by-visit list against a person's list. Synthetic workbooks only."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import Workbook, load_workbook

from protocol2proof import collation_score as s
import protocol_documents as made
from test_study_drafts import write_kit

VISITS = [["FolderOID", "Visit", "USDM Encounter ID"], ["V1", "First", "ENC-1"], ["V2", "Second", "ENC-2"]]


def book(rows, visits=VISITS, statement=None, draft=False):
    out = Workbook()
    out.remove(out.active)
    head = ["FormOID", "FormName", *(v[0] for v in visits[1:]), "LOGS", "Source Activity IDs", *(["Classification"] if draft else [])]
    for name, table in {"Visits": visits, "Form_by_Visit": [head, *rows], **({"Statement": [["Item", "Answer"], *statement.items()]} if statement else {})}.items():
        sheet = out.create_sheet(name)
        for r in table:
            sheet.append(list(r))
    raw = BytesIO()
    out.save(raw)
    return raw.getvalue()


REFERENCE = [["DM", "Demographics", "X", None, None, "A1"], ["AE", "Adverse events", None, None, "X", "A2"], ["GRIP2", "Grip", "X", "X", "X", "A3, A4"]]
DRAFT = [["DM", "Demographics", "X", "X", None, "A1", "Reused"], ["AE", "Adverse events", None, None, "X", "A2", "Reused"],
         ["NF1", "Grip strength", "X", "CONDITIONAL", "PENDING", "A3", "New"], ["CM", "Medicines", None, None, "X", "A9", "Reused"]]


class Score(unittest.TestCase):
    def test_counts_match_by_form_and_by_activity_for_new_forms(self):
        result, misses, extras = s.score(book(REFERENCE), book(DRAFT, draft=True))
        self.assertEqual([result[k] for k in ("expected", "found", "missed", "missed because left open", "extra")], [5, 4, 1, 1, 2])
        self.assertEqual((result["recall"], result["precision"]), (0.8, 0.6667))
        self.assertEqual([(m["form"], m["at"]) for m in misses], [("GRIP2", "LOGS")])
        self.assertEqual([(e["form"], e["at"]) for e in extras], [("DM", "ENC-2"), ("CM", "LOGS")])

    def test_visits_match_by_protocol_id_not_by_column_name(self):
        renamed = [VISITS[0], ["SCR", "First", "ENC-1"], ["W4", "Second", "ENC-2"]]
        self.assertEqual(s.score(book(REFERENCE, renamed), book(DRAFT, draft=True))[0]["found"], 4)
        with self.assertRaisesRegex(s.ScoreRefused, "same visits"):
            s.score(book(REFERENCE, [*VISITS[:2], ["V2", "Second", "ENC-9"]]), book(DRAFT, draft=True))

    def test_one_drafted_cell_is_not_counted_for_two_reference_rows(self):
        twice = [["NEW1", "Left", "X", None, None, "A3"], ["NEW2", "Right", "X", None, None, "A3"]]
        self.assertEqual(s.score(book(twice), book(DRAFT, draft=True))[0]["found"], 1)

    def test_only_a_full_statement_makes_a_result_independent(self):
        said = {"Completed by": "Pat", s.SEEN: "no", s.USED: "No"}
        self.assertIn("independent", s.standing(book(REFERENCE, statement=said))["result is"])
        for change in ({"Completed by": None}, {s.SEEN: "yes"}, {s.USED: None}):
            self.assertIn("development", s.standing(book(REFERENCE, statement={**said, **change}))["result is"])
        self.assertIn("development", s.standing(book(REFERENCE))["result is"])

    def test_unclear_marks_are_refused(self):
        with self.assertRaisesRegex(s.ScoreRefused, "not X"):
            s.score(book([["DM", "Demographics", "maybe", None, None, "A1"]]), book(DRAFT, draft=True))

    def test_command_line(self):
        with TemporaryDirectory() as tmp:
            at = Path(tmp)
            write_kit(at / "kit.zip")
            (at / "p.docx").write_bytes(made.word(made.content()))
            run = lambda *a: s.main([str(x) for x in a])
            with redirect_stdout(StringIO()), redirect_stderr(StringIO()) as said:
                self.assertEqual(run("blank", "--protocol", at / "p.docx", "--kit", at / "kit.zip", "--out", at / "blank.xlsx"), 0)
                self.assertEqual(run("blank", "--protocol", at / "p.docx", "--kit", at / "kit.zip", "--out", at / "blank.xlsx"), 2)
            self.assertIn("already exists", said.getvalue())
            made_blank = load_workbook(at / "blank.xlsx")
            self.assertEqual((made_blank["Form_by_Visit"].max_row, made_blank["Visits"].max_row), (1, 5), "no suggestion is given")
            self.assertNotIn("QGRIP", str([c.value for r in made_blank["Activities"] for c in r]))
            (at / "r.xlsx").write_bytes(book(REFERENCE))
            (at / "d.xlsx").write_bytes(book(DRAFT, draft=True))
            with redirect_stdout(StringIO()) as out:
                self.assertEqual(run("score", "--reference", at / "r.xlsx", "--draft", at / "d.xlsx", "--details", at / "out.json"), 0)
            self.assertEqual(json.loads(out.getvalue())["found"], 4)
            self.assertEqual(len(json.loads((at / "out.json").read_text())["misses"]), 1)


if __name__ == "__main__":
    unittest.main()
