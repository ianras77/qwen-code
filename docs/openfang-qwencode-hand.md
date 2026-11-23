# Qwen Code in OpenFang

Qwen Code is a focused coding client directed by Hermes. An optional OpenFang
hand can invoke the same wrapper as a subordinate integration; Hermes remains
the system director and RassyIntelligence remains model truth.

## Installed path

- Source: `/data/apps/qwencode`
- CLI: `/data/apps/qwencode/bin/qwencode` (Qwen Code 0.28.4)
- OpenFang hand: `/data/apps/openfang/hands/qwencode/HAND.toml`
- Invocation wrapper: `/data/apps/qwencode/scripts/invoke-qwencode-hand.sh`
- Isolated Qwen home: `/data/apps/qwencode/state/qwen-home`
- Managed model catalog: `/data/apps/qwencode/config/qwencode/rassymind-models.json`
- Managed OpenFang skill: `config/qwencode/skills/openfang-handoff/SKILL.md`
- Operator context: `config/qwencode/server-operator-profile.md`

The CLI wrapper reads the dedicated Qwen Code managed key at runtime, does not
export unrelated environment-file credentials, and passes handoff text over
stdin. Never copy credentials into prompts, settings, reports, or shell output.
The setup reconciler atomically updates the managed RassyIntelligence
entries in the isolated Qwen settings, preserves unrelated settings/providers,
and installs the OpenFang handoff skill. Run it with:

```bash
python3 /data/apps/qwencode/scripts/configure-qwencode-rassymind.py
python3 /data/apps/qwencode/scripts/configure-qwencode-rassymind.py --check
```

## Model routing

The OpenFang outer hand uses `rassy-fast` to dispatch tools and summarize
results. Qwen Code uses the selected route for the actual repository work:

| Route           | Use                                     | Context |
| --------------- | --------------------------------------- | ------: |
| `rassy-code`    | Main implementation and tool-heavy work |  65,536 |
| `rassy-mind`    | Deep architecture and long reviews      |  65,536 |
| `rassy-fast`    | Bounded repo scouting                   |  32,768 |
| `rassy-utility` | Lightweight support work                |  32,768 |

Qwen Code's provider entries carry their own `contextWindowSize`, timeout, and
output budget. The Code route uses explicit `reasoning_effort: low` to avoid the
Qwen3.8 template's expensive implicit `xhigh` mode; the Mind route retains its
separate reasoning policy. Code API calls can wait up to 15 minutes, while a
hand run defaults to a one-hour wall clock and 100 model turns. These are bounds,
not targets; set `QWENCODE_HAND_TIMEOUT_SECONDS` or
`QWENCODE_MAX_SESSION_TURNS` for a specific project. The provider layer is
sealed, so a top-level setting or an
environment override does not fill missing fields on a listed provider model.
The reconciler keeps those per-route values explicit. Requests remain on the
selected lane after capacity errors; automatic fallback could silently change
the model, context or tool behavior without request-specific qualification.

For parallel read-only analysis, Hermes or OpenFang can pass a protected task
file to the handoff wrapper with `--parallel-tasks-file`. The wrapper sends two
or three independent, self-contained text requests at once to distinct Mind,
Fast, and Utility lanes, checks each returned route identity, and gives the
results to Qwen Code as untrusted context. This runs before the Qwen Code process
starts, so its `bwrap` sandbox remains enabled. Delegates receive no file, shell,
or model-tool schemas; Qwen Code remains the only writer and test runner. Input,
output, timeout, lane and endpoint are bounded, and calls are not retried. The
three routes use a separate managed credential limited to chat on those lanes;
Code keeps its own key. Task files must be mode 0600 and must not contain
credentials or unrelated private data.

## Native Qwen Code behavior

Normal hand runs do not pass `--bare`: Qwen Code can load the trusted repo's
`QWEN.md`, project skills, settings, built-in coding tools, and the managed
server-operator profile. A repository's MCP configuration is subject to Qwen
Code's trust rules. The Qwen runtime sandbox disables MCP and agent execution;
parallel calls therefore run in the handoff wrapper before the sandboxed Qwen
process starts. Set
`QWENCODE_BARE=1` only for isolated diagnostics.

The default approval mode is `plan`. Use `auto-edit` only when Hermes has
explicitly authorized a bounded patch; never use `yolo` as a workaround.
Normal runs do not enable OpenAI wire logging or debug output. Enable
`QWENCODE_OPENAI_LOGGING=1` only for a bounded diagnostic and protect the
resulting logs.

## Invoking the hand

Prefer a message file so shell quoting cannot change the request:

```bash
/data/apps/qwencode/scripts/invoke-qwencode-hand.sh \
  --workdir /path/to/repository \
  --model rassy-code \
  --approval-mode plan \
  --message-file /path/to/handoff.md
```

Hermes can delegate repository scouting, selected-file edits and code review to
this wrapper. Qwen Code reports source evidence; runtime status is only marked
proven when the requested runtime surfaces were actually checked.

## Operational checks

```bash
/data/apps/qwencode/bin/qwencode --version
python3 /data/apps/qwencode/scripts/configure-qwencode-rassymind.py --check
```

Live qualification should use a small read-only task first, then a disposable
worktree task when verifying edit mode. Capture the requested canonical model,
approval mode, response status, tool result and Git diff. Do not retain prompts
or response content in qualification logs.
