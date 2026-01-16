# vibeguard

Claude Code PreToolUse hook that enforces the coding conventions used when developing **pydantic-ai** (Pydantic's open-source agents framework).

## How it works

- Intercepts `Edit`, `Write`, `MultiEdit`, `Bash`, `WebSearch`, `WebFetch` tool calls
- Two-stage review: fast static rules first, LLM fallback for nuanced cases
- Fail-open: if anything breaks, edits proceed

## Rules

### Comment rules

| Rule | Action | Description |
|------|--------|-------------|
| `reject_line_number_comments` | deny | Comments must not reference line numbers (e.g. "line 42", "L123", "lines 10-20") |
| `no_pragma_trailing_comments` | deny | Pragma statements should stand alone without trailing comments |
| `preserve_explicatory_comments` | ask | Don't remove existing meaningful comments |
| `reject_redundant_comments` | deny | No "increment x by 1" style comments that repeat what code says |
| `require_backticks_in_docstrings` | deny | Code references in docstrings must be wrapped in backticks |

### Code pattern rules

| Rule | Action | Description |
|------|--------|-------------|
| `prefer_assert_never` | ask | Use `assert_never()` instead of `# pragma: no branch` |
| `prefer_union_isinstance` | deny | Use `isinstance(x, A \| B)` not `isinstance(x, (A, B))` |
| `reject_stacklevel_in_warnings` | deny | Don't use `stacklevel` in `warnings.warn()` |
| `require_refactor_for_moves` | deny | Use ast-grep/LSP/IDE for renames and moves |
| `require_empty_snapshots` | deny | Write `snapshot()` empty, run `pytest --inline-snapshot=create` |

### Tool interception rules

| Rule | Action | Description |
|------|--------|-------------|
| `require_subagent_for_research` | deny | Use Task tool (subagents) for research, not direct WebSearch/WebFetch |
| `prefer_git_stash_over_checkout` | deny | Don't `git checkout <file>` - use `git stash` to avoid losing work |
| `warn_cassette_removal` | ask | Warn before deleting cassette files; use `--record-mode=rewrite` instead |

## Glossary

- **Action**: Rule outcome - `allow` (skip check), `deny` (reject edit), or `ask` (human confirmation)
- **PreToolUse hook**: Claude Code hook that runs before a tool executes
- **Static rules**: Fast regex/AST checks in `checks.py`
- **LLM review**: Fallback using pydantic-ai agent for nuanced cases
- **Violation**: Rule breach containing rule_name, message, and action
- **Cassette files**: Recorded HTTP interactions for test playback (VCR/pytest-recording pattern)
- **inline-snapshot**: pytest plugin for snapshot testing
