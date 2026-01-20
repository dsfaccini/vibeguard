"""Agentic review mode for vibeguard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic_ai import Agent

from ..config import VibeguardConfig
from .base import BaseReviewer, EditReview


def _guess_language(path: str) -> str | None:
    ext = Path(path).suffix.lower()
    return {
        '.py': 'python',
        '.ts': 'typescript',
        '.tsx': 'tsx',
        '.js': 'javascript',
        '.jsx': 'jsx',
    }.get(ext)


def _build_rules_text(config: VibeguardConfig) -> str:
    """Build rules text from enabled rule descriptions."""
    rules: list[str] = []

    # Gather all rule configs and their descriptions
    rule_fields = [
        ('reject_line_number_comments', 'Comments should not reference specific line numbers'),
        ('no_pragma_trailing_comments', 'Pragma statements should stand alone without trailing comments'),
        ('preserve_explicatory_comments', "Don't remove existing explicatory comments"),
        ('reject_redundant_comments', 'Comments should add value, not repeat what code already says'),
        ('require_backticks_in_docstrings', 'Code references in docstrings should be wrapped in backticks'),
        ('prefer_assert_never', 'Use exhaustive branching with assert_never instead of pragma: no branch'),
        ('prefer_union_isinstance', 'Use isinstance(x, A | B) instead of isinstance(x, (A, B))'),
        ('reject_stacklevel_in_warnings', "Don't use stacklevel in warnings.warn() calls"),
        ('require_refactor_for_moves', 'Use ast-grep or IDE refactor tools when moving or deleting functions/classes'),
        ('require_empty_snapshots', 'Write empty snapshots and use --inline-snapshot=create to fill them'),
        ('require_subagent_for_research', 'Use subagents for research instead of direct WebSearch/WebFetch'),
        ('prefer_git_stash_over_checkout', 'Prefer git stash over git checkout <file> to avoid losing work'),
        ('warn_cassette_removal', 'Warn before removing cassette files'),
    ]

    for name, description in rule_fields:
        rule_config = getattr(config, name, None)
        if rule_config and rule_config.enabled:
            action = rule_config.action
            rules.append(f'- [{action.upper()}] {description}')

    return '\n'.join(rules) if rules else '- General code quality and safety'


class AgenticReviewer(BaseReviewer):
    """
    LLM-based reviewer using rule descriptions.

    This mode sends the diff to an LLM agent with the rule descriptions
    as context. The LLM interprets and enforces the rules without
    explicit pattern matching.
    """

    def __init__(self, config: VibeguardConfig):
        super().__init__(config)
        self._agent = self._create_agent()

    def _create_agent(self) -> Agent[None, EditReview]:
        rules_text = _build_rules_text(self.config)

        system_prompt = (
            'You are a strict code review gate enforcing project conventions.\n\n'
            'Your job is to review file edits and decide whether to:\n'
            '- ALLOW: Safe edit that follows conventions\n'
            '- DENY: Edit violates rules or is unsafe\n'
            '- ASK: Uncertain, need human confirmation\n\n'
            '## Rules to enforce\n\n'
            f'{rules_text}\n\n'
            '## Guidelines\n\n'
            '- Focus on NEW changes, not pre-existing code\n'
            '- Be strict but not pedantic\n'
            "- When in doubt, use 'ask' for human confirmation\n"
            '- Provide short, concrete, actionable reasons\n'
        )

        return Agent(
            self.config.llm_model,
            system_prompt=system_prompt,
            output_type=EditReview,
        )

    def review(self, hook_input: dict[str, Any]) -> EditReview | None:
        tool_input: dict[str, Any] = hook_input.get('tool_input') or {}
        file_path: str | None = tool_input.get('file_path') or tool_input.get('path')
        content_after: str | None = (
            tool_input.get('content') or tool_input.get('new_content') or tool_input.get('file_content')
        )

        if not file_path or content_after is None:
            return None

        path = Path(file_path)
        content_before: str | None = None

        if path.exists() and path.is_file():
            try:
                content_before = path.read_text(encoding='utf-8')
            except Exception:
                content_before = None

        try:
            return self._run_review(
                file_path=file_path,
                language=_guess_language(file_path),
                content_before=content_before,
                content_after=content_after,
                tool_name=hook_input.get('tool_name', 'Edit'),
            )
        except Exception:
            return None

    def _run_review(
        self,
        file_path: str,
        language: str | None,
        content_before: str | None,
        content_after: str,
        tool_name: str,
    ) -> EditReview:
        before_snippet = (content_before or '')[:4000]
        after_snippet = content_after[:4000]

        prompt = (
            f'## Edit Review\n\n'
            f'**File:** {file_path}\n'
            f'**Language:** {language or "unknown"}\n'
            f'**Tool:** {tool_name}\n\n'
            '### Before (existing content)\n'
            '```\n'
            f'{before_snippet}\n'
            '```\n\n'
            '### After (proposed content)\n'
            '```\n'
            f'{after_snippet}\n'
            '```\n\n'
            'Review this edit against the rules. Return your decision.'
        )

        result = self._agent.run_sync(prompt)
        return result.output
