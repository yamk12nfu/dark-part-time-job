"""Unit tests for yb_orchestrator helpers.

Run:
    python3 -m unittest scripts.lib.test_orchestrator
"""

import os
import sys
import unittest

SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import yb_orchestrator


class _MemoryStateManager:
    def __init__(self, task_state):
        self.state = {"taskState": {k: dict(v) for k, v in task_state.items()}}

    def get_all_task_states(self):
        return self.state["taskState"]


class DeriveCmdIdTests(unittest.TestCase):
    def test_derive_cmd_id_with_task_suffix(self):
        self.assertEqual(yb_orchestrator._derive_cmd_id("cmd_0002_task_001"), "cmd_0002")

    def test_derive_cmd_id_with_plain_cmd_pattern(self):
        self.assertEqual(yb_orchestrator._derive_cmd_id("cmd_0002"), "cmd_0002")

    def test_derive_cmd_id_with_empty_string(self):
        self.assertEqual(yb_orchestrator._derive_cmd_id(""), "")

    def test_derive_cmd_id_with_random_string(self):
        self.assertEqual(yb_orchestrator._derive_cmd_id("random_string"), "")


class HasPendingImplementersTests(unittest.TestCase):
    def test_ghost_entry_only_is_not_pending(self):
        cmd_id = "cmd_0002"
        sm = _MemoryStateManager({cmd_id: {"cmd_id": cmd_id, "phase": "implement"}})
        self.assertFalse(yb_orchestrator._has_pending_implementers(sm, cmd_id))

    def test_ghost_entry_and_real_implementer_task_is_pending(self):
        cmd_id = "cmd_0002"
        sm = _MemoryStateManager(
            {
                cmd_id: {"cmd_id": cmd_id, "phase": "implement"},
                "cmd_0002_task_001": {"cmd_id": cmd_id, "phase": "implement"},
            }
        )
        self.assertTrue(yb_orchestrator._has_pending_implementers(sm, cmd_id))

    def test_ghost_entry_and_review_only_is_not_pending(self):
        cmd_id = "cmd_0002"
        sm = _MemoryStateManager(
            {
                cmd_id: {"cmd_id": cmd_id, "phase": "implement"},
                "cmd_0002_task_001": {"cmd_id": cmd_id, "phase": "review"},
            }
        )
        self.assertFalse(yb_orchestrator._has_pending_implementers(sm, cmd_id))


if __name__ == "__main__":
    unittest.main()
