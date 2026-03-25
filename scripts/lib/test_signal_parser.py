"""Unit tests for scripts/lib/signal_parser.py.

Run:
    python3 -m unittest discover -s scripts/lib -p 'test_signal_parser*'
"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from signal_parser import extract_last_json_object


class ExtractLastJsonObjectTests(unittest.TestCase):
    def test_extracts_json_signal_after_diff_output(self):
        text = """--- a/test.py
+++ b/test.py
@@ -1,3 +1,4 @@
 def foo():
+    return {"key": "value"}
 def bar():
-    pass
{"mission": "completed", "task_id": "cmd_0002", "role": "implementer", "status": "done"}"""

        parsed = extract_last_json_object(text)

        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.get("mission"), "completed")
        self.assertEqual(parsed.get("task_id"), "cmd_0002")
        self.assertEqual(parsed.get("role"), "implementer")
        self.assertEqual(parsed.get("status"), "done")

    def test_extracts_json_signal_when_diff_contains_unclosed_brace(self):
        text = (
            'if condition {\n'
            "  broken\n"
            '{"mission": "completed", "task_id": "t1", "role": "implementer", "status": "done"}'
        )

        parsed = extract_last_json_object(text)

        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.get("task_id"), "t1")

    def test_returns_last_json_when_multiple_json_lines_exist(self):
        text = "\n".join(
            [
                '{"mission": "completed", "task_id": "t1", "role": "implementer", "status": "done"}',
                '{"mission": "completed", "task_id": "t2", "role": "implementer", "status": "done"}',
            ]
        )

        parsed = extract_last_json_object(text)

        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.get("task_id"), "t2")

    def test_fallback_fires_even_when_ranges_nonempty_but_unparseable(self):
        text = 'prefix { nope }\n{"mission":"completed"}'

        with mock.patch("signal_parser._collect_json_object_ranges", return_value=[(7, 14)]):
            parsed = extract_last_json_object(text)

        self.assertEqual(parsed, {"mission": "completed"})


if __name__ == "__main__":
    unittest.main()
