"""New-form design is separate from authority to edit a mapped variable."""
import unittest
import test_draft_values
from protocol2proof.draft_new_forms import field_authority, field_value_authority


class NewFieldAuthority(unittest.TestCase):
    def test_domain_hint_and_wording_do_not_become_mapping(self):
        row=field_authority("Protocol property", "ZZ")
        self.assertEqual(row["Source Domain Nomination"],"ZZ")
        self.assertEqual((row["CDASH Variable"],row["SDTM Target Domain"],row["SDTM Target Variable"]),
                         ("PENDING","PENDING","PENDING"))
        self.assertIn("Pending",row["Variable Status"])
        self.assertEqual(field_authority("Protocol property","LB/VS")["Source Domain Nomination"],"PENDING")

    def test_unknown_duplicate_and_partial_pairs_are_not_promoted(self):
        values={"SDTM Target Domain":"MK","SDTM Target Variable":"MKORRES"}
        for counts in ({},{("MK","MKORRES"):2}):
            self.assertEqual(field_value_authority(values,reviewed_export=True,pair_counts=counts),{})
        self.assertEqual(field_value_authority({"SDTM Target Variable":"MKORRES"},reviewed_export=True,
                                              pair_counts={("MK","MKORRES"):1}),{})


class WorkbookAuthority(unittest.TestCase):
    setUpClass=classmethod(test_draft_values.DraftValues.setUpClass.__func__)
    for _name in ("setUp","draft","item","decide","ok","approve_all","book","values","gap","post","fill","saved","table"):
        locals()[_name]=getattr(test_draft_values.DraftValues,_name)
    rows=staticmethod(test_draft_values.DraftValues.rows)

    def test_form_approval_cannot_promote_field_variable(self):
        self.approve_all()
        picked=next(r for r in self.table("Fields") if r["Classification"]=="New")
        oid,fid=picked["FormOID"],picked["FieldOID"]
        def snapshot_field():
            book=self.book("reviewed")
            try: header,*rows=list(book["Fields"].values)
            finally: book.close()
            return next(dict(zip(header,r)) for r in rows if r[:2]==(oid,fid))
        self.assertEqual(snapshot_field()["SDTM Target Variable"],"PENDING")
        prefix=f"Fields|{oid}|{fid}|"
        self.saved(**{prefix+"SDTM Target Domain":"MK",prefix+"SDTM Target Variable":"MKORRES",prefix+"CDASH Variable":"LOCALCODE"})
        self.assertEqual(snapshot_field()["SDTM Target Variable"],"PENDING")
        self.assertEqual(next(r for r in self.table("Fields") if r["FieldOID"]==fid)["CDASH Variable"],"LOCALCODE")
        token=self.values()["review_token"]
        r=self.client.post("/api/study-draft/values/review",params={"study":test_draft_values.STUDY,"version":"1.0"},
            json={"token":token,"reviewer":"Fixture specialist","reason":"Reviewed exact synthetic field values."})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(snapshot_field()["SDTM Target Variable"],"MKORRES")
        self.assertEqual(snapshot_field()["CDASH Variable"],"PENDING")
        reviewed=self.book("reviewed")
        try:
            self.assertTrue(any(r[2:4]==("CDASH Variable","LOCALCODE") and r[7]=="Withheld: unverified target"
                                for r in list(reviewed["Supplied_Values"].values)[1:]))
        finally:reviewed.close()
        self.saved(**{prefix+"SDTM Target Variable":"QSSTRESC"})
        self.assertEqual(snapshot_field()["SDTM Target Variable"],"PENDING")

        stale=token
        again=self.client.post("/api/study-draft/values/review",params={"study":test_draft_values.STUDY,"version":"1.0"},
            json={"token":stale,"reviewer":"Fixture specialist","reason":"Stale"})
        self.assertEqual(again.status_code,409)
        self.assertEqual(self.client.post("/api/study-draft/values/review",params={"study":test_draft_values.STUDY,"version":"1.0"},
            json={"token":self.values()["review_token"],"reviewer":"Fixture specialist","reason":"Review does not verify catalogue presence."}).status_code,200)
        self.assertEqual(snapshot_field()["SDTM Target Variable"],"PENDING")
        book=self.book("reviewed")
        try:self.assertIn("Withheld: unverified target",[r[7] for r in list(book["Supplied_Values"].values)[1:]])
        finally:book.close()
