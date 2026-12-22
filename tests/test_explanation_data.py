"""Grounding, privacy and input boundaries for novice explanations."""

from copy import deepcopy
import gzip
import json
from pathlib import Path
import unittest

from explanation_data import build_evidence


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = Path(__file__).resolve().parents[1] / "data"
        schemas = json.loads((data / "schemas.json").read_text())
        ids = {6, 1697, 11281, 21796, 24167, 26435, 58227, 59861}
        cls.cases = {}
        with gzip.open(data / "corpus.jsonl.gz") as src, gzip.open(data / "examples.jsonl.gz") as pairs:
            for i, (line, example) in enumerate(zip(src, pairs), 1):
                if i in ids:
                    case = json.loads(line) | json.loads(example)
                    case["schema"] = schemas[case["schema"]]
                    cls.cases[i] = case

    def test_original_labels_and_live_edit(self):
        for i, student, reference in [(59861, True, False), (24167, False, True),
                                      (26435, True, False), (1697, False, False)]:
            case = self.cases[i]
            out = build_evidence(case, "pair", case["original"])
            self.assertEqual(out["submittedBody"], case["body"].strip())
            self.assertIs(out["original"].pop("studentAccepts"), student)
            self.assertIs(out["original"].pop("referenceAccepts"), reference)
            # Copy original, rather than the catalog's suggested contrast.
            self.assertEqual(out["edited"], out["original"])

    def test_question_and_witness_do_not_expose_answers_or_source(self):
        case = deepcopy(self.cases[59861])
        private = "NEVER_SEND_THIS"
        for key in ("source", "oracle", "path", "trace", "suffix", "prefix", "bits", "answers"):
            case[key] = private
        case["schema"]["fields"][0]["private"] = private
        case["schema"]["sigs"][0]["private"] = private
        for kind in ("question", "witness", "pair"):
            out = build_evidence(case, kind, case["edited"])
            self.assertNotIn(private, json.dumps(out))
            if kind != "pair":
                self.assertEqual(set(out), {"kind", "prompt", "scope", "bitwidth", "time",
                                            "temporal", "sets", "fields", "instance"})
                self.assertEqual(set(out["instance"]), {"frames", "observedFrame", "loopToFrame"})
                self.assertNotIn(case["body"].strip(), json.dumps(out))
        with self.assertRaises(ValueError):
            build_evidence(case, "question", {"instance": case["edited"], "bits": "001"})
        with self.assertRaises(ValueError):
            build_evidence(case, "answer", case["edited"])

    def test_preserve_ternary_tuples_and_copy_data(self):
        case = deepcopy(self.cases[6])
        out = build_evidence(case, "question", case["original"])
        field = out["instance"]["frames"][0]["fields"]["Class.Groups"]
        rows = case["original"]["frames"][0]["Class.Groups"]
        self.assertEqual(field, dict(count=len(rows), complete=True, tuples=rows))
        self.assertEqual(out["fields"]["Class.Groups"]["types"], ["Class", "Person", "Group"])
        field["tuples"][0].clear()
        self.assertEqual(len(rows[0]), 3)

    def test_dense_fields_are_explicit_samples_with_exact_totals(self):
        case = self.cases[26435]
        out = build_evidence(case, "pair", case["edited"])
        frame = out["original"]["frames"][0]
        field = frame["fields"]["State.trans"]
        self.assertEqual((out["bitwidth"], frame["sets"]["Init"]["count"]), (4, 17))
        self.assertEqual(field["count"], 2448)
        self.assertEqual(sum(field["countsBySource"].values()), field["count"])
        self.assertEqual(field["countsBySource"]["State$0"], 137)
        self.assertFalse(field["complete"])
        self.assertNotIn("tuples", field)
        self.assertEqual(len(field["sampleTuples"]), 12)
        for row in field["sampleTuples"]:
            self.assertIn(row, case["original"]["frames"][0]["State.trans"])
        self.assertLess(len(json.dumps(out)), 4096)

    def test_time_wraps_to_one_based_frame(self):
        case = self.cases[58227]
        out = build_evidence(case, "witness", case["original"])
        self.assertEqual(out["time"], 2)
        self.assertEqual(out["instance"]["observedFrame"], 1)
        self.assertEqual(out["instance"]["loopToFrame"], 1)
        self.assertEqual(out["instance"]["framesThroughObservation"], [1, 2, 1])
        self.assertEqual(out["instance"]["nextFrame"], 2)
        self.assertEqual([f["frame"] for f in out["instance"]["frames"]], [1, 2])
        changed = build_evidence(case, "question", dict(case["original"], loop=1))
        self.assertEqual(changed["instance"]["observedFrame"], 2)

    def test_ordered_members_follow_rank_not_tuple_iteration(self):
        case = self.cases[11281]
        example = deepcopy(case["original"])
        example["frames"][0]["Grade"].reverse()
        evidence = build_evidence(case, "question", example)
        self.assertEqual(evidence["instance"]["frames"][0]["sets"]["Grade"]["members"],
                         [f"Grade${i}" for i in range(17)])

    def test_incomplete_edit_can_be_explained(self):
        case = self.cases[21796]
        edit = deepcopy(case["edited"])
        edit["frames"][0]["Work.ids"] = []  # Missing required relation on each work.
        out = build_evidence(case, "pair", edit)
        self.assertEqual(out["edited"]["frames"][0]["fields"]["Work.ids"]["count"], 0)

    def test_reject_extra_invalid_or_out_of_scope_data(self):
        case = self.cases[59861]
        instance = case["original"]
        frame = instance["frames"][0]
        for bad in [None, {}, dict(instance, answer=True), dict(instance, loop=False),
                    dict(instance, loop=1), dict(instance, frames=[frame] * 2)]:
            with self.assertRaises(ValueError):
                build_evidence(case, "question", bad)
        for change in [{"secret": []}, {"File": ["Other$0"]}, {"File": ["File$3"]},
                       {"File": ["File$0"] * 2}, {"Trash": ["File$1"]}, {"File.link": [None]},
                       {"File.link": [["File$0"]]}, {"File.link": [["File$0", "File$1"]]}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                build_evidence(case, "pair", dict(instance, frames=[frame | change]))
