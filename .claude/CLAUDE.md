# vibeguard

Claude Code hook that enforces coding conventions used when developing **pydantic-ai** (Pydantic's open-source agents framework).

## Review approaches

| Approach | Type | External tokens | Best for |
|----------|------|-----------------|----------|
| **AST mode** | PreToolUse hook | Low (fallback only) | Real-time enforcement |
| **Agentic mode** | PreToolUse hook | Medium (always LLM) | Flexible interpretation |
| **/pydantic-review skill** | On-demand skill | Zero | End-of-session review |

### AST mode (default)
Deterministic linting via regex/AST. Fast, no tokens unless fallback LLM review needed. Requires explicit patterns for each rule.

### Agentic mode
LLM agent reviews edits based on rule descriptions in config. More flexible - doesn't need exhaustive patterns. Just describe the rule and the agent enforces it via hooks.

### /pydantic-review skill
On-demand review using a fresh subagent. Run `/pydantic-review <files>` to check edits objectively. The subagent is not biased by having made the edits. Supports Python LSP if configured.

## Configuration

Set mode via env var:
```bash
VIBEGUARD_MODE=ast|agentic
```

Set LLM model for agentic mode:
```bash
VIBEGUARD_MODEL=openai:gpt-5-mini
```

## Rules

Rules are defined in `config.py`. Each rule has:
- `enabled`: bool
- `action`: `allow` | `deny` | `ask`
- `description`: used by agentic mode

### Comment rules

| Rule | Action | Description |
|------|--------|-------------|
| `reject_line_number_comments` | deny | No line number references in comments |
| `no_pragma_trailing_comments` | deny | Pragmas stand alone |
| `preserve_explicatory_comments` | ask | Don't remove meaningful comments |
| `reject_redundant_comments` | deny | No "increment x by 1" style |
| `require_backticks_in_docstrings` | deny | Code refs in docstrings need backticks |

### Code pattern rules

| Rule | Action | Description |
|------|--------|-------------|
| `prefer_assert_never` | ask | Use `assert_never()` not `# pragma: no branch` |
| `prefer_union_isinstance` | deny | Use `isinstance(x, A \| B)` not tuple |
| `reject_stacklevel_in_warnings` | deny | No `stacklevel` in `warnings.warn()` |
| `require_refactor_for_moves` | deny | Use ast-grep/LSP for renames |
| `require_empty_snapshots` | deny | Empty `snapshot()`, run `--inline-snapshot=create` |

### Tool interception rules

| Rule | Action | Description |
|------|--------|-------------|
| `require_subagent_for_research` | deny | Use Task tool for research |
| `prefer_git_stash_over_checkout` | deny | Don't `git checkout <file>` |
| `warn_cassette_removal` | ask | Warn before deleting cassettes |

## Architecture

```
src/vibeguard/
├── config.py          # Rule configs and VibeguardConfig
├── rules.py           # Rule base class and Violation
├── modes/
│   ├── base.py        # BaseReviewer interface
│   ├── ast.py         # AST/regex mode
│   ├── agentic.py     # LLM agent mode
│   └── stop_hook.py   # Helper functions for /review skill
├── checks/
│   ├── comments.py    # Comment rules
│   ├── patterns.py    # Code pattern rules
│   └── bash.py        # Bash command rules
└── guardian.py        # CLI entrypoint

.claude/skills/pydantic-review/
└── SKILL.md           # /pydantic-review skill definition
```

## Glossary

- **Action**: Rule outcome - `allow`, `deny`, or `ask`
- **PreToolUse**: Hook that runs before Edit/Write/Bash tools execute
- **Skill**: Claude Code feature that spawns a subagent with specific instructions
- **Violation**: Rule breach with rule_name, message, action
- **Cassette**: Recorded HTTP interactions for test playback
- **inline-snapshot**: pytest plugin for snapshot testing
