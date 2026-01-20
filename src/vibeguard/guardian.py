#!/usr/bin/env python3
"""
Claude Code hook: gate file edits with configurable rules.

Usage:
  1. Install vibeguard: uv pip install -e .
  2. Add to .claude/settings.json:

     {
       "hooks": {
         "PreToolUse": [
           {
             "matcher": "Edit|Write|MultiEdit|WebSearch|WebFetch|Bash",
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

Modes:
  - ast (default): Fast deterministic checks with LLM fallback
  - agentic: LLM reviews based on rule descriptions

Set mode via VIBEGUARD_MODE env var.

For end-of-turn review, use the /review skill instead.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, Literal

from .checks.bash import check_bash_command, check_research_tool
from .config import VibeguardConfig
from .modes import AgenticReviewer, ASTReviewer
from .modes.base import BaseReviewer, EditReview

Mode = Literal['ast', 'agentic']


def get_mode() -> Mode:
    """Get the review mode from environment."""
    mode = os.getenv('VIBEGUARD_MODE', 'ast').lower()
    if mode == 'agentic':
        return 'agentic'
    return 'ast'


def get_reviewer(config: VibeguardConfig, mode: Mode) -> BaseReviewer:
    """Create the appropriate reviewer for the mode."""
    if mode == 'agentic':
        return AgenticReviewer(config)
    return ASTReviewer(config)


def make_hook_output(review: EditReview) -> dict[str, Any]:
    return {
        'hookSpecificOutput': {
            'hookEventName': 'PreToolUse',
            'permissionDecision': review.decision,
            'permissionDecisionReason': review.reason,
        }
    }


def main() -> int:
    try:
        hook_input: dict[str, Any] = json.load(sys.stdin)
    except Exception:
        print('{}', end='')
        return 0

    tool_name = hook_input.get('tool_name')
    if tool_name not in {'Edit', 'Write', 'MultiEdit', 'WebSearch', 'WebFetch', 'Bash'}:
        print('{}', end='')
        return 0

    config = VibeguardConfig.from_env()
    mode = get_mode()

    # Handle Bash command interceptions
    if tool_name == 'Bash':
        tool_input: dict[str, Any] = hook_input.get('tool_input') or {}
        command: str = tool_input.get('command', '')
        review = check_bash_command(config, command)
        if review:
            json.dump(make_hook_output(review), sys.stdout)
            return 0
        print('{}', end='')
        return 0

    # Handle research tool interceptions
    if tool_name in {'WebSearch', 'WebFetch'}:
        review = check_research_tool(config, tool_name)
        if review:
            json.dump(make_hook_output(review), sys.stdout)
            return 0
        print('{}', end='')
        return 0

    # File edit review
    reviewer = get_reviewer(config, mode)

    try:
        review = reviewer.review(hook_input)
    except Exception:
        print('{}', end='')
        return 0

    if review is None:
        print('{}', end='')
        return 0

    if review.decision not in {'allow', 'deny', 'ask'}:
        review.decision = 'allow'

    json.dump(make_hook_output(review), sys.stdout)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
