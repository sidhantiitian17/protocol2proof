"""Decision history stays append-only; stale inherited decisions require fresh review."""
import copy
import unittest
from protocol2proof.workflow import ReviewStore, WorkflowError
from test_workflow import build, choice


class CarryLineageTests(unittest.TestCase):
    def test_a_revised_source_invalidates_descendants_but_not_new_target_review(self):
        store=ReviewStore()
        self.addCleanup(store.close)
        old=build(); middle=copy.deepcopy(old); middle["study"]["version"]="2"
        end=copy.deepcopy(old); end["study"]["version"]="3"
        q=store.queue(old)
        row=next(r for r in q["rows"] if not r["blockers"] and r["family"]=="ecrf")
        def current(version):
            return next(r for r in store.queue(version)["rows"] if r["row_id"]==row["row_id"])
        store.decide(old,**choice(q,row))
        store.amend(old,middle)
        store.amend(middle,end)
        old_target=current(middle); history=store.history(middle)
        self.assertEqual("accepted",current(end)["state"])
        store.decide(old,**choice(q,current(old),"reject",reason="Reviewed updated interpretation"))
        for version in (middle,end):
            self.assertEqual("stale",current(version)["state"])
        self.assertEqual(history,store.history(middle))  # historical acceptance is not rewritten
        for source,target in ((old,middle),(middle,end)):
            out=store.amend(source,target)
            self.assertFalse(out["preserved"])
            self.assertEqual([row["row_id"]],[v["row_id"] for v in out["stale"]])
        dest=store.queue(middle)
        with self.assertRaisesRegex(WorkflowError,"STALE_TOKEN"):
            store.decide(middle,**choice(dest,old_target,"reject"))
        store.decide(middle,**choice(dest,current(middle),"accept",reason="Fresh target review"))
        self.assertEqual("accepted",current(middle)["state"])
        self.assertEqual(1,len(store.amend(old,middle)["superseded"]))
        self.assertEqual("stale",current(end)["state"])
