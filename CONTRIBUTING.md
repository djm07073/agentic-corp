# Contributing

This repo uses a simple PR-first contribution workflow.

## Workflow

- Create a branch for your change.
- Open a PR for review before merging.
- Keep changes small and scoped.
- Update docs when workflow or policy changes.

## Branch Naming

Use a role-or-moniker-based prefix instead of generic prefixes like `feat/`, `fix/`, or `chore/`.

Format:
- `<moniker>/<short-task-slug>`
- optional: `<moniker>/<type>-<short-task-slug>`

Rules:
- use lowercase kebab-case
- keep the slug short and descriptive
- put ownership first

Examples:
- `lead/fix-branch-naming`
- `backend/add-audit-log`
- `frontend/refactor-navbar`
- `devops/update-runner-cache`
