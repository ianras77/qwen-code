# Qwen Code project guidance

This checkout is the Qwen Code application at `/data/apps/qwencode`. Use the
`hermes-handoff` skill for tasks delegated by Hermes.

Key standing context:

- Hermes is the master assistant and director. It owns user interaction,
  planning, tool routing and approval boundaries.
- RassyIntelligence is the authenticated model, retrieval and speech gateway.
  Its canonical lane IDs and live capability metadata are authoritative.
- Qwen Code performs repository work on `rassy-code`; it does not choose other
  RassyIntelligence lanes or change credentials, GPU placement, or services.
- Hermes supplies a clean isolated worktree and an explicit test command for
  edit tasks. The Qwen worker cannot deploy, push, or reach the host network.
- Keep Qwen Code source, pinned CLI and Node runtime, settings, and durable state inside this
  application folder. Use `/tmp` for disposable work and `/models-fast` for
  model files; do not install application state in a user's home directory.
- Runtipi source, installed app tree, generated compose, app-data env, and live
  container env can differ. Verify the layer that owns the requested behavior.
- Never expose secrets. Do not echo raw env files, bearer tokens, API keys, or
  database credentials.
- Practice proof before claiming success. Verify with live APIs, health checks,
  container state, generated compose, targeted tests, and Git parity where
  relevant.
