---
name: bump-version
description: Bump NetMigrate's web.ASSET_VERSION after any UI/JS change (frontend/, i18n, web.py) and update every test assertion and doc line that must match it, then run the tests. Use when the user types /bump-version or when a UI change is finished and the version has not been bumped yet.
argument-hint: "[new version, e.g. 0.6.26; default = patch + 1]"
---

# Bump ASSET_VERSION

CLAUDE.md §8: static URLs carry `?v={{ asset_v }}`, so every UI/JS change needs a new `web.ASSET_VERSION`, and the
version assertions in `tests/` must follow. This skill does that in one deterministic step.

## Steps

1. **Check a bump is due.** Run `git diff --stat main...HEAD` and `git status --short`. If nothing under
   `frontend/`, `backend/i18n*.py` or `backend/web.py` changed, tell the user a bump is not needed and stop, unless
   they asked for it explicitly.
2. **Preview.** From the repository root:
   ```
   .venv/Scripts/python .claude/skills/bump-version/scripts/bump_version.py $ARGUMENTS --dry-run
   ```
   (No argument = patch + 1.) Show the user the old → new version and the file list.
3. **Apply** the same command without `--dry-run`.
4. **Review what is left.** The script lists every remaining mention of the old version. Expected to stay:
   history markers in CLAUDE.md (e.g. `(v0.6.25, ringOrder …)`, the branch note "`ASSET_VERSION` is … because of"),
   and anything in `Report_Document/`. If a line that states the *current* version is still old, or the script
   printed a `WARNING … doc drift`, fix it by hand with Edit. If the user described what changed in this version,
   update the CLAUDE.md branch note accordingly, otherwise ask.
5. **Test.** Run the version tests first, then the full suite:
   ```
   .venv/Scripts/python -m pytest -q -k "asset or version" tests
   .venv/Scripts/python -m pytest -q
   ```
   The full count must not drop below the CLAUDE.md §10 baseline.
6. **Report:** old → new, files changed, lines left on purpose, the pytest result line. Do not commit unless asked.

## Never

- Edit `Report_Document/` version mentions (they record history).
- Change the version by hand in only some files; always go through the script so tests and docs stay in step.
