"""Regression checks for the Blender E2E workflow."""

from __future__ import annotations

import pathlib
import re

import pytest
import yaml

ROOT = pathlib.Path(__file__).parent.parent
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
E2E_WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
SCRIPTS_DIR = ROOT / ".github" / "scripts"
RUN_BLENDER_E2E = SCRIPTS_DIR / "run_blender_e2e.py"
RUN_DOCKER_E2E = SCRIPTS_DIR / "run_docker_blender_e2e.sh"
START_MCP_SERVER = SCRIPTS_DIR / "start_mcp_server.py"


def _e2e_matrix_entries(jobs):
    entries = []
    for job in jobs.values():
        include = job.get("strategy", {}).get("matrix", {}).get("include", [])
        if include and all("blender-version" in row and "os" in row for row in include):
            os_value = "macos" if job["runs-on"] == "macos-latest" else job.get("os", "unknown")
            entries.extend({"os": os_value, **row} for row in include)
    return entries


def test_supported_matrix_uses_official_verified_archives_on_all_platforms():
    entries = _e2e_matrix_entries(yaml.safe_load(E2E_WORKFLOW.read_text(encoding="utf-8"))["jobs"])
    for version, python in (("4.5.13", "3.11"), ("5.2.1", "3.13")):
        rows = [row for row in entries if row["blender-version"] == version]
        assert {row["os"] for row in rows} == {"windows", "macos", "linux"}
        for row in rows:
            assert row["blender-python"] == python
            assert row["blender-url"].startswith("https://download.blender.org/release/")
            assert re.fullmatch(r"[0-9a-f]{64}", row["blender-sha256"])


def test_python_runtime_donor_matches_blender_and_archive_hash_is_checked():
    steps = yaml.safe_load(E2E_WORKFLOW.read_text(encoding="utf-8"))["jobs"]["e2e"]["steps"]
    donor = next(step for step in steps if step.get("name") == "Setup Python for Windows runtime DLLs")
    assert donor["with"]["python-version"] == "${{ matrix.blender-python }}"
    for platform in ("Windows", "macOS", "Linux"):
        step = next(step for step in steps if step.get("name") == "Download Blender ({})".format(platform))
        assert "matrix.blender-sha256" in step["run"]
    verify = next(step for step in steps if step.get("name") == "Verify Blender Python")
    assert "matrix.blender-python" in verify["run"]
    assert "matrix.blender-version" in verify["run"]


def test_unit_matrix_covers_latest_blender_python():
    jobs = yaml.safe_load(CI_WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    assert "3.13" in jobs["test"]["strategy"]["matrix"]["python-version"]


GATE_CONDITION = "github.event_name != 'pull_request' || contains(github.event.pull_request.labels.*.name, 'ci:macos')"


def _unit_matrix_combinations(jobs):
    """Expand declarative `os` x `python-version` matrices with their excludes."""
    combinations = set()
    for job in jobs.values():
        matrix = job.get("strategy", {}).get("matrix", {})
        if "python-version" not in matrix:
            continue
        exclude = matrix.get("exclude", [])
        os_values = matrix.get("os", ["macos-latest"] if job["runs-on"] == "macos-latest" else [])
        for os_value in os_values:
            for version in matrix["python-version"]:
                if any(
                    (row.get("os") in (None, os_value)) and (row.get("python-version") in (None, version))
                    for row in exclude
                ):
                    continue
                combinations.add((os_value, version))
    return combinations


def _scheduled(condition, event, has_label):
    """Evaluate the GitHub Actions job-level `if` for the supported scenarios."""
    assert "matrix." not in condition
    normalized = " ".join(condition.split())
    assert normalized == GATE_CONDITION, normalized
    return event != "pull_request" or has_label


@pytest.mark.parametrize(
    ("event", "has_label", "expected_macos"),
    [
        ("push", False, True),
        ("workflow_dispatch", False, True),
        ("pull_request", False, False),
        ("pull_request", True, True),
    ],
)
def test_macos_jobs_are_opt_in_on_pull_requests(event, has_label, expected_macos):
    ci_jobs = yaml.safe_load(CI_WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    e2e_jobs = yaml.safe_load(E2E_WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    ci_test = ci_jobs["test"]
    ci_macos = ci_jobs["test-macos"]
    e2e = e2e_jobs["e2e"]
    e2e_macos = e2e_jobs["e2e-macos"]

    # Non-macOS jobs keep an unconditional schedule (no `if`), so unlabeled
    # pull requests still run Linux and Windows coverage.
    assert "if" not in ci_test and "if" not in e2e
    assert "macos-latest" not in ci_test["strategy"]["matrix"]["os"]
    assert {row["os"] for row in e2e["strategy"]["matrix"]["include"]} == {"windows", "linux"}
    assert ci_test["runs-on"] == "${{ matrix.os }}"

    for macos_job in (ci_macos, e2e_macos):
        assert macos_job["runs-on"] == "macos-latest"
        assert _scheduled(macos_job["if"], event, has_label) is expected_macos

    # Splitting macOS out must preserve the exact original unit-test coverage:
    # 3.10 runs only on Linux; 3.11-3.13 run on all three platforms.
    assert _unit_matrix_combinations(ci_jobs) == {
        ("ubuntu-latest", "3.10"),
        ("ubuntu-latest", "3.11"),
        ("ubuntu-latest", "3.12"),
        ("ubuntu-latest", "3.13"),
        ("windows-latest", "3.11"),
        ("windows-latest", "3.12"),
        ("windows-latest", "3.13"),
        ("macos-latest", "3.11"),
        ("macos-latest", "3.12"),
        ("macos-latest", "3.13"),
    }
    assert set(ci_test["strategy"]["matrix"]["os"]) == {"ubuntu-latest", "windows-latest"}
    assert set(ci_macos["strategy"]["matrix"]["python-version"]) == {"3.11", "3.12", "3.13"}
    assert ci_macos["needs"] == "test-precondition"
    assert e2e_macos["needs"] == "e2e-precondition"

    assert {(row["os"], row["blender-version"]) for row in _e2e_matrix_entries(e2e_jobs)} == {
        ("windows", "4.5.13"),
        ("windows", "5.2.1"),
        ("linux", "4.5.13"),
        ("linux", "5.2.1"),
        ("macos", "4.5.13"),
        ("macos", "5.2.1"),
    }

    # The shared E2E steps are anchored onto both split jobs, so `matrix.os`
    # is defined for every job that evaluates those steps.
    e2e_steps = yaml.safe_load(E2E_WORKFLOW.read_text(encoding="utf-8"))["jobs"]["e2e"]["steps"]
    assert e2e_steps == e2e_macos["steps"]


def test_workflows_subscribe_to_ci_macos_label_additions():
    for workflow in (CI_WORKFLOW, E2E_WORKFLOW):
        on = yaml.safe_load(workflow.read_text(encoding="utf-8"))[True]
        assert on["pull_request"]["types"] == ["opened", "synchronize", "reopened", "labeled"]


def test_multi_instance_smoke_requires_second_listener():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")
    assert "skipping multi-instance test" not in text
    assert 'kill -0 "$SERVER2_PID"' in text
    assert "trap " in text


def test_mcporter_calls_use_registered_tool_names():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")

    stale_prefixed_calls = re.findall(r"blender-ci\.blender_[a-z_]+__[a-z_]+", text)
    assert stale_prefixed_calls == []


def test_mcporter_call_wrapper_fails_unknown_tools():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")

    assert "call_tool() {" in text
    assert "set +e" in text
    assert "set -e" in text
    assert '"code": "ACTION_NOT_FOUND"' in text
    assert "Unknown tool" in text


def test_workflow_server_uses_blender_inprocess_dispatcher():
    workflow = E2E_WORKFLOW.read_text(encoding="utf-8")
    text = START_MCP_SERVER.read_text(encoding="utf-8")

    assert ".github/scripts/start_mcp_server.py" in workflow
    assert "from dcc_mcp_blender.host import BlenderCallableDispatcher, BlenderHost" in text
    assert "dispatcher = BlenderCallableDispatcher()" in text
    assert "dcc_mcp_blender.start_server(dispatcher=dispatcher)" in text
    assert "host.run_headless(stop_event=stop_event)" in text
    assert "host.stop()" in text


def test_connectivity_checks_use_the_os_assigned_server_url():
    workflow = E2E_WORKFLOW.read_text(encoding="utf-8")
    launcher = START_MCP_SERVER.read_text(encoding="utf-8")

    assert 'Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "mcp_server_url"' in launcher
    assert "url_file.write_text(server.mcp_url" in launcher
    assert 'MCP_SERVER_URL="$(<"$MCP_URL_FILE")"' in workflow
    assert "url = os.environ['MCP_SERVER_URL']" in workflow
    assert '--http-url "$MCP_SERVER_URL"' in workflow
    assert "http://127.0.0.1:8765/mcp" not in workflow


def test_execute_python_smoke_call_avoids_shell_key_value_assignment():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")

    execute_python_calls = re.findall(r"call_tool execute_python \\\s*\n\s*\"code:([^\"]+)\"", text)
    assert execute_python_calls
    assert all(" = " not in code for code in execute_python_calls)


def test_geometry_export_verification_reads_paths_from_environment():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")

    assert "export GEOM_BLEND GEOM_FBX GEOM_OBJ" in text
    assert "path = os.environ[key]" in text
    assert "('$GEOM_BLEND', '$GEOM_FBX', '$GEOM_OBJ')" not in text


def test_e2e_workflow_smokes_nodes_and_physics_tools():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")

    for tool_name in (
        "list_material_nodes",
        "set_principled_input",
        "add_geometry_nodes_modifier",
        "list_geometry_nodes_modifiers",
        "add_rigid_body",
        "set_rigid_body_properties",
        "remove_rigid_body",
    ):
        assert f"call_tool {tool_name}" in text


def test_e2e_workflow_does_not_run_mock_unit_tests():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")

    assert "Run unit tests (system Python)" not in text
    assert 'pytest tests/ -v --tb=short -m "not e2e and not packaging"' not in text


def test_linux_e2e_runs_in_real_blender_docker_images():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")
    docker_script = RUN_DOCKER_E2E.read_text(encoding="utf-8")

    assert "e2e-linux-docker:" in text
    assert "Run E2E tests in Blender Docker image" in text
    assert ".github/scripts/run_docker_blender_e2e.sh" in text
    assert '"$BLENDER_BIN" --background --python "$workspace/.github/scripts/run_blender_e2e.py"' in docker_script

    images = re.findall(r'blender-image: "(linuxserver/blender:[^"]+)"', text)
    assert images == [
        "linuxserver/blender:5.2.1",
        "linuxserver/blender:5.1.2",
    ]


def test_e2e_workflow_uses_checked_in_ci_scripts():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")
    runner = RUN_BLENDER_E2E.read_text(encoding="utf-8")

    assert "Write Docker E2E runner" not in text
    assert "cat > /tmp/run_e2e.py" not in text
    assert "cat > /tmp/start_mcp_server.py" not in text
    assert "cat > /tmp/start_mcp_server2.py" not in text
    assert ".github/scripts/run_blender_e2e.py" in text
    assert ".github/scripts/start_mcp_server2.py" in text
    assert "pytest.main" in runner
    assert "os._exit(status)" in runner
    assert "sys.stdout.flush()" in runner
    assert "sys.stderr.flush()" in runner


def test_windows_e2e_targets_vs2026_runner_explicitly():
    text = E2E_WORKFLOW.read_text(encoding="utf-8")

    assert "runner: windows-2025-vs2026" in text
    assert "runner: windows-latest" not in text


def test_ci_has_an_explicit_install_lifecycle_round_trip():
    text = CI_WORKFLOW.read_text(encoding="utf-8")

    assert "lifecycle-smoke:" in text
    assert "Install lifecycle smoke" in text
    assert "tests/test_install_lifecycle.py" in text


def test_skill_lint_does_not_depend_on_a_mutable_unused_cli_download():
    text = CI_WORKFLOW.read_text(encoding="utf-8")

    assert "releases/latest" not in text
    assert "Install dcc-mcp-cli" not in text
    assert "python tools/lint_skills.py --warnings-as-errors" in text
