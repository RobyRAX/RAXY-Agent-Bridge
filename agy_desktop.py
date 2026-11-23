"""Experimental local RPC adapter for the installed Antigravity Desktop app.

The endpoint is an internal app interface and may change with app updates.
"""

import argparse
import json
import re
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlparse
from urllib.request import ProxyHandler, Request, build_opener


SERVICE = "exa.language_server_pb.LanguageServerService"
DAEMON_DIR = Path.home() / ".gemini" / "antigravity" / "daemon"
LOCAL_OPENER = build_opener(ProxyHandler({}))


def desktop_listeners():
    """Find loopback listeners owned by Antigravity's language server."""
    if sys.platform != "win32":
        raise RuntimeError("Automatic Antigravity Desktop discovery requires Windows; use --base-url")
    script = r"""
$antigravityProcessIds = @(Get-Process -Name language_server -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -like '*\antigravity\resources\bin\language_server.exe' } |
    ForEach-Object { $_.Id })
if ($antigravityProcessIds.Count -gt 0) {
    Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $antigravityProcessIds -contains $_.OwningProcess -and
            $_.LocalAddress -in @('127.0.0.1', '::1') } |
        ForEach-Object { '{0}|{1}|{2}' -f $_.LocalAddress, $_.LocalPort, $_.OwningProcess } |
        Select-Object -Unique
}
"""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Could not inspect Antigravity Desktop listeners") from exc
    if result.returncode:
        raise RuntimeError("Could not inspect Antigravity Desktop listeners")
    listeners = []
    for line in result.stdout.splitlines():
        address, _, socket = line.strip().partition("|")
        port, _, pid = socket.partition("|")
        if port.isdecimal() and pid.isdecimal() and address in ("127.0.0.1", "::1"):
            host = "[::1]" if address == "::1" else address
            listeners.append((f"http://{host}:{port}", int(pid)))
    return listeners


def daemon_token(base, pid):
    # Desktop records credentials for its local RPC listener in this discovery file.
    port = urlparse(base).port
    try:
        record = json.loads((DAEMON_DIR / f"hub_{port}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(record, dict) and record.get("pid") == pid and record.get("httpPort") == port:
        token = record.get("csrfToken")
        if isinstance(token, str) and token.strip():
            return token
    return None


class DesktopClient:
    def __init__(self, base=None):
        last_error = None
        if base is not None:
            base = base.rstrip("/")
            try:
                self._connect(base)
                return
            except RuntimeError as exc:
                if sys.platform != "win32":
                    raise
                last_error = exc
        for candidate, pid in desktop_listeners():
            if base is not None and candidate != base:
                continue
            try:
                token = daemon_token(candidate, pid)
                if token:
                    self.base, self.token = candidate, token
                else:
                    self._connect(candidate)
                projects = self.call("ListProjects", {}, timeout=3)
                if isinstance(projects, dict) and "projectIds" in projects:
                    return
            except (RuntimeError, OSError, URLError) as exc:
                last_error = exc
        raise RuntimeError("Antigravity Desktop local RPC service is unavailable. "
                           "Open Antigravity Desktop and try again.") from last_error

    def _connect(self, base):
        self.base = base.rstrip("/")
        try:
            with LOCAL_OPENER.open(self.base + "/", timeout=5) as response:
                html = response.read().decode("utf-8")
        except (OSError, URLError) as exc:
            raise RuntimeError("Antigravity Desktop local service is unavailable") from exc
        match = re.search(r'"csrfToken":"([^"]+)"', html)
        if not match:
            raise RuntimeError("Antigravity Desktop did not provide a CSRF token")
        self.token = match.group(1)

    def call(self, method, payload, timeout=30):
        request = Request(
            f"{self.base}/{SERVICE}/{method}",
            data=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json"},
            method="POST",
        )
        request.add_unredirected_header("x-codeium-csrf-token", self.token)
        try:
            with LOCAL_OPENER.open(request, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Antigravity {method} failed ({exc.code}): {detail}") from exc


def folder_uri(path):
    resolved = Path(path).resolve()
    if not resolved.is_dir():
        raise ValueError("Workspace directory does not exist")
    return "file:///" + quote(resolved.as_posix().replace(":", "%3A", 1), safe="/%")


def same_folder(resource, uri):
    value = resource.get("folderUri") or resource.get("gitFolder", {}).get("folderUri", "")
    return unquote(urlparse(value).path).casefold() == unquote(urlparse(uri).path).casefold()


def matching_projects(client, workspace, project_id=None):
    uri = folder_uri(workspace)
    ids = [project_id] if project_id else client.call("ListProjects", {}).get("projectIds", [])
    if not ids:
        return []
    projects = client.call("ReadProjects", {"ids": ids}).get("projects", [])
    return [
        project for project in projects
        if not project.get("sidecar")
        and any(same_folder(resource, uri)
                for resource in project.get("projectResources", {}).get("resources", []))
    ]


def find_project(client, workspace, project_id=None):
    matches = matching_projects(client, workspace, project_id)
    if not matches:
        if project_id:
            raise RuntimeError(f"No regular Desktop project with ID {project_id} matches {workspace}")
        raise RuntimeError(f"No existing Antigravity Desktop project matches {workspace}. "
                           "Open the exact checkout as a Project in Antigravity Desktop.")
    if len(matches) > 1:
        ids = ", ".join(project["id"] for project in matches)
        raise RuntimeError("More than one Antigravity Desktop project matches this checkout. "
                           f"Pass --project-id. Matching IDs: {ids}")
    return matches[0]


def ensure_project(client, workspace):
    matches = matching_projects(client, workspace)
    if matches:
        return matches[0], False
    uri = folder_uri(workspace)
    project = {
        "id": str(uuid.uuid4()),
        "name": Path(workspace).resolve().name,
        "projectResources": {"resources": [{"folderUri": uri}]},
        "isWorkspaceOnly": True,
    }
    client.call("CreateProject", {"project": project})
    stored = client.call("ReadProject", {"id": project["id"]}).get("project")
    if not stored or not any(same_folder(resource, uri) for resource in stored.get("projectResources", {}).get("resources", [])):
        raise RuntimeError("Created project could not be verified")
    return stored, True


def default_model(client):
    data = client.call("GetCascadeModelConfigData", {})
    model = data.get("defaultOverrideModelConfig", {}).get("modelOrAlias", {}).get("model")
    if not model:
        raise RuntimeError("Antigravity Desktop has no default plan model")
    return model


def open_chat(client, project_id, workspace, model):
    uri = folder_uri(workspace)
    conversation_id = str(uuid.uuid4())
    started = client.call("StartCascade", {
        "cascadeId": conversation_id,
        "source": 1,
        "projectEnvConfig": {"projectId": project_id},
        "workspaceUris": [uri],
        "requestedModel": model,
    })
    conversation_id = started.get("cascadeId")
    if not conversation_id:
        raise RuntimeError("Antigravity did not return a conversation ID")
    metadata = client.call("GetConversationMetadata", {"conversationId": conversation_id})
    if metadata.get("metadata", {}).get("projectId") != project_id:
        raise RuntimeError("Conversation is not associated with the expected project")
    actual_uris = metadata.get("metadata", {}).get("workspaceUris", [])
    if not any(same_folder({"folderUri": actual}, uri) for actual in actual_uris):
        raise RuntimeError("Conversation is not bound to the expected workspace; no message was sent")
    return conversation_id


def start_chat(client, project_id, workspace, message):
    model = default_model(client)
    conversation_id = open_chat(client, project_id, workspace, model)
    send_message(client, conversation_id, message, model)
    return conversation_id, model


def send_message(client, conversation_id, message, model=None):
    model = model or default_model(client)
    if not message.strip():
        raise ValueError("Message cannot be empty")
    client.call("SendUserCascadeMessage", {
        "cascadeId": conversation_id,
        "items": [{"text": message}],
        "cascadeConfig": {"plannerConfig": {"planModel": model}},
    })


def main():
    parser = argparse.ArgumentParser(description="Use Antigravity Desktop's local RPC interface")
    parser.add_argument("--base-url", help="Override automatic Antigravity Desktop discovery")
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start")
    start.add_argument("--workspace", required=True)
    start.add_argument("--message", required=True)
    message = sub.add_parser("message")
    message.add_argument("--conversation-id", required=True)
    message.add_argument("--text", required=True)
    status = sub.add_parser("status")
    status.add_argument("--conversation-id", required=True)
    args = parser.parse_args()
    client = DesktopClient(args.base_url)
    if args.command == "start":
        project, created = ensure_project(client, args.workspace)
        conversation_id, model = start_chat(client, project["id"], args.workspace, args.message)
        result = {"project_id": project["id"], "project_name": project["name"],
                  "project_created": created, "conversation_id": conversation_id, "model": model}
    elif args.command == "message":
        send_message(client, args.conversation_id, args.text)
        result = {"conversation_id": args.conversation_id, "message_sent": True}
    else:
        metadata = client.call("GetConversationMetadata", {"conversationId": args.conversation_id})
        result = {"conversation_id": args.conversation_id,
                  "project_id": metadata.get("metadata", {}).get("projectId"),
                  "num_steps": metadata.get("numSteps")}
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
