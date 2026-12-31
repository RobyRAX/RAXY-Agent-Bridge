# RAXY Agent Bridge

Local handoff from a Codex planning chat to Antigravity CLI. Codex stays the planner and reviewer. The bridge runs one Antigravity turn at a time, stores its conversation ID, and asks Antigravity to update the plan checklist and an `Execution Report` section in that same plan. This CLI path does not guarantee that the conversation appears in Antigravity Desktop.

## Codex Planner skills

The four Codex handoff skills are versioned in [`skills/`](skills/): `handoff-agy`, `handoff-agy-cli`, `handoff-agy-force`, and `handoff-agy-cli-force`. Desktop and CLI are separate handoff routes; each `force` variant requires explicit invocation. [`AGENTS.md`](AGENTS.md) defines the Planner role for this repo. Roles and skills for other agents will be added later.

To use these skills from this checkout, copy or link each skill folder into your Codex skills directory. In each skill, `<repo-root>` means this checkout's absolute path. `calculator-web/` is a sample project, not part of the bridge runtime.

## Requirements

- Python 3.10 or newer
- `agy` on PATH, authenticated for headless use
- A written implementation plan located inside the local workspace. The normal `handoff-agy-cli` skill waits for approval; explicitly invoking `handoff-agy-cli-force` authorizes immediate handoff.

## Commands

For a normal handoff, Codex shares the written plan and waits for Robby to explicitly approve its implementation. This approval is handled in the Codex chat. The Python `start` commands dispatch immediately once called.

Before every normal or force handoff, Codex asks Robby to choose `Codex Review` or `No Codex Review` unless he already chose for that handoff. Both CLI and Desktop `start` require `--review codex` or `--review none`; there is no default. In no-review mode, AGY's first completed turn receives status `completed_unreviewed`. Codex reports the run ID, plan path, and AGY outcome without reviewing or approving the work. `revise` and `approve` reject no-review runs. The choice cannot change during a run; existing runs without a stored choice use Codex review.

```powershell
python bridge.py start --plan C:\path\plan.md --workspace C:\path\project --max-iterations 1 --review codex
python bridge.py revise --run-id RUN_ID --feedback C:\path\feedback.md
python bridge.py approve --run-id RUN_ID
python bridge.py status --run-id RUN_ID
python bridge.py report --run-id RUN_ID
```

The default limit is 1 iteration when `--max-iterations` is omitted. Each `start` or `revise` call consumes one iteration and returns JSON. `plan_updated` indicates whether Antigravity changed the plan during that turn. Codex reads the updated checklist and report, checks any claims that need verification, then approves or creates feedback for another turn. At the iteration limit, further `revise` calls fail. Run records are kept under `%LOCALAPPDATA%\RaxyAgentBridge\runs` on Windows.

The CLI's final summary is returned in `last_result`. When the implementation response is empty, the bridge asks the same Antigravity conversation for a summary from its history and keeps permission diagnostics from the implementation turn in `diagnostics`. If the summary still cannot be obtained, `report_error` explains why. Use `report` to recover a missing summary for a finished handoff, including older `completed_unreviewed` runs. Report recovery does not consume an implementation iteration or update the plan checklist.

Antigravity headless mode may deny actions that require interactive permission while still reporting a successful turn. With Codex Review, check the returned `diagnostics` and workspace changes before approving. Configure scoped Antigravity permissions separately if needed.

## Experimental Desktop RPC

`agy_desktop.py` talks to the local service used by Antigravity Desktop. It can reuse or create a project for a local folder and start a conversation without UI automation:

```powershell
python agy_desktop.py start --workspace C:\path\project --message "Pelajari project ini"
python agy_desktop.py status --conversation-id CONVERSATION_ID
```

The adapter reads the app's default model and verifies both project ID and workspace URI before sending. On Windows, the bridge matches Antigravity Desktop's daemon discovery record to its running language server and uses that record to authenticate to the local RPC. Older versions may expose their token in the local HTML. Use `--base-url` to select a specific endpoint.

## Desktop plan handoff

The `handoff-agy` Codex skill uses `desktop_handoff.py` to open a new conversation in an existing Antigravity Desktop Project with optional Codex review. Open the exact checkout as a Project in Desktop. Use `--project-id` on `start` or `doctor` if more than one Project matches the checkout.

New Desktop handoffs use **Gemini Helium (High)** by default. Pass a Desktop model label or ID to `start --model` to use a different model for that run. Revisions reuse the run's model. If Desktop does not list the selected model, the bridge stops before opening a chat. Use `doctor` to check the connection, project, and selected model without opening a chat.

New handoffs require the Desktop RPC connection. Handoffs previously created through an [`agentapi` sidecar](https://antigravity.google/docs/sidecars/) can still be polled and revised in their original conversations.

```powershell
python desktop_handoff.py start --plan C:\path\project\plan.md --workspace C:\path\project --max-iterations 1 --review codex
python desktop_handoff.py doctor --workspace C:\path\project
python desktop_handoff.py status --run-id RUN_ID
python desktop_handoff.py revise --run-id RUN_ID --feedback C:\path\feedback.md
python desktop_handoff.py approve --run-id RUN_ID
```

Poll `status` until `awaiting_review` or `completed_unreviewed`, according to the selected review mode. `revise` uses the same Desktop conversation and respects the iteration limit. If the runner reports `dispatch_unconfirmed`, check the Desktop project before retrying. The normal `handoff-agy` skill requires plan approval before the initial handoff. Explicitly invoking `handoff-agy-force` authorizes immediate handoff without a separate approval step.

