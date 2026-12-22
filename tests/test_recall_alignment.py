import unittest

from protocol2proof.recall_alignment import score_forms


def row(oid, kind, *, activities=("A",), cells=("E1",), pending=(), **kw):
    return dict(id=oid, kind=kind, activities=activities, cells=cells, pending=pending, **kw)


def score(prediction, reference):
    return score_forms(prediction, reference, study="STUDY", version="1")


def counts(report, key):
    return tuple(report[key][k] for k in ("tp", "fp", "fn"))


class RecallAlignmentTests(unittest.TestCase):
    def test_aligned_metric_never_overwrites_exact_oid_metric(self):
        p = [row("P-1", "proposed_new"), row("LB", "library", activities=("B",))]
        r = [row("SPONSOR-1", "new"), row("LB", "library", activities=("B",))]
        report = score(p, r)
        self.assertEqual(counts(report, "exact_oid"), (1, 1, 1))
        self.assertEqual(counts(report, "strict_library"), (1, 0, 0))
        self.assertEqual(counts(report, "aligned"), (2, 0, 0))

    def test_new_alignment_does_not_look_at_visit_overlap_or_order(self):
        p = [row("P-1", "proposed_new", cells=("E2",)), row("P-2", "proposed_new")]
        r = [row("G-1", "new"), row("G-2", "new", cells=("E2",))]
        self.assertEqual(counts(score(p, r), "aligned"), (0, 2, 2))

    def test_stable_semantic_discriminator_can_resolve_collision(self):
        p = [row("P-1", "proposed_new", domain="FA"), row("P-2", "proposed_new", domain="VS")]
        r = [row("G-1", "new", domain="vs"), row("G-2", "new", domain="FA", cells=("E2",))]
        self.assertEqual(counts(score(p, r), "aligned"), (1, 1, 1))

    def test_one_missing_discriminator_never_allocates_remainder_by_default(self):
        p = [row("P-1", "proposed_new", domain="FA"), row("P-2", "proposed_new", domain="VS")]
        r = [row("G-1", "new"), row("G-2", "new", domain="FA")]
        self.assertEqual(counts(score(p, r), "aligned"), (0, 2, 2))

    def test_empty_subset_and_scope_conflicts_are_not_identity(self):
        for activities, domain in [((), "FA"), (("A", "B"), "FA"), (("A",), "VS")]:
            with self.subTest(activities=activities, domain=domain):
                p = [row("P-1", "proposed_new", activities=activities, domain=domain)]
                self.assertEqual(counts(score(p, [row("G-1", "new", domain="FA")]), "aligned"), (0, 1, 1))

    def test_unaligned_id_collision_with_unrelated_reference_stays_false(self):
        p = [row("REF", "proposed_new", activities=("WRONG",))]
        r = [row("REF", "new")]
        report = score(p, r)
        self.assertEqual(counts(report, "aligned"), (0, 1, 1))
        self.assertEqual(counts(report, "exact_oid"), (0, 1, 1))

    def test_proposed_alias_is_not_an_official_oid_even_if_activity_matches(self):
        report = score([row("REF", "proposed_new")], [row("REF", "new")])
        self.assertEqual(counts(report, "exact_oid"), (0, 1, 1))
        self.assertEqual(counts(report, "aligned"), (1, 0, 0))
        self.assertEqual(report["exact_oid"]["support"], 1)
        self.assertEqual(report["exact_oid"]["predicted"], 1)

    def test_library_does_not_align_by_activity_or_substitute_for_new(self):
        p = [row("G-1", "library"), row("LB-A", "library", activities=("B",))]
        r = [row("G-1", "new"), row("LB-B", "library", activities=("B",))]
        report = score(p,r)
        self.assertEqual(counts(report,"aligned"), (0,2,2))
        self.assertEqual(counts(report,"strict_library"), (0,2,1))

    def test_pending_and_log_are_distinct(self):
        p = [row("P-1","proposed_new",pending=("LOGS",))]
        r = [row("G-1","new",cells=("E1","LOGS"))]
        report = score(p,r)
        self.assertEqual(counts(report,"aligned"), (1,0,1))
        self.assertEqual(report["pending_cells"],1)
        self.assertEqual(counts(report,"exact_oid"), (0,1,2))

    def test_duplicate_and_scope_violations_rejected(self):
        for predictions in (
            [row("LB","library"),row("LB","library")],
            [row("LB","library",study="ANOTHER")],
            [row("LB","library",version="2")],
            [row("LB","library",cells=("E1","E1"))],
            [row("LB","library",pending=("E1",))],
            [row("LB","library",activities=("A","A"))],
            [row("LB","library",cells=(" ",))],
        ):
            with self.subTest(predictions=predictions), self.assertRaises(ValueError):
                score(predictions,[])

    def test_aligned_breakdowns_and_independently_confirmed_domains(self):
        p = [row("LB", "library", activities=("LB",), cells=("E1", "LOGS")),
             row("P1", "proposed_new", activities=("A",), domain="FA", cells=("E1", "LOGS")),
             row("P2", "proposed_new", activities=("B",), domain="VS"),
             row("P3", "proposed_new", activities=("C",), domain="unknown")]
        r = [row("LB", "library", activities=("LB",), cells=("E1",)),
             row("G1", "new", activities=("A",), domain="fa", cells=("E1", "LOGS")),
             row("G2", "new", activities=("B",)),
             row("G3", "new", activities=("C",), domain="unknown")]
        s = score(p, r)
        self.assertEqual(counts(s, "aligned"), (5, 1, 0))
        self.assertEqual(counts(s, "aligned_library"), (1, 1, 0))
        self.assertEqual(counts(s, "aligned_new"), (4, 0, 0))
        self.assertEqual(counts(s, "aligned_schedule"), (4, 0, 0))
        self.assertEqual(counts(s, "aligned_logs"), (1, 1, 0))
        self.assertEqual(counts(s, "aligned_domain_confirmed"), (3, 3, 2))

    def test_empty_scores_not_misleading(self):
        for name in ("aligned","exact_oid","strict_library"):
            report=score([],[])[name]
            self.assertIsNone(report["precision"])
            self.assertIsNone(report["recall"])
