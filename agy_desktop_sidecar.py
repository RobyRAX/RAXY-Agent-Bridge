"""Read and revise existing Desktop handoffs created by an agentapi sidecar."""

import json
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from agy_desktop import folder_uri, same_folder
from bridge import state_root


APP_DATA = Path.home() / ".gemini" / "antigravity"
CONFIG_ROOT = Path.home() / ".gemini" / "config"
IDLE = "CASCADE_RUN_STATUS_IDLE"


def matching_workspace(workspaces, workspace):
    uri = folder_uri(workspace)
    return any(same_folder({"folderUri": actual}, uri) for actual in workspaces)


def summaries(query, parameters=()):
    database = APP_DATA / "conversation_summaries.db"
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
            connection.row_factory = sqlite3.Row
            return connection.execute(query, parameters).fetchall()
    except sqlite3.Error as exc:
        raise RuntimeError("Cannot read Antigravity Desktop's local conversation status") from exc


def conversation_status(conversation_id):
    rows = summaries(
        "SELECT project_id, workspace_uris, status, not_fully_idle, killed, step_count "
        "FROM conversation_summaries WHERE conversation_id = ?",
        (conversation_id,),
    )
    return rows[0] if rows else None


def last_response(conversation_id, after_step):
    transcript = APP_DATA / "brain" / conversation_id / ".system_generated" / "logs" / "transcript.jsonl"
    if not transcript.is_file():
        return ""
    response = ""
    with transcript.open(encoding="utf-8") as source:
        for line in source:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue  # Desktop may still be writing the final line.
            if (row.get("type") == "PLANNER_RESPONSE" and row.get("step_index", -1) >= after_step
                    and isinstance(row.get("content"), str) and row["content"]):
                response = row["content"]
    return response


def _write_file(path, data):
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_bytes(data)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def invoke(project_id, request):
    if sys.platform != "win32":
        raise RuntimeError("Antigravity Desktop sidecar handoff currently supports Windows")
    import msvcrt

    config_path = CONFIG_ROOT / "config.json"
    if not config_path.is_file():
        raise RuntimeError("Antigravity Desktop's sidecar configuration is missing. Open Antigravity Desktop.")
    root = state_root().parent
    root.mkdir(parents=True, exist_ok=True)
    with (root / "desktop-sidecar.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("Another Antigravity Desktop sidecar request is in progress") from exc
        return _invoke_sidecar(config_path, project_id, request)


def _invoke_sidecar(config_path, project_id, request):
    sidecar_id = f"raxy-handoff-{uuid.uuid4().hex}"
    folder = CONFIG_ROOT / "sidecars" / sidecar_id
    folder.mkdir(parents=True)
    manifest = folder / "sidecar.json"
    request_path = folder / "request.json"
    claim_path = folder / "claimed"
    result_path = folder / "result.json"
    original_config = config_path.read_bytes()
    entry = {"enabled": True, "projectId": project_id}
    configured = False
    try:
        _write_file(request_path, _json_bytes({**request, "project_id": project_id}))
        _write_file(manifest, _json_bytes({
            "command": sys.executable,
            "args": [str(Path(__file__).resolve()), str(folder)],
            "restart_policy": "never",
        }))
        config = json.loads(original_config)
        config.setdefault("sidecars", {})[sidecar_id] = entry
        if config_path.read_bytes() != original_config:
            raise RuntimeError("Antigravity Desktop settings changed while preparing the sidecar")
        written_config = _json_bytes(config)
        _write_file(config_path, written_config)
        configured = True
        deadline = time.monotonic() + 75
        while time.monotonic() < deadline:
            if result_path.is_file():
                return json.loads(result_path.read_text(encoding="utf-8"))
            time.sleep(0.25)
        if claim_path.exists():
            raise RuntimeError("Antigravity Desktop started the sidecar but did not confirm dispatch. "
                               "Check the Desktop conversation before retrying.")
        raise RuntimeError("Antigravity Desktop did not start the sidecar. Check that the app is running "
                           "and sidecars are available.")
    finally:
        manifest.unlink(missing_ok=True)
        if configured:
            current = config_path.read_bytes()
            if current == written_config:
                _write_file(config_path, original_config)
            else:
                config = json.loads(current)
                sidecars = config.get("sidecars", {})
                if sidecar_id in sidecars:
                    del sidecars[sidecar_id]
                    _write_file(config_path, _json_bytes(config))
        for path in (request_path, claim_path, result_path):
            path.unlink(missing_ok=True)
        folder.rmdir()


def _agentapi_command():
    helper = shutil.which("agentapi")
    if not helper:
        raise RuntimeError("Antigravity Desktop did not provide agentapi to its sidecar")
    path = Path(helper)
    if path.suffix.lower() not in (".bat", ".cmd"):
        return [helper]
    # Use the executable named by the generated wrapper so Windows never interprets prompt text as shell syntax.
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for line in lines:
        executable, separator, arguments = line.strip().rpartition(" agentapi ")
        if separator and arguments == "%*" and executable.startswith('"') and executable.endswith('"'):
            target = Path(executable[1:-1])
            if target.is_absolute() and target.name.lower() == "language_server.exe" and target.is_file():
                return [str(target), "agentapi"]
    raise RuntimeError("Antigravity Desktop's agentapi wrapper has an unsupported format")


def _call_agentapi(*args):
    command = _agentapi_command()
    result = subprocess.run(
        command + list(args), capture_output=True, encoding="utf-8", errors="replace", timeout=10
    )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Antigravity Desktop agentapi {args[0]} returned invalid JSON") from exc
    if result.returncode or payload.get("error") or not isinstance(payload.get("response"), dict):
        raise RuntimeError(f"Antigravity Desktop agentapi {args[0]} failed")
    return payload["response"]


def _verify_workspace(conversation_id, request):
    response = _call_agentapi("get-conversation-metadata", conversation_id)
    metadata = response.get("conversationMetadata", {}).get("metadata", {})
    if (metadata.get("projectId") != request["project_id"]
            or not matching_workspace(metadata.get("workspaceUris", []), request["workspace"])):
        raise RuntimeError("Antigravity Desktop conversation does not match the requested project and checkout")


def _work(folder):
    request_path = folder / "request.json"
    with (folder / "claimed").open("x"):
        request = json.loads(request_path.read_text(encoding="utf-8"))
    conversation_id = request["conversation_id"]
    result = {}
    try:
        if request.get("action") != "revise":
            raise RuntimeError("The sidecar can only revise an existing Desktop handoff")
        _verify_workspace(conversation_id, request)
        _call_agentapi("send-message", "--", conversation_id, request["prompt"])
        result["conversation_id"] = conversation_id
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        result["error"] = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else type(exc).__name__
    _write_file(folder / "result.json", _json_bytes(result))


if __name__ == "__main__":
    _work(Path(sys.argv[1]))
