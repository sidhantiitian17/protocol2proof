import unittest
from protocol2proof.draft_ask import ask

def p(label,text,source="F-26"):
    return dict(kind="Schedule",title=label,text=text,source=source)

class Evidence(unittest.TestCase):
    def test_numeric_identifier_does_not_support_week_or_numeric_value(self):
        wrong=p("Week 4", "Activity ACT-26 is not approved; 26 forms remain pending.")
        right=p("Week 26", "Not collected unless locally approved.")
        self.assertEqual(ask("forms at week 26?",[wrong,right])["passages"],[right])
        self.assertEqual(ask("forms at week 26?",[wrong])["passages"],[])

    def test_unit_and_sign_belong_to_the_value_in_a_single_record(self):
        wanted=p("Concentration","Dose -2 mg/L; rate 5 mU/L.")
        wrong=p("Concentration","Dose 2 mg/L; rate 5 MU/L. Specimen ID S-2.")
        self.assertEqual(ask("Dose -2 mg/L and 5 mU/L?",[wrong,wanted])["passages"],[wanted])
        self.assertEqual(ask("Dose 2 mg/dL?",[wrong,wanted])["passages"],[])

    def test_never_affirms_a_false_approval(self):
        row=p("Collection","PENDING. Not approved for use at Week 26.")
        r=ask("Is collection approved at Week 26?",[row])
        self.assertEqual(r["passages"],[row]);self.assertEqual(r["sentences"],[])
        self.assertIn("not",r["note"].lower());self.assertEqual(r["mode"],"search")

    def test_explicit_source_id_is_exact(self):
        a=p("Week 26","Schedule remains pending.","FORM-1")
        b=p("Week 26","Schedule remains pending.","FORM-10")
        self.assertEqual(ask("Week 26 source: FORM-1",[a,b])["passages"],[a])
