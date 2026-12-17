# Nightly local-main regression monitoring

Task #115 configures the existing T3 scheduled-task feature, not a second scheduler or a merge gate. The enabled job is **ABC Company — nightly local main regression**, scheduled daily at 03:00 server-local time (Eastern on the designated MacBook).

## Execution contract

Each run gets a separate T3 thread and isolated worktree. T3's default worktree base may be the remote branch; the scheduled prompt explicitly resolves `refs/heads/main^{commit}` in `/Users/billie/code/billiegoose/abc-company`, checks the assigned worktree is separate and clean, and switches detached to that exact commit before testing. It must never clean or reset the shared checkout, fetch a replacement for local main, or include uncommitted sources.

The canonical command is `./test` with no arguments. The job checks host and Podman backing-volume free space and shared capacity contention before expensive work. Native simulation uses the existing shared build guard and recovery mechanism; do not wrap the command in a conflicting capacity lease or bypass admission. Do not overlap expensive runs. A capacity refusal, interruption, timeout, missing dependency, or incomplete suite is reported explicitly, not as a pass.

Each T3 run reports the tested commit, elapsed wall time, actual command exit status, suite outcomes, actionable failure excerpts, and relevant temporary log location. Known skips are distinguished from failures. T3's successful completion of an agent turn is not itself evidence of passing tests.

For a suspected new code regression, inspect existing Yardmaster tickets first (including #106, #113 and #116), investigate likely introducing commits where practical, and create a narrowly scoped backlog ticket with reproduction and acceptance criteria. Use the supported ticket interface, not direct database writes. If the interface is unavailable, report the proposed ticket instead. Do not automatically fix, merge, push, operate physical hardware, or run implementation qualification.

## Operator controls

In T3's scheduled-task settings, locate the job by its exact name. Run it manually using **Run now** when no other expensive regression is active; pause it by disabling the task. Re-enable it to resume the nightly cadence. The equivalent T3 agent tools are:

- `list_scheduled_tasks` — inspect current configuration and next run.
- `run_scheduled_task_now` with `taskId` — start a manual invocation (a successful response means started, not finished).
- `schedule_task` with `scheduledTaskId` and `enabled: false` — pause; use `true` to resume.
- `delete_scheduled_task` with `scheduledTaskId` — permanently remove the schedule.

Configured task ID:

```
scheduled-task:command:mcp:b0c3f5ed-c002-4231-a8f4-a88ed17e83d7:schedule-task:abc-company-nightly-main-regression-115-v1
```

A manual command-line check can also be performed independently of T3, after checking capacity and confirming no competing expensive run. Create a fresh detached worktree from the current local main commit, run `./test` there, capture its exit code and summary, and remove only that worktree's disposable outputs after all processes have ended. Do not force-remove a worktree with unresolved execution or unexpected source modifications. Never run against the dirty shared checkout as a substitute.

## Initial verification — 2026-12-17

- T3 returned successful creation and independently listed the enabled daily fixed-time job for the abc-company project (`96bd1457-d0da-4aa1-97e5-ae0e23552660`).
- First scheduled run returned by T3: `2026-12-18T08:00:00.000Z` (03:00 EST).
- Safe focused trial: created a temporary detached worktree from local main `f25dd0f866943c2edf94b429d75c3c2e491a2e21`, verified clean status and exact HEAD, ran `./test --help` and `./test lab-broker`. The lab-broker suite passed (exit 0, 57.7 seconds). The temporary worktree was removed successfully.
- No full nightly invocation has yet completed; the scheduler reports `lastRunStatus: never`. The focused trial is not full-workspace test evidence. APPLEPIE Swift Testing provisioning remains tracked in #116.

The actual schedule is persisted in T3, not installed by Git checkout. This document is operational guidance, not a formal regression receipt.
