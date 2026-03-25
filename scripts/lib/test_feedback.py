"""Minimal verification tests for feedback helpers.

Run:
    python3 -m unittest scripts.lib.test_feedback
"""

import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import yb_orchestrator
from lib.feedback import (
    REQUIRED_FEEDBACK_FIELDS,
    resolve_target,
    validate_feedback_entry,
    validate_feedback_entry_or_raise,
)


def _build_entry(**overrides):
    entry = {
        "datetime": "2026-02-19T00:00:00",
        "role": "worker",
        "target": "cmd_0040",
        "issue": "issue",
        "root_cause": "cause",
        "action": "action",
        "expected_metric": "metric",
        "evidence": "evidence",
    }
    entry.update(overrides)
    return entry


class _MemoryStateManager:
    def __init__(self, task_state):
        self.state = {"taskState": {k: dict(v) for k, v in task_state.items()}}

    def get_task_state(self, task_id):
        return self.state["taskState"].get(task_id)

    def get_all_task_states(self):
        return self.state["taskState"]

    def update_task_state(self, task_id, *, phase, loop_count, assigned_worker, **extra):
        next_state = dict(self.state["taskState"].get(task_id, {}))
        next_state.update(
            {
                "phase": phase,
                "loop_count": loop_count,
                "assigned_worker": assigned_worker,
            }
        )
        if extra:
            next_state.update(extra)
        self.state["taskState"][task_id] = next_state

    def acquire_lock(self, lock_name):
        return True

    def release_lock(self, lock_name):
        pass


class _DummyLogger:
    def log_transition(self, **_kwargs):
        return None


class ValidateFeedbackEntryTests(unittest.TestCase):
    def test_validate_feedback_entry_all_fields_present(self):
        result = validate_feedback_entry(_build_entry())
        self.assertEqual(result, (True, []))

    def test_validate_feedback_entry_one_missing_field(self):
        is_valid, missing = validate_feedback_entry(_build_entry(action=""))
        self.assertFalse(is_valid)
        self.assertEqual(missing, ["action"])

    def test_validate_feedback_entry_null_or_empty_values(self):
        is_valid, missing = validate_feedback_entry(
            _build_entry(issue=None, root_cause="  ", evidence="null")
        )
        self.assertFalse(is_valid)
        self.assertEqual(missing, ["issue", "root_cause", "evidence"])

    def test_validate_feedback_entry_or_raise_raises_for_missing(self):
        with self.assertRaises(ValueError):
            validate_feedback_entry_or_raise(_build_entry(role=""))

    def test_non_dict_entry_marks_all_fields_missing(self):
        is_valid, missing = validate_feedback_entry("not-a-dict")
        self.assertFalse(is_valid)
        self.assertEqual(missing, list(REQUIRED_FEEDBACK_FIELDS))


class ResolveTargetTests(unittest.TestCase):
    def test_parent_cmd_id_has_priority(self):
        self.assertEqual(resolve_target("cmd_parent", "task_1"), "cmd_parent")

    def test_unknown_when_parent_and_task_missing(self):
        self.assertEqual(resolve_target(None, None), "unknown")


class OrchestratorDispatchRegressionTests(unittest.TestCase):
    def _build_signal(self, task_id, cmd_id, worker_id):
        return {
            "role": yb_orchestrator.ROLE_IMPLEMENTER,
            "mission": "completed",
            "status": yb_orchestrator.STATUS_DONE,
            "task_id": task_id,
            "cmd_id": cmd_id,
            "worker_id": worker_id,
        }

    def test_v2_last_implementer_dispatches_all_review_tasks(self):
        cmd_id = "cmd_0039"
        task1 = "cmd_0039_task_001"
        task2 = "cmd_0039_task_002"
        sm = _MemoryStateManager(
            {
                task1: {"phase": "implement", "loop_count": 0, "assigned_worker": "worker_1", "cmd_id": cmd_id},
                task2: {"phase": "implement", "loop_count": 0, "assigned_worker": "worker_2", "cmd_id": cmd_id},
            }
        )
        logger = _DummyLogger()
        panes = {"reviewer": "9"}

        first_actions = yb_orchestrator._apply_transition(
            sm,
            logger,
            signal_dict=self._build_signal(task1, cmd_id, "worker_1"),
            panes=panes,
            mode=yb_orchestrator.MODE_V2,
            queue_dir="/tmp",
            quality_gate_enabled=True,
            max_rework_loops=3,
        )
        self.assertEqual(first_actions, [])
        self.assertEqual(sm.get_task_state(task1).get("phase"), "review")

        second_actions = yb_orchestrator._apply_transition(
            sm,
            logger,
            signal_dict=self._build_signal(task2, cmd_id, "worker_2"),
            panes=panes,
            mode=yb_orchestrator.MODE_V2,
            queue_dir="/tmp",
            quality_gate_enabled=True,
            max_rework_loops=3,
        )
        dispatch_actions = [action for action in second_actions if action.get("type") == "dispatch"]
        self.assertEqual([action.get("task_id") for action in dispatch_actions], [task1, task2])
        self.assertEqual([action.get("affected_task_ids") for action in dispatch_actions], [[task1], [task2]])

    def test_v2_reverse_completion_still_dispatches_all_review_tasks(self):
        cmd_id = "cmd_0039"
        task1 = "cmd_0039_task_001"
        task2 = "cmd_0039_task_002"
        sm = _MemoryStateManager(
            {
                task1: {"phase": "implement", "loop_count": 0, "assigned_worker": "worker_1", "cmd_id": cmd_id},
                task2: {"phase": "implement", "loop_count": 0, "assigned_worker": "worker_2", "cmd_id": cmd_id},
            }
        )
        logger = _DummyLogger()
        panes = {"reviewer": "9"}

        first_actions = yb_orchestrator._apply_transition(
            sm,
            logger,
            signal_dict=self._build_signal(task2, cmd_id, "worker_2"),
            panes=panes,
            mode=yb_orchestrator.MODE_V2,
            queue_dir="/tmp",
            quality_gate_enabled=True,
            max_rework_loops=3,
        )
        self.assertEqual(first_actions, [])
        self.assertEqual(sm.get_task_state(task2).get("phase"), "review")

        second_actions = yb_orchestrator._apply_transition(
            sm,
            logger,
            signal_dict=self._build_signal(task1, cmd_id, "worker_1"),
            panes=panes,
            mode=yb_orchestrator.MODE_V2,
            queue_dir="/tmp",
            quality_gate_enabled=True,
            max_rework_loops=3,
        )
        dispatch_actions = [action for action in second_actions if action.get("type") == "dispatch"]
        self.assertEqual([action.get("task_id") for action in dispatch_actions], [task1, task2])
        self.assertEqual([action.get("affected_task_ids") for action in dispatch_actions], [[task1], [task2]])

    def test_legacy_dispatches_current_task_on_each_completion(self):
        cmd_id = "cmd_0039"
        task1 = "cmd_0039_task_001"
        task2 = "cmd_0039_task_002"
        sm = _MemoryStateManager(
            {
                task1: {"phase": "implement", "loop_count": 0, "assigned_worker": "worker_1", "cmd_id": cmd_id},
                task2: {"phase": "implement", "loop_count": 0, "assigned_worker": "worker_2", "cmd_id": cmd_id},
            }
        )
        logger = _DummyLogger()
        panes = {"reviewer": "9"}

        first_actions = yb_orchestrator._apply_transition(
            sm,
            logger,
            signal_dict=self._build_signal(task1, cmd_id, "worker_1"),
            panes=panes,
            mode=yb_orchestrator.MODE_LEGACY,
            queue_dir="/tmp",
            quality_gate_enabled=True,
            max_rework_loops=3,
        )
        first_dispatch_actions = [action for action in first_actions if action.get("type") == "dispatch"]
        self.assertEqual(len(first_dispatch_actions), 1)
        self.assertEqual(first_dispatch_actions[0].get("task_id"), task1)
        self.assertEqual(first_dispatch_actions[0].get("affected_task_ids"), [task1])

        second_actions = yb_orchestrator._apply_transition(
            sm,
            logger,
            signal_dict=self._build_signal(task2, cmd_id, "worker_2"),
            panes=panes,
            mode=yb_orchestrator.MODE_LEGACY,
            queue_dir="/tmp",
            quality_gate_enabled=True,
            max_rework_loops=3,
        )
        second_dispatch_actions = [action for action in second_actions if action.get("type") == "dispatch"]
        self.assertEqual(len(second_dispatch_actions), 1)
        self.assertEqual(second_dispatch_actions[0].get("task_id"), task2)
        self.assertEqual(second_dispatch_actions[0].get("affected_task_ids"), [task2])

    def test_hybrid_dispatches_current_task_on_each_completion(self):
        cmd_id = "cmd_0039"
        task1 = "cmd_0039_task_001"
        task2 = "cmd_0039_task_002"
        sm = _MemoryStateManager(
            {
                task1: {"phase": "implement", "loop_count": 0, "assigned_worker": "worker_1", "cmd_id": cmd_id},
                task2: {"phase": "implement", "loop_count": 0, "assigned_worker": "worker_2", "cmd_id": cmd_id},
            }
        )
        logger = _DummyLogger()
        panes = {"reviewer": "9"}

        first_actions = yb_orchestrator._apply_transition(
            sm,
            logger,
            signal_dict=self._build_signal(task1, cmd_id, "worker_1"),
            panes=panes,
            mode=yb_orchestrator.MODE_HYBRID,
            queue_dir="/tmp",
            quality_gate_enabled=True,
            max_rework_loops=3,
        )
        first_dispatch_actions = [action for action in first_actions if action.get("type") == "dispatch"]
        self.assertEqual(len(first_dispatch_actions), 1)
        self.assertEqual(first_dispatch_actions[0].get("task_id"), task1)
        self.assertEqual(first_dispatch_actions[0].get("affected_task_ids"), [task1])

        second_actions = yb_orchestrator._apply_transition(
            sm,
            logger,
            signal_dict=self._build_signal(task2, cmd_id, "worker_2"),
            panes=panes,
            mode=yb_orchestrator.MODE_HYBRID,
            queue_dir="/tmp",
            quality_gate_enabled=True,
            max_rework_loops=3,
        )
        second_dispatch_actions = [action for action in second_actions if action.get("type") == "dispatch"]
        self.assertEqual(len(second_dispatch_actions), 1)
        self.assertEqual(second_dispatch_actions[0].get("task_id"), task2)
        self.assertEqual(second_dispatch_actions[0].get("affected_task_ids"), [task2])

    def test_planner_fallback_log_uses_v2_routing_label(self):
        cmd_id = "cmd_0039"
        task_id = "cmd_0039_task_001"
        sm = _MemoryStateManager({})
        logger = _DummyLogger()
        signal_dict = {
            "role": yb_orchestrator.ROLE_PLANNER,
            "mission": "completed",
            "status": yb_orchestrator.STATUS_TASKS_READY,
            "task_id": task_id,
            "cmd_id": cmd_id,
            "worker_id": "worker_1",
        }

        with tempfile.TemporaryDirectory() as queue_dir:
            with mock.patch("yb_orchestrator._log") as log_mock:
                yb_orchestrator._apply_transition(
                    sm,
                    logger,
                    signal_dict=signal_dict,
                    panes={},
                    mode=yb_orchestrator.MODE_V2,
                    queue_dir=queue_dir,
                    quality_gate_enabled=True,
                    max_rework_loops=3,
                )

        warn_messages = [
            str(args[1]) for args, _ in log_mock.call_args_list if len(args) >= 2 and args[0] == "warn"
        ]
        self.assertTrue(any("v2 routing (fail-closed)" in message for message in warn_messages))
        self.assertFalse(any("legacy routing (fail-closed)" in message for message in warn_messages))


if __name__ == "__main__":
    unittest.main()
