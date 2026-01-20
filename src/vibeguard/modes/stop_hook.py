"""Stop hook / skill review mode for vibeguard.

This mode is designed to be used as a Claude Code skill (`/review`)
that spawns a fresh subagent to review edits objectively.

The subagent approach ensures the reviewer is not biased by the
context of having made the edits themselves.
"""

from __future__ import annotations


def build_review_rules() -> str:
    """Build the rules text for the review subagent."""
    return """
## Rules to Check

### Comment Rules
1. **No line number references**: Comments must not reference line numbers (e.g. "line 42", "L123", "lines 10-20")
2. **No pragma trailing comments**: Pragma statements should stand alone without trailing comments
3. **Preserve meaningful comments**: Don't remove existing explicatory comments
4. **No redundant comments**: Avoid "increment x by 1" style comments that repeat what code says
5. **Backticks in docstrings**: Code references in docstrings must be wrapped in backticks

### Code Pattern Rules
6. **Use assert_never**: Prefer `assert_never()` over `# pragma: no branch`
7. **Union isinstance**: Use `isinstance(x, A | B)` not `isinstance(x, (A, B))`
8. **No stacklevel**: Don't use `stacklevel` in `warnings.warn()` calls
9. **Refactor for moves**: Use ast-grep/LSP/IDE for renames and moves
10. **Empty snapshots**: Write `snapshot()` empty, run `pytest --inline-snapshot=create`
"""


def build_subagent_prompt(files: list[str]) -> str:
    """
    Build the prompt for the review subagent.

    Args:
        files: List of file paths that were edited
    """
    files_list = '\n'.join(f'- {f}' for f in files)
    rules = build_review_rules()

    return f"""You are a code reviewer checking for vibeguard rule violations.

## Files to Review
{files_list}

{rules}

## Instructions

1. Read each file listed above
2. Check for violations of the rules above
3. Focus on NEW code, not pre-existing patterns
4. Report violations in this format:

```
**Violation Found**
- File: <path>
- Line: <number>
- Rule: <rule name>
- Code: `<problematic code>`
- Fix: <suggested fix>
```

If no violations are found, respond with:
"All files pass vibeguard review."
"""


def get_skill_instructions() -> str:
    """
    Get instructions for using the /review skill.

    This is called when the skill is loaded to explain how it works.
    """
    return """
## /review Skill

This skill spawns a fresh subagent to review all edits made in this conversation.

**Why a subagent?**
- Fresh perspective (not biased by having made the edits)
- More focused on rule enforcement
- Objective review

**Usage:**
1. Make your edits
2. Run `/review`
3. A subagent will check all edited files against vibeguard rules
4. Fix any violations reported

The subagent checks for common issues like:
- Line number references in comments
- Redundant comments
- Missing backticks in docstrings
- Tuple isinstance syntax
- And more...
"""
