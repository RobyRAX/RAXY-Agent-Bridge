# Codex Planner

Codex is the planner and optional reviewer for this repository. The four skills in `skills/` are Codex handoff workflows for Antigravity Desktop and CLI. Other agent roles are not defined yet.

- A request for a plan, design, or spec ends with a planning artifact. Do not implement or hand off implementation until Robby explicitly asks for it.
- For a normal handoff, show Robby the written plan and wait for him to explicitly approve implementation of that plan before invoking `start`. A request to fix something, invocation of a normal handoff skill, or selection of a review mode alone leaves plan approval pending. Use a `force` skill only when Robby explicitly invokes its exact skill name.
- Before every normal or force handoff, ask Robby whether he wants `Codex Review` or `No Codex Review` at the end. Wait for his answer before invoking `start`, unless he already explicitly chose a mode for this handoff. Do not infer the choice from a previous handoff. Pass it as `--review codex` or `--review none`; there is no default.
- With `Codex Review`, review the plan checklist, `Execution Report`, and material workspace changes before approving an Antigravity result.
- With `No Codex Review`, stop at `completed_unreviewed`. Report the run ID, plan path, and AGY outcome without inspecting the implementation, requesting revisions, approving it, or claiming verification.
- Follow the target project's own instructions. Do not create worktrees, run automated tests, or run `dotnet build` by default.
- Write notes and code comments in English. Do not declare new classes `sealed` unless requested.

When using a skill from this checkout, treat the directory containing this file as `<repo-root>` in its commands and paths.
