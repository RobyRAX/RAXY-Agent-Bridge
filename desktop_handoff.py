"""Plan handoff lifecycle for Antigravity Desktop."""

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import agy_desktop_sidecar as sidecar
from agy_desktop import DesktopClient, ensure_project, folder_uri, same_folder, send_message, start_chat
from bridge import load, plan_digest, plan_instructions, save


def verify_conversation(client, run):
    metadata = client.call("GetConversationMetadata", {"conversationId": run["conversation_id"]}).get("metadata", {})
    if metadata.get("projectId") != run["project_id"]:
        raise RuntimeError("Desktop conversation moved to a different project")
    uri = folder_uri(run["workspace"])
    if not any(same_folder({"folderUri": actual}, uri) for actual in metadata.get("workspaceUris", [])):
        raise RuntimeError("Desktop conversation is not bound to the expected workspace")


def refresh(client, run):
    if run["status"] != "running":
        return run
    verify_conversation(client, run)
    trajectory = client.call("GetCascadeTrajectory", {"cascadeId": run["conversation_id"]})
    run["agent_status"] = trajectory.get("status")
    run["num_steps"] = trajectory.get("numTotalSteps", 0)
    if run["agent_status"] == "CASCADE_RUN_STATUS_IDLE" and run["num_steps"] > 0:
        run["iterations"] += 1
        run["status"] = "awaiting_review" if run.get("review", "codex") == "codex" else "completed_unreviewed"
        run["plan_updated"] = plan_digest(run) != run["plan_before"]
        run["updated_at"] = datetime.now(timezone.utc).isoformat()
        for step in reversed(trajectory.get("trajectory", {}).get("steps", [])):
            response = step.get("plannerResponse", {}).get("response")
            if response:
                run["last_result"] = response
                break
    save(run)
    return run


def refresh_sidecar(run):
    if run["status"] != "running":
        return run
    conversation_id = run["conversation_id"]
    summary = sidecar.conversation_status(conversation_id)
    if summary is None:
        return run
    if (summary["project_id"] != run["project_id"]
            or not sidecar.matching_workspace(json.loads(summary["workspace_uris"]), run["workspace"])):
        raise RuntimeError("Desktop conversation moved to a different project or checkout")
    run["agent_status"] = summary["status"]
    run["num_steps"] = summary["step_count"]
    if summary["killed"]:
        run["status"] = "failed"
    elif (run["agent_status"] == sidecar.IDLE and not summary["not_fully_idle"]
          and run["num_steps"] > run["before_step"]):
        response = sidecar.last_response(conversation_id, run["before_step"])
        if response:
            run["iterations"] += 1
            run["status"] = "awaiting_review" if run["review"] == "codex" else "completed_unreviewed"
            run["plan_updated"] = plan_digest(run) != run["plan_before"]
            run["last_result"] = response
            run["updated_at"] = datetime.now(timezone.utc).isoformat()
    save(run)
    return run


def launch_sidecar(run, prompt, conversation_id, *, revision=False):
    if not revision:
        run["anchor_project_id"] = run["project_id"]
    for key in ("agent_status", "num_steps", "dispatch_error", "last_result", "plan_updated"):
        run.pop(key, None)
    run["status"] = "dispatching"
    save(run)
    try:
        result = sidecar.invoke(run["project_id"], {
            "action": "revise" if revision else "start",
            "conversation_id": conversation_id,
            "workspace": run["workspace"],
            "prompt": prompt,
        })
        if result.get("conversation_id"):
            run["conversation_id"] = result["conversation_id"]
        if not revision and result.get("project_id"):
            run["project_id"] = result["project_id"]
        if "before_step" in result:
            run["before_step"] = result["before_step"]
        if result.get("error"):
            raise RuntimeError(result["error"])
    except (RuntimeError, ValueError, OSError) as exc:
        run["status"] = "dispatch_unconfirmed"
        run["dispatch_error"] = str(exc)
        save(run)
        raise RuntimeError(f"{exc} (run ID: {run['id']})") from exc
    run["status"] = "running"
    save(run)


def start_run(args, plan, workspace):
    client = None
    if args.project_id is None:
        try:
            client = DesktopClient(args.base_url)
        except RuntimeError:
            if args.base_url is not None:
                raise
    if client is not None:
        project, _ = ensure_project(client, workspace)
        project_id = project["id"]
    else:
        project_id, anchor = sidecar.find_project(workspace, args.project_id)
    run = {
        "id": str(uuid.uuid4()), "transport": "agy-desktop", "plan": str(plan),
        "workspace": str(workspace), "project_id": project_id, "conversation_id": None,
        "max_iterations": args.max_iterations, "iterations": 0, "status": "starting",
        "plan_before": None, "review": args.review, "created_at": datetime.now(timezone.utc).isoformat(),
    }
    run["plan_before"] = plan_digest(run)
    prompt = (f"Implement the approved plan only in this workspace: {workspace}. "
              "Verify that the mounted workspace is exactly this checkout before editing. "
              "If it does not match, stop and report the mismatch. Follow its workspace rules. "
              + plan_instructions(run))
    if client is not None:
        run["conversation_id"], run["model"] = start_chat(
            client, project_id, workspace, prompt + plan.read_text(encoding="utf-8")
        )
        run["status"] = "running"
        save(run)
    else:
        run["desktop_backend"] = "sidecar"
        launch_sidecar(run, prompt + "Read the complete plan file before starting implementation.", anchor)
    return run


def main():
    parser = argparse.ArgumentParser(description="Handoff a Codex plan to Antigravity Desktop")
    parser.add_argument("--base-url", help="Override automatic Antigravity Desktop discovery")
    sub = parser.add_subparsers(dest="command", required=True)
    start = sub.add_parser("start")
    start.add_argument("--plan", required=True)
    start.add_argument("--workspace", required=True)
    start.add_argument("--max-iterations", type=int, default=1)
    start.add_argument("--review", choices=("codex", "none"), required=True)
    start.add_argument("--project-id", help="Select an existing Desktop project for sidecar handoff")
    doctor = sub.add_parser("doctor", help="Verify an existing Desktop project through agentapi without sending a prompt")
    doctor.add_argument("--workspace", required=True)
    doctor.add_argument("--project-id")
    for name in ("status", "approve"):
        sub.add_parser(name).add_argument("--run-id", required=True)
    revise = sub.add_parser("revise")
    revise.add_argument("--run-id", required=True)
    revise.add_argument("--feedback", required=True)
    args = parser.parse_args()
    if args.command == "start":
        plan = Path(args.plan).resolve()
        workspace = Path(args.workspace).resolve()
        if not plan.is_file() or not workspace.is_dir() or not plan.is_relative_to(workspace):
            raise ValueError("Plan must be a file inside the workspace")
        if args.max_iterations < 1:
            raise ValueError("Maximum iterations must be at least 1")
        if args.base_url is not None and args.project_id is not None:
            raise ValueError("--base-url and --project-id select different Desktop transports")
        run = start_run(args, plan, workspace)
    elif args.command == "doctor":
        workspace = Path(args.workspace).resolve()
        project_id, anchor = sidecar.find_project(workspace, args.project_id)
        result = sidecar.invoke(project_id, {"action": "doctor", "conversation_id": anchor,
                                             "workspace": str(workspace)})
        if result.get("error"):
            raise RuntimeError(result["error"])
        run = {"status": "connected", "desktop_backend": "sidecar", "project_id": project_id,
               "workspace": str(workspace)}
    else:
        run = load(args.run_id)
        if run.get("transport") != "agy-desktop":
            raise ValueError("Run is not an Antigravity Desktop handoff")
        uses_sidecar = run.get("desktop_backend") == "sidecar"
        client = None
        if uses_sidecar:
            run = refresh_sidecar(run)
        elif run["status"] == "running":
            client = DesktopClient(args.base_url)
            run = refresh(client, run)
        if args.command == "revise":
            if run.get("review", "codex") != "codex":
                raise ValueError("An unreviewed run cannot be revised by Codex")
            if run["status"] != "awaiting_review" or run["iterations"] >= run["max_iterations"]:
                raise ValueError("Run is not ready for revision or maximum iterations reached")
            feedback = Path(args.feedback).resolve()
            if not feedback.is_file():
                raise ValueError("Feedback must be a file")
            run["plan_before"] = plan_digest(run)
            prompt = ("Codex requests these corrections in the same workspace. "
                      + plan_instructions(run) + feedback.read_text(encoding="utf-8"))
            if uses_sidecar:
                summary = sidecar.conversation_status(run["conversation_id"])
                if summary is None:
                    raise RuntimeError("Desktop conversation is not available for revision")
                run["before_step"] = summary["step_count"]
                launch_sidecar(run, prompt, run["conversation_id"], revision=True)
            else:
                if client is None:
                    client = DesktopClient(args.base_url)
                verify_conversation(client, run)
                send_message(client, run["conversation_id"], prompt, run.get("model"))
                run["status"] = "running"
                save(run)
        elif args.command == "approve":
            if run.get("review", "codex") != "codex":
                raise ValueError("An unreviewed run cannot be approved by Codex")
            if run["status"] != "awaiting_review":
                raise ValueError("Only a run awaiting review can be approved")
            run["status"] = "approved"
            save(run)
    print(json.dumps(run, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
