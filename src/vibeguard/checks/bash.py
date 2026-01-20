"""Bash command rules for vibeguard."""

from __future__ import annotations

import re

from ..config import VibeguardConfig
from ..modes.base import EditReview


def check_bash_command(config: VibeguardConfig, command: str) -> EditReview | None:
    """Check bash commands for dangerous patterns."""
    # Detect git checkout <file> patterns (not branch checkouts)
    git_checkout_file = re.search(
        r'\bgit\s+checkout\s+(?:HEAD\s+)?(?:--\s+)?(\S+)',
        command,
    )

    if git_checkout_file:
        target = git_checkout_file.group(1)
        # Skip if it looks like a branch name
        if target in {'main', 'master', 'develop', 'dev', '-b', '-B', '--track'}:
            return None
        if target.startswith('-'):
            return None

        stash_rule = config.prefer_git_stash_over_checkout
        if stash_rule.enabled:
            return EditReview(
                decision=stash_rule.action,
                reason=(
                    f'Detected `git checkout` targeting file: {target}\n\n'
                    'This will discard ALL local changes to this file, including '
                    'work from this session that you may not have committed.\n\n'
                    'Safer alternatives:\n'
                    f'1. Run `git status` first to see what changes exist\n'
                    f'2. Run `git diff {target}` to review what will be lost\n'
                    '3. Use `git stash` to save changes before discarding\n'
                    '4. If you only want to undo YOUR changes, be more surgical'
                ),
            )

    # Detect rm commands targeting cassette files
    cassette_rule = config.warn_cassette_removal
    if cassette_rule.enabled:
        rm_match = re.search(r'\brm\s+(?:-[rf]+\s+)?(.+)', command)
        if rm_match:
            targets = rm_match.group(1)
            cassette_patterns = [
                r'cassettes?[/\s]',
                r'fixtures?[/\s].*cassettes?',
                r'vcr[/_]cassettes?',
                r'recordings?[/\s]',
                r'\.yaml\b.*cassette',
                r'\.json\b.*cassette',
            ]
            for pattern in cassette_patterns:
                if re.search(pattern, targets, re.IGNORECASE):
                    return EditReview(
                        decision=cassette_rule.action,
                        reason=(
                            f'Detected removal of cassette file(s): {targets.strip()}\n\n'
                            'Cassette files store recorded HTTP interactions for tests. '
                            'Removing them requires re-recording, which may have side effects.\n\n'
                            'If you want to update the recording, use:\n'
                            '  pytest --record-mode=rewrite <test_file>\n\n'
                            "Only remove cassettes if you're also removing the corresponding test."
                        ),
                    )

    return None


def check_research_tool(config: VibeguardConfig, tool_name: str) -> EditReview | None:
    """Check if research tools should be blocked."""
    if tool_name not in {'WebSearch', 'WebFetch'}:
        return None

    rule_config = config.require_subagent_for_research
    if rule_config.enabled:
        return EditReview(
            decision=rule_config.action,
            reason=(
                f'Direct {tool_name} usage detected.\n'
                'Use a subagent (Task tool) for research tasks instead of '
                'searching directly. Subagents provide better context management '
                'and allow the research to be done more thoroughly.'
            ),
        )

    return None
