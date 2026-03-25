#!/bin/bash
set -euo pipefail

ORCH_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
repo_root="."
worker_id=""
session_id=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo)
      repo_root="$2"
      shift 2
      ;;
    --worker)
      worker_id="$2"
      shift 2
      ;;
    --session)
      session_id="$2"
      shift 2
      ;;
    *)
      echo "Unknown arg: $1" >&2
      exit 1
      ;;
  esac
done

if [ -z "$worker_id" ]; then
  echo "Missing --worker" >&2
  exit 1
fi

repo_root="$(cd "$repo_root" && pwd)"
session_id="$(echo "$session_id" | sed 's/[^A-Za-z0-9_-]/_/g')"
session_suffix=""
if [ -n "$session_id" ]; then
  session_suffix="_${session_id}"
fi
# queue_dir を work_dir ベースで構築（フォールバック: repo_root）
_panes_file="$repo_root/.yamibaito/panes${session_suffix}.json"
_work_dir="$repo_root"
if [ -f "$_panes_file" ]; then
  _resolved="$(_PANES_FILE="$_panes_file" _REPO_ROOT="$repo_root" python3 - <<'PY'
import json, os

panes_file = os.environ["_PANES_FILE"]
repo_root = os.environ["_REPO_ROOT"]

try:
    with open(panes_file, "r") as f:
        d = json.load(f)
    wd = d.get("work_dir", "")
    if wd and os.path.isdir(wd):
        print(wd)
    else:
        print(repo_root)
except Exception:
    print(repo_root)
PY
)"
  _work_dir="$_resolved"
fi
queue_dir="$_work_dir/.yamibaito/queue${session_suffix}"
if [ ! -d "$queue_dir" ]; then
  queue_dir="$repo_root/.yamibaito/queue${session_suffix}"
fi
task_file="$queue_dir/tasks/${worker_id}.yaml"

if [ ! -f "$task_file" ]; then
  echo "Missing task file: $task_file" >&2
  exit 1
fi

REPO_ROOT="$repo_root" TASK_FILE="$task_file" ORCH_ROOT="$ORCH_ROOT" PANES_SUFFIX="$session_suffix" SESSION_ID="$session_id" YB_QUEUE_DIR="$queue_dir" python3 - <<'PY'
import os, sys, subprocess, re, time
import json as json_mod
import yaml as yaml_mod

# Add scripts/lib to path for agent_config
_orch_root = os.environ.get("ORCH_ROOT", "")
if _orch_root:
    sys.path.insert(0, os.path.join(_orch_root, "scripts", "lib"))
else:
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))
from agent_config import load_agent_config, build_launch_command, _parse_lightweight_yaml

repo_root = os.environ["REPO_ROOT"]
task_file = os.environ["TASK_FILE"]
panes_suffix = os.environ.get("PANES_SUFFIX", "")
session_id = os.environ.get("SESSION_ID", "")
queue_dir = os.environ.get("YB_QUEUE_DIR", "")

with open(task_file, "r", encoding="utf-8") as f:
    content = f.read()

# Extract sandbox mode from task YAML (default: workspace-write)
sandbox_match = re.search(r'^\s*sandbox:\s*(\S+)', content, re.MULTILINE)
sandbox = sandbox_match.group(1).strip('"\'') if sandbox_match else "workspace-write"

# Extract phase from task YAML (default: implement)
phase_match = re.search(r'^\s*phase:\s*(\S+)', content, re.MULTILINE)
phase = phase_match.group(1).strip('"\'').lower() if phase_match else "implement"

config_path_env = os.environ.get("YB_CONFIG_PATH", "").strip()
if config_path_env:
    if os.path.isabs(config_path_env):
        config_path = config_path_env
    else:
        config_path = os.path.join(repo_root, config_path_env)
else:
    config_path = os.path.join(repo_root, ".yamibaito", "config.yaml")
config_data = _parse_lightweight_yaml(config_path)
orchestrator_cfg = config_data.get("orchestrator")
orchestrator_mode = ""
if isinstance(orchestrator_cfg, dict):
    raw_mode = orchestrator_cfg.get("mode")
    if raw_mode is not None:
        orchestrator_mode = str(raw_mode).strip().lower()

# Read work_dir from panes.json
panes_path = os.path.join(repo_root, ".yamibaito", f"panes{panes_suffix}.json")
work_dir = repo_root  # default
panes_data = {}
is_v2_mode = orchestrator_mode == "v2"
if os.path.exists(panes_path):
    try:
        with open(panes_path, "r", encoding="utf-8") as f:
            panes_data = json_mod.load(f)
        if isinstance(panes_data, dict):
            work_dir = panes_data.get("work_dir", repo_root)
        else:
            panes_data = {}
    except (json_mod.JSONDecodeError, OSError):
        pass
if not isinstance(work_dir, str) or not work_dir or not os.path.isdir(work_dir):
    work_dir = repo_root

if is_v2_mode:
    phase_to_role = {
        "implement": "implementer",
        "review": "reviewer",
        "quality_gate": "quality_gate",
        "quality-gate": "quality_gate",
    }
    role = phase_to_role.get(phase, "worker")
else:
    role = "review" if phase == "review" else "worker"
agent_cfg = load_agent_config(config_path, role)
cmd = build_launch_command(agent_cfg, sandbox=sandbox)
proc = subprocess.Popen(
    cmd,
    stdin=subprocess.PIPE,
    stdout=sys.stdout,
    stderr=sys.stderr,
    cwd=work_dir,
    text=True,
)
proc.communicate(content)
exit_code = proc.returncode

if is_v2_mode:
    def _clean_yaml_value(val):
        if val is None:
            return None
        cleaned = val.strip().strip("'\"")
        if cleaned.lower() in ("null", "~", ""):
            return None
        return cleaned

    with open(task_file, "r", encoding="utf-8") as f:
        task_data = yaml_mod.safe_load(f)
    task_block = task_data.get("task", {}) if isinstance(task_data, dict) else {}
    signal_task_id = str(task_block.get("task_id", ""))
    signal_phase = str(task_block.get("phase", "")).lower()
    signal_worker_id = str(task_block.get("assigned_to", ""))
    fallback_worker_id = os.path.splitext(os.path.basename(task_file))[0]

    if signal_phase == "implement":
        if exit_code == 0:
            signal = {
                "mission": "completed",
                "ts_ms": int(time.time() * 1000),
                "task_id": signal_task_id,
                "role": "implementer",
                "status": "done",
            }
            if signal_worker_id:
                signal["worker_id"] = signal_worker_id
            else:
                if fallback_worker_id:
                    signal["worker_id"] = fallback_worker_id
        else:
            signal = {
                "mission": "error",
                "ts_ms": int(time.time() * 1000),
                "task_id": signal_task_id,
                "role": "implementer",
                "status": "needs_architect",
                "reason": f"process exited with code {exit_code}",
            }
        print(json_mod.dumps(signal), flush=True)
    elif signal_phase == "review":
        agent_recommendation = "approve"
        if exit_code == 0 and signal_worker_id and queue_dir:
            report_path = os.path.join(
                queue_dir, "reports", f"{signal_worker_id}_report.yaml"
            )
            if os.path.isfile(report_path):
                try:
                    with open(report_path, "r", encoding="utf-8") as rf:
                        report_content = rf.read()
                    rec_match = re.search(
                        r'^\s*(?:recommendation|review_result):\s*["\']?(approve|rework)["\']?',
                        report_content, re.MULTILINE
                    )
                    if rec_match:
                        agent_recommendation = rec_match.group(1)
                except Exception:
                    pass
        findings_list = []
        signal = {
            "mission": "completed",
            "ts_ms": int(time.time() * 1000),
            "task_id": signal_task_id,
            "role": "reviewer",
            "status": "done",
            "findings": findings_list,
            "recommendation": agent_recommendation,
        }
        print(json_mod.dumps(signal), flush=True)
    elif signal_phase in ("quality_gate", "quality-gate"):
        agent_result = None
        agent_reason = ""
        if exit_code == 0:
            # report YAML から実際の判定を読む
            report_path = None
            if signal_worker_id and queue_dir:
                report_path = os.path.join(
                    queue_dir, "reports", f"{signal_worker_id}_report.yaml"
                )
            if report_path and os.path.isfile(report_path):
                try:
                    with open(report_path, "r", encoding="utf-8") as rf:
                        report_content = rf.read()
                    # review_result を正規表現で抽出
                    result_match = re.search(
                        r'^\s*review_result:\s*["\']?(approve|rework)["\']?',
                        report_content, re.MULTILINE
                    )
                    if result_match:
                        agent_result = result_match.group(1)
                    # rework の場合 reason を抽出
                    if agent_result == "rework":
                        reason_match = re.search(
                            r'^\s*-\s+"(.+)"',
                            report_content[report_content.find("rework_instructions"):],
                            re.MULTILINE
                        ) if "rework_instructions" in report_content else None
                        if reason_match:
                            agent_reason = reason_match.group(1)
                        else:
                            agent_reason = "rework requested by quality gate"
                except Exception:
                    pass
            if agent_result is None:
                # 判定取得失敗 → fail-closed
                signal = {
                    "mission": "error",
                    "ts_ms": int(time.time() * 1000),
                    "task_id": signal_task_id,
                    "role": "quality-gate",
                    "status": "gate_blocked",
                    "reason": "quality gate result could not be determined from report",
                }
                print(json_mod.dumps(signal), flush=True)
            else:
                # 正常取得 → completed シグナル
                signal = {
                    "mission": "completed",
                    "ts_ms": int(time.time() * 1000),
                    "task_id": signal_task_id,
                    "role": "quality-gate",
                    "result": agent_result,
                    "reason": agent_reason,
                }
                print(json_mod.dumps(signal), flush=True)
        else:
            signal = {
                "mission": "error",
                "ts_ms": int(time.time() * 1000),
                "task_id": signal_task_id,
                "role": "quality-gate",
                "status": "gate_blocked",
                "reason": f"process exited with code {exit_code}",
            }
            print(json_mod.dumps(signal), flush=True)
else:
    try:
        with open(panes_path, "r", encoding="utf-8") as f:
            panes = json_mod.load(f)
        if isinstance(panes, dict):
            workers = panes.get("workers", {})
            if isinstance(workers, dict):
                session = panes.get("session")
                waka = panes.get("waka")
                if session and waka:
                    notify = "worker finished; please run: yb collect --repo " + repo_root
                    if session_id:
                        notify += " --session " + session_id
                    subprocess.run(["tmux", "send-keys", "-t", f"{session}:{waka}", notify], check=False)
                    subprocess.run(["tmux", "send-keys", "-t", f"{session}:{waka}", "Enter"], check=False)
    except FileNotFoundError:
        pass
    except json_mod.JSONDecodeError:
        pass

sys.exit(exit_code)
PY
