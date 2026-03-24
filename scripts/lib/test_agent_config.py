"""Unit tests for scripts/lib/agent_config.py.

Run:
    python3 scripts/lib/test_agent_config.py
"""

import os
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agent_config import (
    CLI_PRESETS,
    DEFAULT_INITIAL_MESSAGE,
    LEGACY_DEFAULTS,
    V2_ROLE_DEFAULTS,
    _default_cli_for_role,
    _default_mode_for_role,
    _should_inject_model,
    _is_missing,
    build_initial_message,
    build_launch_command,
    get_cli_binary,
    get_worker_count,
    load_agent_config,
)


class TestAgentConfig(unittest.TestCase):
    def _write_temp_config(self, content: str) -> str:
        tmp = tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".yaml",
            prefix="agent_cfg_",
            delete=False,
            encoding="utf-8",
        )
        try:
            tmp.write(textwrap.dedent(content).lstrip("\n"))
            tmp.flush()
        finally:
            tmp.close()

        self.addCleanup(lambda p=tmp.name: os.path.exists(p) and os.remove(p))
        return tmp.name

    def test_preset_resolution(self):
        self.assertIn("claude", CLI_PRESETS)
        self.assertIn("gemini", CLI_PRESETS)
        self.assertIn("codex", CLI_PRESETS)

        path_a = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: claude
              worker:
                cli: codex
            """
        )
        claude_cfg = load_agent_config(path_a, "oyabun")
        codex_cfg = load_agent_config(path_a, "worker")

        self.assertEqual(claude_cfg.get("command"), "claude --dangerously-skip-permissions")
        self.assertEqual(claude_cfg.get("mode"), "interactive")
        self.assertIn("codex", codex_cfg.get("command", ""))
        self.assertEqual(codex_cfg.get("mode"), "batch_stdin")

        path_b = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: gemini
            """
        )
        gemini_cfg = load_agent_config(path_b, "oyabun")
        self.assertIn("gemini", gemini_cfg.get("command", ""))
        self.assertEqual(gemini_cfg.get("mode"), "interactive")

    def test_legacy_fallback(self):
        path = self._write_temp_config(
            """
            workers:
              codex_count: 5
            codex:
              sandbox: workspace-write
              model: default
            """
        )
        oyabun_cfg = load_agent_config(path, "oyabun")
        worker_cfg = load_agent_config(path, "worker")

        self.assertIn("claude", oyabun_cfg.get("command", ""))
        self.assertIn("codex", worker_cfg.get("command", ""))

    def test_partial_spec_fallback(self):
        self.assertIn("oyabun", LEGACY_DEFAULTS)
        self.assertIn("worker", LEGACY_DEFAULTS)

        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: gemini
            """
        )

        oyabun_cfg = load_agent_config(path, "oyabun")
        waka_cfg = load_agent_config(path, "waka")
        worker_cfg = load_agent_config(path, "worker")
        plan_cfg = load_agent_config(path, "plan")
        plan_review_cfg = load_agent_config(path, "plan_review")

        self.assertIn("gemini", oyabun_cfg.get("command", ""))
        self.assertIn("claude", waka_cfg.get("command", ""))
        self.assertIn("codex", worker_cfg.get("command", ""))
        self.assertIn("claude", plan_cfg.get("command", ""))
        self.assertIn("codex", plan_review_cfg.get("command", ""))

    def test_v2_role_defaults(self):
        self.assertEqual(
            V2_ROLE_DEFAULTS,
            {
                "planner": "claude",
                "architect": "claude",
                "implementer": "claude",
                "reviewer": "claude",
                "quality_gate": "claude",
            },
        )

    def test_v2_planner_default_cli(self):
        self.assertEqual(_default_cli_for_role("planner"), "claude")

    def test_v2_architect_default_cli(self):
        self.assertEqual(_default_cli_for_role("architect"), "claude")

    def test_v2_implementer_default_cli(self):
        self.assertEqual(_default_cli_for_role("implementer"), "claude")

    def test_v2_reviewer_default_cli(self):
        self.assertEqual(_default_cli_for_role("reviewer"), "claude")

    def test_v2_quality_gate_default_cli(self):
        self.assertEqual(_default_cli_for_role("quality_gate"), "claude")

    def test_v2_planner_default_mode(self):
        self.assertEqual(_default_mode_for_role("planner"), "interactive")

    def test_v2_architect_default_mode(self):
        self.assertEqual(_default_mode_for_role("architect"), "interactive")

    def test_v2_implementer_default_mode(self):
        self.assertEqual(_default_mode_for_role("implementer"), "batch_stdin")

    def test_v2_reviewer_default_mode(self):
        self.assertEqual(_default_mode_for_role("reviewer"), "batch_stdin")

    def test_v2_quality_gate_default_mode(self):
        self.assertEqual(_default_mode_for_role("quality_gate"), "batch_stdin")

    def test_v2_roles_default_cli_and_mode(self):
        path = self._write_temp_config(
            """
            workers:
              codex_count: 5
            """
        )
        expected = {
            "planner": "interactive",
            "architect": "interactive",
            "implementer": "batch_stdin",
            "reviewer": "batch_stdin",
            "quality_gate": "batch_stdin",
        }

        for role, expected_mode in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("cli"), "claude")
                self.assertEqual(cfg.get("mode"), expected_mode)
                if expected_mode == "interactive":
                    self.assertEqual(cfg.get("command"), "claude --dangerously-skip-permissions")
                else:
                    self.assertEqual(cfg.get("command"), "claude --dangerously-skip-permissions -p")

    def test_v2_roles_empty_sections_use_default_cli_and_mode(self):
        path = self._write_temp_config(
            """
            agents:
              planner:
              architect:
              implementer:
              reviewer:
              quality_gate:
            """
        )
        expected = {
            "planner": {
                "mode": "interactive",
                "command": "claude --dangerously-skip-permissions",
            },
            "architect": {
                "mode": "interactive",
                "command": "claude --dangerously-skip-permissions",
            },
            "implementer": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
            },
            "reviewer": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
            },
            "quality_gate": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
            },
        }

        for role, expected_cfg in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("cli"), "claude")
                self.assertEqual(cfg.get("mode"), expected_cfg["mode"])
                self.assertEqual(cfg.get("command"), expected_cfg["command"])

    def test_v2_roles_defaults_without_config_file_build_launch_command(self):
        fd, missing_path = tempfile.mkstemp(suffix=".yaml", prefix="agent_cfg_missing_v2_")
        os.close(fd)
        os.remove(missing_path)
        self.addCleanup(lambda p=missing_path: os.path.exists(p) and os.remove(p))

        expected = {
            "planner": {
                "mode": "interactive",
                "command": "claude --dangerously-skip-permissions",
                "launch": ["claude", "--dangerously-skip-permissions"],
            },
            "architect": {
                "mode": "interactive",
                "command": "claude --dangerously-skip-permissions",
                "launch": ["claude", "--dangerously-skip-permissions"],
            },
            "implementer": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
            "reviewer": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
            "quality_gate": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
        }

        for role, expected_cfg in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(missing_path, role)
                self.assertEqual(cfg.get("cli"), "claude")
                self.assertEqual(cfg.get("mode"), expected_cfg["mode"])
                self.assertEqual(cfg.get("command"), expected_cfg["command"])
                self.assertEqual(build_launch_command(cfg), expected_cfg["launch"])

    def test_v2_roles_default_cli_and_mode_with_worker_override_present(self):
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
            codex:
              sandbox: danger-full-access
              model: high
            """
        )

        expected = {
            "planner": "interactive",
            "architect": "interactive",
            "implementer": "batch_stdin",
            "reviewer": "batch_stdin",
            "quality_gate": "batch_stdin",
        }

        for role, expected_mode in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("cli"), "claude")
                self.assertEqual(cfg.get("mode"), expected_mode)
                self.assertEqual(get_cli_binary(cfg), "claude")

    def test_v2_roles_custom_cli_without_command_falls_back_to_defaults(self):
        path = self._write_temp_config(
            """
            agents:
              planner:
                cli: custom
                mode: batch_stdin
              architect:
                cli: custom
                mode: batch_stdin
              implementer:
                cli: custom
                mode: interactive
              reviewer:
                cli: custom
                mode: interactive
              quality_gate:
                cli: custom
                mode: interactive
            """
        )
        expected = {
            "planner": {
                "mode": "interactive",
                "command": "claude --dangerously-skip-permissions",
                "launch": ["claude", "--dangerously-skip-permissions"],
            },
            "architect": {
                "mode": "interactive",
                "command": "claude --dangerously-skip-permissions",
                "launch": ["claude", "--dangerously-skip-permissions"],
            },
            "implementer": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
            "reviewer": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
            "quality_gate": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
        }

        for role, expected_cfg in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("cli"), "claude")
                self.assertEqual(cfg.get("mode"), expected_cfg["mode"])
                self.assertEqual(cfg.get("command"), expected_cfg["command"])
                self.assertEqual(build_launch_command(cfg), expected_cfg["launch"])
                self.assertEqual(cfg.get("model_flag"), "--model")
                self.assertEqual(cfg.get("initial_message"), DEFAULT_INITIAL_MESSAGE)

    def test_v2_roles_unknown_cli_falls_back_to_default_cli_and_mode(self):
        path = self._write_temp_config(
            """
            agents:
              planner:
                cli: unknown_cli
                mode: batch_stdin
              architect:
                cli: unknown_cli
                mode: batch_stdin
              implementer:
                cli: unknown_cli
                mode: interactive
              reviewer:
                cli: unknown_cli
                mode: interactive
              quality_gate:
                cli: unknown_cli
                mode: interactive
            """
        )
        expected = {
            "planner": {
                "mode": "interactive",
                "command": "claude --dangerously-skip-permissions",
                "launch": ["claude", "--dangerously-skip-permissions"],
            },
            "architect": {
                "mode": "interactive",
                "command": "claude --dangerously-skip-permissions",
                "launch": ["claude", "--dangerously-skip-permissions"],
            },
            "implementer": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
            "reviewer": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
            "quality_gate": {
                "mode": "batch_stdin",
                "command": "claude --dangerously-skip-permissions -p",
                "launch": ["claude", "--dangerously-skip-permissions", "-p"],
            },
        }

        for role, expected_cfg in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("cli"), "claude")
                self.assertEqual(cfg.get("mode"), expected_cfg["mode"])
                self.assertEqual(cfg.get("command"), expected_cfg["command"])
                self.assertEqual(build_launch_command(cfg), expected_cfg["launch"])

    def test_v2_roles_explicit_cli_override_keeps_role_default_mode(self):
        path = self._write_temp_config(
            """
            agents:
              planner:
                cli: codex
              architect:
                cli: codex
              implementer:
                cli: gemini
              reviewer:
                cli: gemini
              quality_gate:
                cli: codex
            """
        )
        expected = {
            "planner": {
                "cli": "codex",
                "mode": "interactive",
                "command": "codex --dangerously-bypass-approvals-and-sandbox",
                "launch": ["codex", "--dangerously-bypass-approvals-and-sandbox"],
            },
            "architect": {
                "cli": "codex",
                "mode": "interactive",
                "command": "codex --dangerously-bypass-approvals-and-sandbox",
                "launch": ["codex", "--dangerously-bypass-approvals-and-sandbox"],
            },
            "implementer": {
                "cli": "gemini",
                "mode": "batch_stdin",
                "command": "gemini",
                "launch": ["gemini"],
            },
            "reviewer": {
                "cli": "gemini",
                "mode": "batch_stdin",
                "command": "gemini",
                "launch": ["gemini"],
            },
            "quality_gate": {
                "cli": "codex",
                "mode": "batch_stdin",
                "command": "codex exec --sandbox {sandbox} -",
                "launch": ["codex", "exec", "--sandbox", "workspace-write", "-"],
            },
        }

        for role, expected_cfg in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("cli"), expected_cfg["cli"])
                self.assertEqual(cfg.get("mode"), expected_cfg["mode"])
                self.assertEqual(cfg.get("command"), expected_cfg["command"])
                self.assertEqual(build_launch_command(cfg), expected_cfg["launch"])

    def test_v2_roles_only_sandbox_inherits_from_codex_section(self):
        path = self._write_temp_config(
            """
            codex:
              sandbox: danger-full-access
              approval: never
              model: high
              web_search: true
            """
        )
        expected_modes = {
            "planner": "interactive",
            "architect": "interactive",
            "implementer": "batch_stdin",
            "reviewer": "batch_stdin",
            "quality_gate": "batch_stdin",
        }

        for role, expected_mode in expected_modes.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("cli"), "claude")
                self.assertEqual(cfg.get("mode"), expected_mode)
                self.assertEqual(cfg.get("sandbox"), "danger-full-access")
                self.assertIsNone(cfg.get("approval"))
                self.assertIsNone(cfg.get("model"))
                self.assertIsNone(cfg.get("web_search"))

    def test_v2_roles_default_sandbox_approval_model_web_search(self):
        path = self._write_temp_config(
            """
            workers:
              codex_count: 5
            """
        )
        expected_modes = {
            "planner": "interactive",
            "architect": "interactive",
            "implementer": "batch_stdin",
            "reviewer": "batch_stdin",
            "quality_gate": "batch_stdin",
        }

        for role, expected_mode in expected_modes.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("mode"), expected_mode)
                self.assertEqual(cfg.get("sandbox"), "workspace-write")
                self.assertIsNone(cfg.get("approval"))
                self.assertIsNone(cfg.get("model"))
                self.assertIsNone(cfg.get("web_search"))

    def test_v2_roles_default_get_cli_binary_is_claude(self):
        path = self._write_temp_config(
            """
            workers:
              codex_count: 5
            """
        )
        roles = ["planner", "architect", "implementer", "reviewer", "quality_gate"]

        for role in roles:
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("cli"), "claude")
                self.assertEqual(get_cli_binary(cfg), "claude")

    def test_v2_roles_default_initial_message_template_expands(self):
        path = self._write_temp_config(
            """
            workers:
              codex_count: 5
            """
        )
        prompt_path = "/tmp/v2_role_prompt.md"
        roles = ["planner", "architect", "implementer", "reviewer", "quality_gate"]

        for role in roles:
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                message = build_initial_message(cfg, prompt_path=prompt_path, role=role)
                self.assertEqual(
                    message,
                    DEFAULT_INITIAL_MESSAGE.format(prompt_path=prompt_path, role=role),
                )

    def test_v2_roles_model_injection_respects_mode(self):
        path = self._write_temp_config(
            """
            agents:
              planner:
                model: sonnet
              architect:
                model: opus
              implementer:
                model: haiku
              reviewer:
                model: sonnet
              quality_gate:
                model: opus
            """
        )
        expected = {
            "planner": {
                "mode": "interactive",
                "launch": ["claude", "--dangerously-skip-permissions", "--model", "sonnet"],
            },
            "architect": {
                "mode": "interactive",
                "launch": ["claude", "--dangerously-skip-permissions", "--model", "opus"],
            },
            "implementer": {
                "mode": "batch_stdin",
                "launch": ["claude", "--dangerously-skip-permissions", "-p", "--model", "haiku"],
            },
            "reviewer": {
                "mode": "batch_stdin",
                "launch": ["claude", "--dangerously-skip-permissions", "-p", "--model", "sonnet"],
            },
            "quality_gate": {
                "mode": "batch_stdin",
                "launch": ["claude", "--dangerously-skip-permissions", "-p", "--model", "opus"],
            },
        }

        for role, expected_cfg in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                self.assertEqual(cfg.get("mode"), expected_cfg["mode"])
                self.assertEqual(build_launch_command(cfg), expected_cfg["launch"])

    def test_v2_roles_codex_model_injection_position_by_mode(self):
        path = self._write_temp_config(
            """
            agents:
              planner:
                cli: codex
                model: o3-planner
              architect:
                cli: codex
                model: o3-architect
              implementer:
                cli: codex
                model: o3-implementer
              reviewer:
                cli: codex
                model: o3-reviewer
              quality_gate:
                cli: codex
                model: o3-quality-gate
            """
        )
        expected = {
            "planner": {"mode": "interactive", "model": "o3-planner"},
            "architect": {"mode": "interactive", "model": "o3-architect"},
            "implementer": {"mode": "batch_stdin", "model": "o3-implementer"},
            "reviewer": {"mode": "batch_stdin", "model": "o3-reviewer"},
            "quality_gate": {"mode": "batch_stdin", "model": "o3-quality-gate"},
        }

        for role, expected_cfg in expected.items():
            with self.subTest(role=role):
                cfg = load_agent_config(path, role)
                launch = build_launch_command(cfg)
                model_index = launch.index("--model")

                self.assertEqual(cfg.get("mode"), expected_cfg["mode"])
                self.assertEqual(launch[model_index + 1], expected_cfg["model"])

                if expected_cfg["mode"] == "interactive":
                    self.assertNotEqual(launch[-1], "-")
                    self.assertEqual(model_index, len(launch) - 2)
                else:
                    self.assertEqual(launch[-1], "-")
                    self.assertEqual(model_index, len(launch) - 3)

    def test_v2_reviewer_does_not_fallback_to_worker(self):
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
            """
        )
        reviewer_cfg = load_agent_config(path, "reviewer")
        worker_cfg = load_agent_config(path, "worker")

        self.assertEqual(reviewer_cfg.get("cli"), "claude")
        self.assertEqual(reviewer_cfg.get("mode"), "batch_stdin")
        self.assertEqual(reviewer_cfg.get("command"), "claude --dangerously-skip-permissions -p")
        self.assertEqual(worker_cfg.get("cli"), "codex")
        self.assertNotEqual(reviewer_cfg.get("command"), worker_cfg.get("command"))

    def test_v2_defaults_unregistered_role_fallback_chain(self):
        path = self._write_temp_config(
            """
            agents:
              unknown_role:
                initial_message: "hello"
            """
        )
        review_cfg = load_agent_config(path, "review")
        unknown_cfg = load_agent_config(path, "unknown_role_2")

        self.assertEqual(review_cfg.get("cli"), "codex")
        self.assertIn("codex", review_cfg.get("command", ""))
        self.assertEqual(unknown_cfg.get("cli"), "claude")
        self.assertIn("claude", unknown_cfg.get("command", ""))

    def test_worker_count(self):
        path_with_count = self._write_temp_config(
            """
            workers:
              count: 7
              codex_count: 5
            """
        )
        self.assertEqual(get_worker_count(path_with_count), 7)

        path_with_legacy = self._write_temp_config(
            """
            workers:
              codex_count: 5
            """
        )
        self.assertEqual(get_worker_count(path_with_legacy), 5)

        path_default = self._write_temp_config(
            """
            codex:
              model: high
            """
        )
        self.assertEqual(get_worker_count(path_default), 3)

    def test_invalid_cli_fallback(self):
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: unknown_cli
              worker:
                cli: unknown_cli
            """
        )
        oyabun_cfg = load_agent_config(path, "oyabun")
        worker_cfg = load_agent_config(path, "worker")

        self.assertEqual(oyabun_cfg.get("cli"), "claude")
        self.assertIn("claude", oyabun_cfg.get("command", ""))
        self.assertEqual(worker_cfg.get("cli"), "codex")
        self.assertIn("codex", worker_cfg.get("command", ""))
        self.assertEqual(worker_cfg.get("mode"), "batch_stdin")

    def test_invalid_worker_count_values(self):
        path_invalid_count = self._write_temp_config(
            """
            workers:
              count: "abc"
              codex_count: 5
            """
        )
        self.assertEqual(get_worker_count(path_invalid_count), 3)

        path_invalid_codex_count = self._write_temp_config(
            """
            workers:
              codex_count: true
            """
        )
        self.assertEqual(get_worker_count(path_invalid_codex_count), 3)

    def test_invalid_agents_section_type_fallback(self):
        path = self._write_temp_config(
            """
            agents: "invalid"
            """
        )
        oyabun_cfg = load_agent_config(path, "oyabun")
        worker_cfg = load_agent_config(path, "worker")

        self.assertIn("claude", oyabun_cfg.get("command", ""))
        self.assertIn("codex", worker_cfg.get("command", ""))

    def test_invalid_workers_section_type(self):
        path = self._write_temp_config(
            """
            workers: "invalid"
            """
        )
        self.assertEqual(get_worker_count(path), 3)

    def test_template_expansion(self):
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
            """
        )
        cfg = load_agent_config(path, "worker")

        cmd = build_launch_command(cfg, sandbox="workspace-write")
        cmd_str = " ".join(cmd)
        self.assertIn("workspace-write", cmd_str)
        self.assertNotIn("{sandbox}", cmd_str)

        msg = build_initial_message(cfg, prompt_path="/tmp/test.md", role="oyabun")
        self.assertIn("/tmp/test.md", msg)
        self.assertIn("oyabun", msg)

    def test_custom_cli(self):
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: custom
                command: "my-cli --auto"
                mode: interactive
                initial_message: "Hello {role}"
            """
        )
        cfg = load_agent_config(path, "oyabun")

        self.assertEqual(cfg.get("command"), "my-cli --auto")
        self.assertEqual(cfg.get("mode"), "interactive")
        self.assertEqual(build_initial_message(cfg, role="oyabun"), "Hello oyabun")

    def test_get_cli_binary(self):
        self.assertEqual(
            get_cli_binary({"command": "claude --dangerously-skip-permissions"}),
            "claude",
        )
        self.assertEqual(
            get_cli_binary({"command": "codex exec --sandbox workspace-write -"}),
            "codex",
        )
        self.assertEqual(get_cli_binary({"command": "my-cli --auto"}), "my-cli")

    def test_copilot_preset_interactive(self):
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: copilot
            """
        )
        cfg = load_agent_config(path, "oyabun")

        self.assertEqual(cfg.get("command"), "copilot --autopilot")
        self.assertEqual(cfg.get("mode"), "interactive")

    def test_copilot_preset_batch_worker(self):
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: copilot
            """
        )
        cfg = load_agent_config(path, "worker")

        self.assertEqual(cfg.get("command"), "copilot")
        self.assertEqual(build_launch_command(cfg), ["copilot"])

    def test_get_cli_binary_copilot(self):
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: copilot
            """
        )
        cfg = load_agent_config(path, "oyabun")

        self.assertEqual(get_cli_binary(cfg), "copilot")

    def test_codex_fallback(self):
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
            codex:
              sandbox: workspace-write
              model: high
            """
        )
        worker_cfg = load_agent_config(path, "worker")
        self.assertEqual(worker_cfg.get("sandbox"), "workspace-write")

    def test_oyabun_codex_returns_interactive_command(self):
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: codex
            """
        )
        oyabun_cfg = load_agent_config(path, "oyabun")

        self.assertEqual(oyabun_cfg.get("mode"), "interactive")
        self.assertEqual(oyabun_cfg.get("command"), "codex --dangerously-bypass-approvals-and-sandbox")
        self.assertEqual(build_launch_command(oyabun_cfg), ["codex", "--dangerously-bypass-approvals-and-sandbox"])

    def test_worker_codex_returns_batch_command(self):
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
            """
        )
        worker_cfg = load_agent_config(path, "worker")

        self.assertEqual(worker_cfg.get("mode"), "batch_stdin")
        self.assertEqual(worker_cfg.get("command"), "codex exec --sandbox {sandbox} -")
        self.assertEqual(
            build_launch_command(worker_cfg),
            ["codex", "exec", "--sandbox", "workspace-write", "-"],
        )

    def test_oyabun_codex_sandbox_resolved(self):
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: codex
            """
        )
        oyabun_cfg = load_agent_config(path, "oyabun")

        cmd = build_launch_command(oyabun_cfg)
        self.assertEqual(cmd, ["codex", "--dangerously-bypass-approvals-and-sandbox"])

    def test_waka_codex_sandbox_resolved(self):
        path = self._write_temp_config(
            """
            agents:
              waka:
                cli: codex
            """
        )
        waka_cfg = load_agent_config(path, "waka")

        cmd = build_launch_command(waka_cfg)
        self.assertEqual(cmd, ["codex", "--dangerously-bypass-approvals-and-sandbox"])

    def test_lightweight_parser_edge_cases(self):
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: "claude"
              waka:
                cli: 'gemini'
              worker:
                cli: claude  # main agent
                web_search: false
                enabled: true
              plan:
                cli: ""
              plan_review:
                cli: custom
                command: ""
            """
        )

        oyabun_cfg = load_agent_config(path, "oyabun")
        waka_cfg = load_agent_config(path, "waka")
        worker_cfg = load_agent_config(path, "worker")
        plan_cfg = load_agent_config(path, "plan")
        plan_review_cfg = load_agent_config(path, "plan_review")

        self.assertIn("claude", oyabun_cfg.get("command", ""))
        self.assertIn("gemini", waka_cfg.get("command", ""))
        self.assertIn("claude", worker_cfg.get("command", ""))
        self.assertIs(worker_cfg.get("web_search"), False)
        self.assertIn("claude", plan_cfg.get("command", ""))
        self.assertIn("codex", plan_review_cfg.get("command", ""))

    def test_invalid_indentation_fallback(self):
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: gemini
               bad_indent: value
              worker:
                cli: codex
            """
        )
        oyabun_cfg = load_agent_config(path, "oyabun")
        worker_cfg = load_agent_config(path, "worker")

        self.assertIn("gemini", oyabun_cfg.get("command", ""))
        self.assertIn("codex", worker_cfg.get("command", ""))

    def test_stdin_pipe_command(self):
        codex_path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
            """
        )
        codex_cfg = load_agent_config(codex_path, "worker")
        codex_cmd = build_launch_command(codex_cfg, sandbox="workspace-write")
        self.assertIsInstance(codex_cmd, list)
        self.assertIn("codex", codex_cmd)
        self.assertIn("exec", codex_cmd)
        self.assertTrue(all(isinstance(part, str) for part in codex_cmd))

        claude_path = self._write_temp_config(
            """
            agents:
              worker:
                cli: claude
            """
        )
        claude_cfg = load_agent_config(claude_path, "worker")
        claude_cmd = build_launch_command(claude_cfg)
        self.assertIsInstance(claude_cmd, list)
        self.assertTrue(all(isinstance(part, str) for part in claude_cmd))
        self.assertIn("-p", claude_cmd)

    def test_is_missing_empty_dict(self):
        self.assertTrue(_is_missing({}))

    def test_is_missing_empty_list(self):
        self.assertTrue(_is_missing([]))

    def test_is_missing_non_empty_dict(self):
        self.assertFalse(_is_missing({"k": 1}))

    def test_is_missing_non_empty_list(self):
        self.assertFalse(_is_missing([1]))

    def test_is_missing_non_empty_tuple(self):
        self.assertFalse(_is_missing((1,)))

    def test_is_missing_non_empty_set(self):
        self.assertFalse(_is_missing({1}))

    def test_is_missing_empty_tuple(self):
        self.assertTrue(_is_missing(()))

    def test_is_missing_empty_set(self):
        self.assertTrue(_is_missing(set()))

    def test_worker_sandbox_empty_value_falls_back(self):
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
                sandbox:
            codex:
              sandbox: workspace-write
            """
        )
        cfg = load_agent_config(path, "worker")
        self.assertEqual(cfg.get("sandbox"), "workspace-write")
        self.assertEqual(
            build_launch_command(cfg),
            ["codex", "exec", "--sandbox", "workspace-write", "-"],
        )


    def test_review_role_fallback_to_worker(self):
        """review 未設定時は worker の設定にフォールバック"""
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
            """
        )
        review_cfg = load_agent_config(path, "review")
        worker_cfg = load_agent_config(path, "worker")

        self.assertEqual(review_cfg.get("cli"), worker_cfg.get("cli"))
        self.assertEqual(review_cfg.get("command"), worker_cfg.get("command"))
        self.assertEqual(review_cfg.get("mode"), "batch_stdin")

    def test_review_role_explicit(self):
        """review 明示指定時に正しい CLI を返す"""
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
              review:
                cli: claude
            """
        )
        review_cfg = load_agent_config(path, "review")
        worker_cfg = load_agent_config(path, "worker")
        review_cmd = build_launch_command(review_cfg)

        self.assertIn("claude", review_cfg.get("command", ""))
        self.assertIn("-p", review_cmd)
        self.assertIn("codex", worker_cfg.get("command", ""))
        self.assertNotEqual(review_cfg.get("cli"), worker_cfg.get("cli"))

    def test_review_role_batch_mode(self):
        """review は batch_stdin モード"""
        path = self._write_temp_config(
            """
            agents:
              review:
                cli: claude
            """
        )
        cfg = load_agent_config(path, "review")
        self.assertEqual(cfg.get("mode"), "batch_stdin")

    def test_review_role_inherits_worker_defaults(self):
        """review が worker defaults (sandbox/model 等) を継承する"""
        path = self._write_temp_config(
            """
            agents:
              review:
                cli: claude
            codex:
              sandbox: workspace-write
              model: high
            """
        )
        cfg = load_agent_config(path, "review")
        self.assertEqual(cfg.get("sandbox"), "workspace-write")
        self.assertEqual(cfg.get("model"), "high")

    def test_model_injection_codex_worker(self):
        """codex worker では --model が stdin マーカー直前に挿入される。"""
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
                model: o3
            """
        )
        cfg = load_agent_config(path, "worker")
        self.assertEqual(
            build_launch_command(cfg),
            ["codex", "exec", "--sandbox", "workspace-write", "--model", "o3", "-"],
        )

    def test_model_injection_claude_oyabun(self):
        """claude oyabun では --model が末尾に追加される。"""
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: claude
                model: opus
            """
        )
        cfg = load_agent_config(path, "oyabun")
        self.assertEqual(
            build_launch_command(cfg),
            ["claude", "--dangerously-skip-permissions", "--model", "opus"],
        )

    def test_model_default_no_injection(self):
        """model=default は注入されない。"""
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
            codex:
              model: default
            """
        )
        cfg = load_agent_config(path, "worker")
        self.assertEqual(
            build_launch_command(cfg),
            ["codex", "exec", "--sandbox", "workspace-write", "-"],
        )

    def test_model_empty_no_injection(self):
        """model 未設定時は注入されない。"""
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: claude
            """
        )
        cfg = load_agent_config(path, "oyabun")
        self.assertEqual(
            build_launch_command(cfg),
            ["claude", "--dangerously-skip-permissions"],
        )

    def test_model_injection_gemini(self):
        """gemini でも --model が末尾に追加される。"""
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: gemini
                model: gemini-2.0-flash
            """
        )
        cfg = load_agent_config(path, "oyabun")
        self.assertEqual(
            build_launch_command(cfg),
            ["gemini", "--yolo", "--model", "gemini-2.0-flash"],
        )

    def test_model_kwarg_override(self):
        """kwargs の model は agent_cfg の model より優先される。"""
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: codex
                model: o3
            """
        )
        cfg = load_agent_config(path, "worker")
        self.assertEqual(
            build_launch_command(cfg, model="o4-mini"),
            ["codex", "exec", "--sandbox", "workspace-write", "--model", "o4-mini", "-"],
        )

    def test_model_injection_review_role(self):
        """review ロールの model 指定も注入対象となる。"""
        path = self._write_temp_config(
            """
            agents:
              review:
                cli: claude
                model: sonnet
            codex:
              sandbox: workspace-write
              model: default
            """
        )
        cfg = load_agent_config(path, "review")
        self.assertEqual(
            build_launch_command(cfg),
            ["claude", "--dangerously-skip-permissions", "-p", "--model", "sonnet"],
        )

    def test_model_injection_custom_cli(self):
        """custom CLI でも stdin マーカー直前に --model を挿入する。"""
        path = self._write_temp_config(
            """
            agents:
              worker:
                cli: custom
                command: "my-tool run -"
                mode: batch_stdin
                model: o3
            """
        )
        cfg = load_agent_config(path, "worker")
        self.assertEqual(
            build_launch_command(cfg),
            ["my-tool", "run", "--model", "o3", "-"],
        )

    def test_model_injection_copilot(self):
        """copilot でも --model が末尾に追加される。"""
        path = self._write_temp_config(
            """
            agents:
              oyabun:
                cli: copilot
                model: gpt-4o
            """
        )
        cfg = load_agent_config(path, "oyabun")
        self.assertEqual(
            build_launch_command(cfg),
            ["copilot", "--autopilot", "--model", "gpt-4o"],
        )


if __name__ == "__main__":
    unittest.main()
