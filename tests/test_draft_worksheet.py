"""The Excel worksheet for people who hold missing answers, on the synthetic kit only."""
from io import BytesIO
import unittest

from openpyxl import load_workbook

from protocol2proof.draft_worksheet import comparable
import test_draft_values as values
from test_study_drafts import STUDY

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
Q = {"study": STUDY, "version": "1.0"}


class Worksheet(unittest.TestCase):
    setUpClass, setUp = classmethod(values.DraftValues.setUpClass.__func__), values.DraftValues.setUp
    values = values.DraftValues.values

    def book(self, name="Pat Example"):
        r = self.client.get("/api/study-draft/values.xlsx", params=Q)
        self.assertEqual(r.status_code, 200, r.text)
        book = load_workbook(BytesIO(r.content))
        self.cell(book, "README", "Filled in by", 2).value = name
        return book

    def cell(self, book, sheet, first, column, where=0):
        rows = [r for r in book[sheet].iter_rows() if r[where].value == first]
        self.assertTrue(rows, f"{sheet}: {first}")
        return rows[0][column - 1]

    def load(self, book, **extra):
        out = BytesIO()
        book.save(out)
        return self.client.post("/api/study-draft/values/worksheet", params={**Q, **extra}, content=out.getvalue(), headers={"content-type": XLSX})

    def test_check_then_save_then_review(self):
        book = self.book()
        self.cell(book, "Variables", "Falls since last visit", 7, where=1).value = "mk"
        self.cell(book, "Variables", "Falls since last visit", 8, where=1).value = "MKORRES"
        self.cell(book, "Vendor and study values", "Vendor name", 6, where=2).value = "Example Laboratory"
        first = book["Test cases"][2][0].value
        rows = [r for r in book["Test cases"].iter_rows(min_row=2) if r[0].value == first]
        allowed = rows[0][3].value.split(" / ")
        for r, outcome in zip(rows, allowed[:2]):
            r[4].value, r[5].value, r[6].value = f"Case {outcome}", "An input", outcome
        r = self.load(book)
        self.assertEqual(r.status_code, 200, r.text)
        found = r.json()
        self.assertEqual((found["ready"], found["refused"], found["recorded"], found["reviewer"]), (4, [], 0, "Pat Example"))
        self.assertEqual(found["counts"], {"Variables": 2, "Vendor and study values": 1, "Test cases": 1})
        self.assertFalse(self.values()["has_value_events"], "checking stores nothing")
        self.assertEqual(self.load(book, save=True, revision=99).status_code, 409)
        saved = self.load(book, save=True, revision=found["revision"])
        self.assertEqual((saved.status_code, saved.json()["recorded"]), (200, 4))
        now = self.values()
        self.assertEqual({v["value"] for v in now["values"] if v["value"]}, {"MK", "MKORRES", "Example Laboratory"})
        self.assertFalse(now["reviewed_values"], "a loaded worksheet still needs the separate review")
        self.assertEqual(self.load(book).json()["ready"], 0, "loading the same file again adds nothing")
        self.assertEqual(self.load(self.book()).json()["ready"], 0, "a new worksheet carries the saved answers")

    def test_a_blank_cell_never_erases_an_answer(self):
        blank, book = self.book(), self.book()
        self.cell(book, "Vendor and study values", "Vendor name", 6, where=2).value = "Example Laboratory"
        self.load(book, save=True, revision=0)
        self.assertEqual(self.load(blank).json()["ready"], 0)
        self.assertIn("Example Laboratory", {v["value"] for v in self.values()["values"]})

    def test_rows_that_break_a_rule_are_named_and_left_out(self):
        book = self.book()
        self.cell(book, "Variables", "Falls since last visit", 7, where=1).value = "too long"
        self.cell(book, "Vendor and study values", "Vendor name", 6, where=2).value = "Example Laboratory"
        row = book["Test cases"][2]
        row[4].value, row[5].value, row[6].value = "Only one", "An input", row[3].value.split(" / ")[0]
        r = self.load(book).json()
        self.assertEqual(r["ready"], 1)
        self.assertEqual([(x["where"].split(" row")[0], "two capital letters" in x["why"] or "each outcome" in x["why"]) for x in r["refused"]],
                         [("Variables", True), ("Test cases", True)])

    def test_unusable_files(self):
        formula, other, renamed, unnamed = self.book(), self.book(), self.book(), self.book(name=None)
        self.cell(formula, "Vendor and study values", "Vendor name", 6, where=2).value = "=1+1"
        self.cell(other, "README", "Protocol version", 2).value = "9.0"
        renamed["Variables"]["A1"] = "Something else"
        for words, book in {"not a formula": formula, "not for SYNTH-020": other, "columns were changed": renamed, "Enter a name": unnamed}.items():
            with self.subTest(words):
                r = self.load(book)
                self.assertEqual((r.status_code, words in r.json()["detail"]), (400, True), r.text)
        self.assertEqual(self.client.post("/api/study-draft/values/worksheet", params=Q, content=b"PK\x03\x04junk", headers={"content-type": XLSX}).status_code, 400)

    def test_a_row_from_an_older_basis_is_left_out(self):
        book = self.book()
        row = next(r for r in book["Vendor and study values"].iter_rows(min_row=2) if r[2].value == "Vendor name")
        row[5].value, row[7].value = "Example Laboratory", "0" * 64
        r = self.load(book).json()
        self.assertEqual((r["ready"], "changed since" in r["refused"][0]["why"]), (0, True))

    def test_library_fields_are_quoted_only_when_the_wording_is_close(self):
        fields = [{"FormOID": "F", "FieldOID": "A", "Question Text": "What is the date of assessment?", "SDTM Target Domain": "MK", "SDTM Target Variable": "MKDTC"},
                  {"FormOID": "F", "FieldOID": "B", "Question Text": "Which hand was tested first today?", "SDTM Target Domain": "MK", "SDTM Target Variable": "MKLAT"}]
        self.assertEqual(comparable("Date of assessment", "MK", fields), 'MK.MKDTC in F.A ("What is the date of assessment?", same wording)')
        self.assertEqual(comparable("Date of assessment", "QS", fields), "")
        self.assertEqual(comparable("Hand", "MK", fields), "")


if __name__ == "__main__":
    unittest.main()
