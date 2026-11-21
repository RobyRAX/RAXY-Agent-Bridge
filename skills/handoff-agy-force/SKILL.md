---
name: handoff-agy-force
description: Explicitly hand a written Codex plan to Antigravity Desktop for immediate implementation without a separate plan-approval step.
---

# Force handoff to Antigravity Desktop

Before invoking `start`, ask Robby whether he wants `Codex Review` or `No Codex Review` at the end, and wait for his answer. If he already explicitly chose for this handoff, use that choice. Do not infer it from a previous handoff. Add the required `--review codex` or `--review none` to `start`. In no-review mode, poll until `completed_unreviewed`, then report the run ID, plan path, and AGY outcome. Stop without reading the implementation, revising, approving, or claiming verification. Steps 4-6 below apply only to Codex review mode.

Use only when the user explicitly invokes `$handoff-agy-force`. That invocation authorizes immediate implementation of the identified written plan, so do not ask for separate plan approval. If the same request says to plan only or not implement, follow that instruction instead. Do not infer force handoff from a feature description or from merely finishing a plan.

Use `<repo-root>\desktop_handoff.py` while Antigravity Desktop is open. If the original local RPC connection is unavailable, the runner uses Antigravity's app-managed `agentapi` sidecar on Windows. This route needs a Desktop project with an existing conversation in the exact checkout. Do not use computer use or AGY CLI headless sessions.

1. Identify the plan file and project checkout. If no written plan exists yet, finish writing it before handoff. The plan must be inside the checkout. Respect project rules and Robby's verification preferences.
2. Use the user's maximum iteration count, or default to 1. Run `python desktop_handoff.py start --plan <absolute-plan-path> --workspace <absolute-checkout-path> --max-iterations <count> --review <codex|none>` from the bridge directory. Keep the returned run ID and conversation ID. If multiple Desktop projects match the checkout, use `--project-id` for the intended project. `python desktop_handoff.py doctor --workspace <absolute-checkout-path>` checks the sidecar and project without sending a prompt.
3. Poll `python desktop_handoff.py status --run-id <id>` while status is `running`. In review mode, continue when it is `awaiting_review`. If dispatch is unconfirmed or the conversation remains active unexpectedly, report the run ID and state. Check the Desktop conversation before retrying any dispatch.
4. Read the plan's updated checklist and `Execution Report`. If `plan_updated` is false or the report is missing, request a correction. Confirm material claims against workspace changes when needed. Do not run automated tests unless Robby explicitly requests them.
5. For corrections, write focused English feedback to a temporary file and run `python desktop_handoff.py revise --run-id <id> --feedback <absolute-feedback-path>` while iterations remain. It reuses the same Desktop conversation. Poll and review again.
6. Once the work meets the plan, run `python desktop_handoff.py approve --run-id <id>` and report the result. At the iteration limit, report open items.

Use `status --run-id <id>` to resume an existing handoff. Never start a second run for the same implementation. The plan checklist and report are the handoff record; bridge state is stored under `%LOCALAPPDATA%\RaxyAgentBridge\runs`.
