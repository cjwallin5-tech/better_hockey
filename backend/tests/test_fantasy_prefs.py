import unittest

import auth


class CleanPrefsTests(unittest.TestCase):
    def test_keeps_valid_choice_and_marks(self):
        out = auth.clean_prefs({"past": "less", "taken": {"personal": {"8471214": " Alex Ovechkin "}, "league-7": {"1": "A"}}})
        self.assertEqual(out, {"past": "less", "taken": {"personal": {"8471214": "Alex Ovechkin"}, "league-7": {"1": "A"}}})

    def test_drops_invalid_parts(self):
        out = auth.clean_prefs({"past": "huge", "taken": {"nope": {"1": "A"}, "league-x": {"1": "A"}, "personal": {"abc": "A", "5": "", "6": 7, "7": "ok"}}})
        self.assertEqual(out, {"taken": {"personal": {"7": "ok"}}})

    def test_garbage_in_gives_empty(self):
        self.assertEqual(auth.clean_prefs(None), {})
        self.assertEqual(auth.clean_prefs({"taken": "x"}), {})
        self.assertEqual(auth.clean_prefs({"past": "default", "taken": {}}), {"past": "default"})

    def test_limits(self):
        many = {str(i): f"p{i}" for i in range(1, auth.MAX_TAKEN_PER_SCOPE + 50)}
        out = auth.clean_prefs({"taken": {"personal": many}})
        self.assertEqual(len(out["taken"]["personal"]), auth.MAX_TAKEN_PER_SCOPE)
        scopes = {f"league-{i}": {"1": "a"} for i in range(auth.MAX_TAKEN_SCOPES + 5)}
        self.assertEqual(len(auth.clean_prefs({"taken": scopes})["taken"]), auth.MAX_TAKEN_SCOPES)


if __name__ == "__main__":
    unittest.main()
