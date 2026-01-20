# Next Steps: Custom Rules Support

Currently all rules are hardcoded for pydantic-ai development. To make vibeguard useful for other projects, users should be able to provide their own rules file.

## Proposed Design

Users create a Python file with their rules using the `Rule` base class:

```python
# my_rules.py
from vibeguard.rules import Rule, Violation
from vibeguard.config import RuleConfig
import re

class NoPrintStatementsRule(Rule):
    """Don't use print() - use logging instead."""

    name = 'no_print_statements'
    description = "Don't use print() statements"

    PATTERN = re.compile(r'\bprint\s*\(')

    def check(self, before: str | None, after: str, file_path: str) -> Violation | None:
        if not file_path.endswith('.py'):
            return None

        before_lines = set((before or '').splitlines())
        for i, line in enumerate(after.splitlines(), 1):
            if line in before_lines:
                continue
            if self.PATTERN.search(line):
                return self.make_violation(
                    f'Line {i}: print() statement found. Use logging instead.'
                )
        return None


# Export rules dict (same format as ALL_RULES)
RULES = {
    'no_print_statements': NoPrintStatementsRule,
}
```

Then pass it to vibeguard:

```bash
# Via environment variable
export VIBEGUARD_RULES=/path/to/my_rules.py
python -m vibeguard.guardian

# Or in the hook command
{
  "command": "VIBEGUARD_RULES=.claude/rules.py python -m vibeguard.guardian"
}
```

## Implementation Steps

1. **Add `VIBEGUARD_RULES` env var** - Path to custom rules file
2. **Dynamic import** - Load the rules module at runtime
3. **Merge rules** - Combine custom rules with built-in rules (or replace entirely)
4. **Update skill** - Support custom rules in `/pydantic-review`

## File Changes

- `src/vibeguard/config.py` - Add `rules_file` config and loader
- `src/vibeguard/checks/__init__.py` - Support loading external rules
- `src/vibeguard/guardian.py` - Load rules from env var

## Options

```bash
# Use only custom rules
export VIBEGUARD_RULES=/path/to/my_rules.py
export VIBEGUARD_BUILTIN_RULES=false

# Merge custom + built-in (default)
export VIBEGUARD_RULES=/path/to/my_rules.py

# Use only built-in rules (current behavior)
# (no VIBEGUARD_RULES set)
```
