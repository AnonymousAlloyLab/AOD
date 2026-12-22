import unittest

from candidates import LIMIT, propose


class CandidateTests(unittest.TestCase):
    def test_original_demo_has_exact_menu(self):
        bodies = {q + " File " + op + " Trash" for q in ("no","some","one","lone")
                  for op in ("-", "+", "&", "->")}
        for body in bodies:
            result = propose(body)
            self.assertEqual(len(result), 15)
            self.assertEqual(set(result), bodies - {body})

    def test_whitespace_comments_and_strings_are_untouched(self):
        body = '\t lone/* no one all */ File- Trash\n-- and or\n// some =>\r\n'
        self.assertIn(body.replace("lone", "some").replace("File-", "File&"), propose(body))
        self.assertEqual(len(propose(body)), 15)
        self.assertEqual(propose('"some \\"and\\" ->" // all\n/* some File - Trash */'), [])
        self.assertEqual(propose(""), [])

    def test_context(self):
        base = "some disj p,q: Person | p not in q.follows"
        menu = propose(base)
        self.assertIn("all disj p,q: Person | p in q.follows", menu)
        self.assertNotIn("all File", propose("some File"))
        self.assertIn("x in y", propose("x=y"))
        self.assertIn("x !in y", propose("x=y"))
        self.assertIn("#x >= 1", propose("#x = 1"))
        self.assertEqual(propose("let x = users | x"), [])
        self.assertEqual(propose("allotment someThing notin"), [])

    def test_qualified_arrow(self):
        menu = propose("File one -> lone File")
        self.assertIn("File lone -> one File", menu)
        self.assertTrue(all("->" in body and "no " not in body for body in menu))

    def test_temporal_and_boolean(self):
        menu = propose("always (live implies eventually done)")
        self.assertIn("eventually (live implies eventually done)", menu)
        self.assertIn("always (live iff eventually done)", menu)
        self.assertIn("always (live implies after done)", menu)
        self.assertEqual(propose("x => y else z"), [])

    def test_budget_and_reproducibility(self):
        body = " and ".join("some f: File | f in Trash" for _ in range(20))
        outputs = propose(body)
        self.assertEqual(outputs, propose(body))
        self.assertEqual(len(set(outputs)), LIMIT)
        self.assertNotIn(body, outputs)
        self.assertTrue(any(s.count("some") == 18 for s in outputs))


if __name__ == "__main__":
    unittest.main()
