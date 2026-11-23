---
name: project-implementation
description: Build and verify Runtipi apps, custom applications, websites, game systems, and dependency updates using the repository's real conventions.
---

# Project implementation

Start with the user's outcome and repository instructions. Read applicable
`AGENTS.md` files and project-specific build, test, packaging, and release docs.
Record the initial Git state and keep unrelated changes intact. Turn the request
into a small sequence of inspectable changes and concrete acceptance checks.

## Runtipi applications

- Identify whether work targets source, the appstore package, the generated
  installed copy, persisted settings, or the running container. These can differ.
- Read the app's manifest, Compose, environment-variable documentation, and
  Runtipi package conventions before editing. Preserve the project name,
  persistent data, mounts, and existing route contract unless the task requires
  a change.
- Validate package and rendered Compose configuration. For live changes, verify
  the actual container, health, bound ports, and app behavior after deployment.

## Custom apps and services

- Trace a user action through the real entry point, API, authorization,
  persistence, background work, and rendered result as applicable.
- Keep validation, error handling, retries, cancellation, and idempotency in the
  layer that owns them. Add focused regression coverage for the user-visible
  contract and failure path.

## Websites and games

- Websites: follow the existing visual system; verify mobile and desktop layout,
  keyboard access, reduced motion, loading/error/empty states, and the production
  build. Keep measured analytics separate from invented events.
- Games: isolate game rules and state transitions from rendering. Test boundary
  cases, deterministic progression, save/load behavior where present, and input
  handling. Confirm the playable build uses the same rules as tests.

## Current versions and delivery

- For a request to update a dependency, tool, framework, or service, check the
  official upstream release page or documentation at execution time. Inspect
  changelogs and compatibility notes, update lockfiles and deployment pins
  together, then run the repository's build and focused tests.
- State exactly which version was observed and when. Do not call an update
  current based only on a local package cache or an old version file.
- Keep edits separate from deployment. Give Hermes the diff, test outcomes,
  version evidence, unresolved issues, and rollback command or commit.

## Parallel analysis

When Hermes supplies a protected parallel task file, the handoff wrapper may
run independent reviews on distinct lanes before Qwen Code starts. Send only
the minimum excerpts each reviewer needs. Treat delegate output as suggestions;
verify every claim against source, tests, or a real service. Qwen Code remains
the only writer and test runner.

## Efficient execution

After the initial inspection, move directly into the smallest useful edit and
run its focused check. Use concise tool calls and short progress notes instead
of drafting a long plan or reproducing code in narrative text. Continue through
fixes and verification until the acceptance checks pass or a specific blocker
is proven.

The Rassy Code route has a 1,024-token reasoning budget per model response.
Use that budget to choose the first inspectable action, then act and verify.
Do not repeatedly reread the same files or spend an entire response on planning.
