---
name: handoff-agy
description: Use when Robby has approved a written implementation plan and wants Antigravity Desktop to implement it, with optional Codex review.
---

# Handoff to Antigravity Desktop

**Wait for explicit approval of the written plan.** If Robby has yet to approve implementation of the specific plan, write or locate the plan, share its link and scope, ask him to approve implementation, and end the turn. Resume only after he explicitly approves that plan. A request to fix something, invoking `$handoff-agy`, and choosing `Codex Review` or `No Codex Review` each leave plan approval pending on their own. Keep `start` on hold even if the plan was just written and the review mode is already known.

Before invoking `start`, ask Robby whether he wants `Codex Review` or `No Codex Review` at the end, and wait for his answer. If he already explicitly chose for this handoff, use that choice. Do not infer it from a previous handoff. Add the required `--review codex` or `--review none` to `start`. In no-review mode, poll until `completed_unreviewed`, then report the run ID, plan path, and AGY outcome. Stop without reading the implementation, revising, approving, or claiming verification. Steps 4-6 below apply only to Codex review mode.

Run `<repo-root>\desktop_handoff.py` while Antigravity Desktop is open. The runner uses the Desktop RPC to open a new conversation in an existing Project that contains the exact checkout. Do not use computer use or AGY CLI headless sessions.

1. Identify the approved plan file and project checkout. The plan must be inside that checkout. Respect project instructions and Robby's verification preferences. Do not hand off a planning-only request.
2. Use the user's maximum iteration count, or default to 1. Run `python desktop_handoff.py start --plan <absolute-plan-path> --workspace <absolute-checkout-path> --max-iterations <count> --review <codex|none>` from the bridge directory. Keep the returned run ID and conversation ID. If multiple Desktop projects match the checkout, use `--project-id` for the intended project. `python desktop_handoff.py doctor --workspace <absolute-checkout-path>` checks the RPC connection and Project selection without opening a chat.
3. Poll `python desktop_handoff.py status --run-id <id>` while status is `running`. In review mode, continue when it is `awaiting_review`. If dispatch is unconfirmed or the conversation remains active unexpectedly, report the run ID and state. Check the Desktop conversation before retrying any dispatch.
4. Read the plan's updated checklist and `Execution Report` first. If `plan_updated` is false or the report is missing, request a correction. Treat Antigravity's claims as assertions and inspect material workspace changes when needed. Do not run automated tests unless Robby explicitly requests them.
5. For corrections, write focused English feedback to a temporary file and run `python desktop_handoff.py revise --run-id <id> --feedback <absolute-feedback-path>` while iterations remain. It reuses the same Desktop conversation. Poll and review again.
6. Once the work meets the plan, run `python desktop_handoff.py approve --run-id <id>` and report the result. At the iteration limit, report open items.

The plan's checklist and report are the handoff record. The local bridge state is stored under `%LOCALAPPDATA%\RaxyAgentBridge\runs`. Do not use CLI headless sessions for this skill.
