# vibeguard

Claude Code hooks and skills that enforce coding conventions used when developing [pydantic-ai](https://github.com/pydantic/pydantic-ai).

## Installation

```bash
uv pip install -e /path/to/vibeguard
```

## Setup Options

### Option 1: PreToolUse Hook (Real-time enforcement)

Reviews edits before they're applied. Add to your project's `.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit|Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python -m vibeguard.guardian",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

Set mode and model via environment variables:

```bash
# AST mode (default) - fast deterministic checks, LLM fallback for edge cases
export VIBEGUARD_MODE=ast

# Agentic mode - LLM reviews every edit based on rule descriptions
export VIBEGUARD_MODE=agentic

# Model for LLM reviews (defaults to openai:gpt-4.1-mini)
export VIBEGUARD_MODEL=openai:gpt-4.1-mini
# or: anthropic:claude-haiku-4-5, google:gemini-2.0-flash, etc.
```

### API Keys

Vibeguard uses [pydantic-ai](https://github.com/pydantic/pydantic-ai) which reads API keys from standard environment variables:

```bash
# For OpenAI models
export OPENAI_API_KEY=sk-...

# For Anthropic models
export ANTHROPIC_API_KEY=sk-ant-...

# For Google models
export GOOGLE_API_KEY=...
```

You can set these in your shell profile or in the hook command itself:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit|Bash",
        "hooks": [
          {
            "type": "command",
            "command": "VIBEGUARD_MODEL=anthropic:claude-haiku-4-5 python -m vibeguard.guardian",
            "timeout": 10
          }
        ]
      }
    ]
  }
}
```

### Option 2: /pydantic-review Skill (On-demand review)

Reviews all staged/unstaged files using a fresh subagent that isn't biased by having made the edits.

Copy the skill to your project:

```bash
mkdir -p /path/to/your-project/.claude/skills
cp -r /path/to/vibeguard/.claude/skills/pydantic-review /path/to/your-project/.claude/skills/
```

Then run `/pydantic-review` in Claude Code to review all changed files.

### Option 3: Stop Hook Reminder

Add a reminder to run the review skill at the end of each turn:

```json
{
  "hooks": {
    "Stop": [
      {
        "type": "command",
        "command": "echo '\\n[Reminder] Run /pydantic-review before committing'"
      }
    ]
  }
}
```

### Option 4: Combined Setup

Use both PreToolUse hooks for real-time enforcement and the skill for final review:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit|Bash",
        "hooks": [
          {
            "type": "command",
            "command": "python -m vibeguard.guardian",
            "timeout": 10
          }
        ]
      }
    ],
    "Stop": [
      {
        "type": "command",
        "command": "echo '\\n[Reminder] Run /pydantic-review before committing'"
      }
    ]
  }
}
```

## Rules Enforced

### Comment Rules

| Rule | Description |
|------|-------------|
| No line number references | Comments must not reference line numbers |
| No pragma trailing comments | Pragma statements should stand alone |
| Preserve meaningful comments | Don't remove existing explicatory comments |
| No redundant comments | Avoid comments that just repeat what code says |
| Backticks in docstrings | Code references in docstrings need backticks |

### Code Pattern Rules

| Rule | Description |
|------|-------------|
| Use `assert_never` | Prefer `assert_never()` over `# pragma: no branch` |
| Union isinstance | Use `isinstance(x, A \| B)` not `isinstance(x, (A, B))` |
| No stacklevel | Don't use `stacklevel` in `warnings.warn()` |
| Refactor for moves | Use ast-grep/LSP/IDE for renames and moves |
| Empty snapshots | Write `snapshot()` empty, run `pytest --inline-snapshot=create` |

### Tool Interception Rules

| Rule | Description |
|------|-------------|
| Subagent for research | Use Task tool for WebSearch/WebFetch |
| Prefer git stash | Don't `git checkout <file>` to discard changes |
| Warn cassette removal | Confirm before deleting test cassettes |

## Development

```bash
make install   # Install dependencies
make format    # Format code
make lint      # Run linter
make typecheck # Run type checker
make all       # All of the above
```
