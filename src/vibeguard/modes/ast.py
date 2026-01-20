"""AST-based review mode for vibeguard."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic_ai import Agent

from ..checks import ALL_RULES
from ..config import VibeguardConfig
from ..rules import Rule, Violation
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


def _build_system_prompt(config: VibeguardConfig) -> str:
    """Build system prompt including active rule descriptions."""
    rules_desc: list[str] = []
    for name, rule_cls in ALL_RULES.items():
        rule_config = getattr(config, name, None)
        if rule_config and rule_config.enabled:
            rules_desc.append(f'- {rule_cls.description}')

    rules_text = '\n'.join(rules_desc) if rules_desc else '- General code quality'

    return (
        'You are a strict code review gate in front of an automated coding agent.\n\n'
        'Goals:\n'
        '- Enforce project conventions and safety rules.\n'
        '- Reject edits that rename or move definitions without using proper refactor tools.\n'
        '- When in doubt, return decision="ask" so a human can confirm.\n\n'
        'Active rules to enforce:\n'
        f'{rules_text}\n\n'
        'Decision guidelines:\n'
        '- decision must be one of: "allow", "deny", "ask".\n'
        '- reason must be short, concrete, and actionable.\n'
    )


class ASTReviewer(BaseReviewer):
    """
    AST-based reviewer using static rules with LLM fallback.

    This is the default mode - fast deterministic checks with LLM
    for nuanced cases.
    """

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

        # Run static rules
        try:
            violations = self._run_static_rules(
                before=content_before,
                after=content_after,
                file_path=file_path,
            )
            if violations:
                review = self._aggregate_violations(violations)
                if review:
                    return review
        except Exception:
            pass

        # LLM fallback
        try:
            return self._run_llm_review(
                file_path=file_path,
                language=_guess_language(file_path),
                content_before=content_before,
                content_after=content_after,
                tool_name=hook_input.get('tool_name', 'Edit'),
                permission_mode=hook_input.get('permission_mode'),
            )
        except Exception:
            return None

    def _run_static_rules(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> list[Violation]:
        """Run all enabled static rules and collect violations."""
        violations: list[Violation] = []

        for name, rule_cls in ALL_RULES.items():
            rule_config = getattr(self.config, name, None)
            if not rule_config or not rule_config.enabled:
                continue

            rule: Rule = rule_cls(rule_config)
            violation = rule.check(before, after, file_path)
            if violation:
                violations.append(violation)

        return violations

    def _aggregate_violations(self, violations: list[Violation]) -> EditReview | None:
        """Aggregate multiple violations into a single decision."""
        if not violations:
            return None

        # Any "deny" takes precedence
        deny_violations = [v for v in violations if v.action == 'deny']
        if deny_violations:
            reasons = [f'[{v.rule_name}] {v.message}' for v in deny_violations]
            return EditReview(
                decision='deny',
                reason='\n\n'.join(reasons),
            )

        # Otherwise "ask" for all violations
        ask_violations = [v for v in violations if v.action == 'ask']
        if ask_violations:
            reasons = [f'[{v.rule_name}] {v.message}' for v in ask_violations]
            return EditReview(
                decision='ask',
                reason='\n\n'.join(reasons),
            )

        return None

    def _run_llm_review(
        self,
        file_path: str,
        language: str | None,
        content_before: str | None,
        content_after: str,
        tool_name: str,
        permission_mode: str | None,
    ) -> EditReview:
        """Run LLM-based review for nuanced cases."""
        agent = Agent(
            self.config.llm_model,
            system_prompt=_build_system_prompt(self.config),
            output_type=EditReview,
        )

        before_snippet = (content_before or '')[:4000]
        after_snippet = content_after[:4000]

        prompt = (
            'You are reviewing a single-file edit from an automated coding agent.\n\n'
            f'Context:\n'
            f'- File: {file_path}\n'
            f'- Language: {language or "unknown"}\n'
            f'- Tool: {tool_name}\n'
            f'- Permission mode: {permission_mode or "default"}\n\n'
            'OLD CONTENT (possibly truncated):\n'
            '==== OLD START ====\n'
            f'{before_snippet}\n'
            '==== OLD END ====\n\n'
            'NEW CONTENT (proposed file content, possibly truncated):\n'
            '==== NEW START ====\n'
            f'{after_snippet}\n'
            '==== NEW END ====\n\n'
            'Evaluate:\n'
            '- Does the edit look coherent and safe?\n'
            '- Does it follow typical style and conventions for the language?\n'
            '- Is it obviously breaking public APIs or renaming things in a reckless way?\n'
            '- Would you let this change be applied automatically, or should a human confirm first?\n\n'
            'Return only an EditReview object with:\n'
            '- decision="allow" if you would be comfortable applying this automatically.\n'
            '- decision="ask" if it is probably okay but you want a human to confirm.\n'
            '- decision="deny" if it is risky, low-quality, or clearly violates conventions.\n'
            'Be strict but not pedantic.\n'
        )

        result = agent.run_sync(prompt)
        return result.output
