# Hermes and Qwen Code

Hermes owns the user conversation, planning, memory, retrieval, schedules, tool
selection, approval boundaries, and final response. Qwen Code is one delegated
coding worker. It accepts one bounded repository task from Hermes, works in the
assigned isolated worktree, and returns verifiable changed-file and check
status metadata.

## Local layout

- Source and managed configuration: `/data/apps/qwencode`
- CLI wrapper: `/data/apps/qwencode/bin/qwencode`
- Qwen CLI and Node runtime: `/data/apps/qwencode/runtime`
- Qwen settings and skills: `/data/apps/qwencode/state/qwen-home`
- Runtime cache: `/data/apps/qwencode/state/qwen-runtime`
- Temporary task files and disposable worktrees: `/tmp`
- Model files: `/models-fast`

The standalone wrapper reads only `QWENCODE_RASSYINTELLIGENCE_API_KEY` from
`/data/apps/rassyintel/.env` (override with `RASSYINTELLIGENCE_ENV_FILE`). It
does not source or execute that file. The key is for the `rassy-code` route and
the filtered model catalog needed by Qwen Code's startup checks.

Hermes delegation reads its matching Code-lane key from
`/data/apps/qwencode/secrets/rassyintelligence.env`. That file is readable by
the Hermes service account and stays outside the Qwen sandbox; the sandbox
receives only the host-side local proxy credential. Keep the two Code-key copies
equal to the Edge credential and distinct from Hermes' own key. Never copy
credentials into prompts, Qwen settings, reports, or shell output.

Reconcile a chosen Qwen home and verify its managed settings:

```bash
python3 /data/apps/qwencode/scripts/configure-qwencode-rassyintelligence.py \
  --home /data/apps/qwencode/state/qwen-home \
  --base-url http://127.0.0.1:8844/v1
python3 /data/apps/qwencode/scripts/configure-qwencode-rassyintelligence.py \
  --home /data/apps/qwencode/state/qwen-home \
  --base-url http://127.0.0.1:8844/v1 --check
```

The source catalog contains exactly one model, `rassy-code`. The deployed
gateway key currently cannot read `/v1/models`; the filtered catalog permission
is a pending Edge release, not a live fix. The wrapper pins every
invocation to that route and rejects a caller-supplied model override. Hermes
selects when to use Qwen; Qwen does not call other model lanes, create
schedules, deploy services, manage credentials, or change GPU placement.

The Qwen code/runtime paths needed for invocation remain readable/executable
by the Hermes account and have no group/other write bits. Persistent `state`
directories are mode `0700`; regular files below them are mode `0600`. The
wrapper re-applies private modes to its home/runtime roots on launch and rejects
symlinked state roots. The retired proxy-log directory was removed after
confirming that no current code or service references it and no process had it
open.

## Handoff boundaries

Hermes supplies the task, target worktree, approval mode, and explicit check
command. The worker reads the target repository's `AGENTS.md`, `QWEN.md`, and
relevant project instructions first. It modifies only the assigned worktree and
does not push, deploy, or reach the host network. The Qwen execution sandbox is
configured for workspace writes and closed network access. Hermes owns
timeouts, cancellation, retry policy, and the user-facing summary.

Keep prompt text, tool arguments, retrieved passages, transcripts, model
responses, and reasoning out of logs and receipts. A receipt may contain task
ID, source-control diff metadata, check exit status, elapsed time, and failure
codes that do not reveal private content.

## Qualification

Run source-level alignment checks before changing live configuration:

```bash
python3 -m unittest discover -s /data/apps/qwencode/tests \
  -p 'test_qwencode_rassyintelligence_config.py'
/data/apps/qwencode/scripts/test-rassyintelligence-alignment.sh
```

These checks do not prove the live endpoint or Hermes delegation works. Live
qualification requires a real request to the local RassyIntelligence endpoint,
verification of returned route identity without retaining response content, and
a disposable-worktree task that proves the requested edit and check behavior.
Scheduled handoffs need separate tests for execution, cancellation, restart,
duplicate prevention, timeout, and recovery before they are relied on.

The RassyIntelligence configuration tests also exercise the wrapper's local
version path with dummy credentials and temporary state, without sending an API
request. The verified installed CLI reported version `0.28.4`.
