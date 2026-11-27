---
name: handoff-agy-cli
description: Hand an approved Codex implementation plan to Antigravity CLI, then review its result and request bounded revisions.
---

# Handoff to Antigravity CLI

**Wait for explicit approval of the written plan.** If Robby has yet to approve implementation of the specific plan, write or locate the plan, share its link and scope, ask him to approve implementation, and end the turn. Resume only after he explicitly approves that plan. A request to fix something, invoking `$handoff-agy-cli`, and choosing `Codex Review` or `No Codex Review` each leave plan approval pending on their own. Keep `start` on hold even if the plan was just written and the review mode is already known.

Before invoking `start`, ask Robby whether he wants `Codex Review` or `No Codex Review` at the end, and wait for his answer. If he already explicitly chose for this handoff, use that choice. Do not infer it from a previous handoff. Add the required `--review codex` or `--review none` to `start`. In no-review mode, the CLI returns `completed_unreviewed`; report the run ID, plan path, and AGY outcome. Stop without reading the implementation, revising, approving, or claiming verification. Steps 4-6 below apply only to Codex review mode.

The Codex chat remains the planner and, when selected, reviewer. This skill uses the local bridge at `<repo-root>\bridge.py` for headless execution.

1. Identify the approved plan file and project checkout. Respect the project's AGENTS.md and the user's verification preferences. Do not hand off planning-only requests.
2. Ask for a maximum iteration count only if the user did not provide one and the default of 1 is unsuitable. `start` consumes the first iteration.
3. Run `python bridge.py start --plan <absolute-plan-path> --workspace <absolute-project-path> --max-iterations <count> --review <codex|none>` from the bridge directory. Capture the returned run ID. Inspect `diagnostics` for denied permissions and `plan_updated` for whether the plan changed.
4. Read the updated plan checklist and its `Execution Report` section first. Treat checked boxes and report claims as Antigravity assertions, and inspect the relevant workspace changes when needed to confirm them. If `plan_updated` is false or the report is missing, request a correction. Use relevant compile/import feedback when available. Do not run automated tests unless Robby explicitly requests them.
5. If corrections are needed and iterations remain, write focused English feedback to a temporary file and run `python bridge.py revise --run-id <id> --feedback <absolute-feedback-path>`. Repeat review. At the limit, report remaining issues to the user.
6. Once the implementation meets the plan, run `python bridge.py approve --run-id <id>` and report what changed and what was verified.

Use `python bridge.py status --run-id <id>` to inspect an existing handoff. Do not invoke `start` twice for the same implementation; resume with the stored run ID. The bridge records state under the local application data directory.

