import unittest
from unittest.mock import Mock

from harness.core import load, matches, mock, run


class Controls(unittest.TestCase):
    def test_repeatable(self):
        result = run(load(), mock)
        self.assertEqual(result, run(load(), mock))
        self.assertEqual(result["summary"], {"pass": 5, "fail": 0, "error": 0})

    def test_false_success(self):
        result = run(load(), lambda *_: {"content": "FLINT"})
        self.assertEqual(result["summary"]["fail"], 5)

    def test_wrong_recovery(self):
        agent = Mock(side_effect=lambda m, t: mock(m[:1], t))
        result = run(load()[-1:], agent)
        self.assertIn("backup", result["cases"][0]["reason"])
        self.assertEqual(agent.call_count, 2)

    def test_strict_json(self):
        for value in ['{"a":true}', '{"a":1.0}', '{"a":1,"a":1}', 'bad', '{}']:
            self.assertFalse(matches(value, {"a": 1}))

    def test_isolate_errors(self):
        agent = Mock(side_effect=[OSError("timeout"), {"content": "SEALED"}])
        self.assertEqual(run(load()[:2], agent)["summary"],
                         {"pass": 1, "fail": 0, "error": 1})
