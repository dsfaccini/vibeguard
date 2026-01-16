"""Configuration model for vibeguard rules."""

from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, Field

Action = Literal["allow", "deny", "ask"]


class RuleConfig(BaseModel):
    """Configuration for a single rule."""

    enabled: bool = True
    action: Action = "deny"


class VibeguardConfig(BaseModel):
    """
    Configuration for all vibeguard rules.

    Each rule can be enabled/disabled and configured with an action:
    - "allow": Skip this check entirely
    - "deny": Reject edits that violate this rule
    - "ask": Ask for human confirmation when rule is violated
    """

    # Comment rules
    reject_line_number_comments: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Reject comments that reference specific line numbers",
    )
    no_pragma_trailing_comments: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Don't add comments after pragma statements",
    )
    preserve_explicatory_comments: RuleConfig = Field(
        default_factory=lambda: RuleConfig(action="ask"),
        description="Don't remove existing explicatory comments",
    )
    reject_redundant_comments: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Reject redundant single-line comments describing self-explanatory code",
    )
    require_backticks_in_docstrings: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Require backticks around code references in docstrings",
    )

    # Code pattern rules
    prefer_assert_never: RuleConfig = Field(
        default_factory=lambda: RuleConfig(action="ask"),
        description="Prefer exhaustive elif/match with assert_never over pragma: no branch",
    )
    prefer_union_isinstance: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Prefer isinstance(x, A | B) over isinstance(x, (A, B))",
    )
    require_refactor_for_moves: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Require ast-grep or IDE refactor tools for moving/deleting functions",
    )
    reject_stacklevel_in_warnings: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Don't use stacklevel parameter in warnings.warn()",
    )

    # Tool interception rules (not file-diff based)
    require_subagent_for_research: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Require using subagents for research instead of direct WebSearch",
    )
    require_git_status_before_checkout: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Require git status before git checkout <file>",
    )
    prefer_git_stash_over_checkout: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Prefer git stash over git checkout <file> to avoid nuking work",
    )
    require_empty_snapshots: RuleConfig = Field(
        default_factory=RuleConfig,
        description="Require empty snapshots; use --inline-snapshot=create to fill",
    )
    warn_cassette_removal: RuleConfig = Field(
        default_factory=lambda: RuleConfig(action="ask"),
        description="Warn before removing cassette files; use --record-mode=rewrite instead",
    )

    # LLM model for soft checks
    llm_model: str = Field(
        default="openai:gpt-4.1-mini",
        description="LLM model to use for nuanced checks",
    )

    @classmethod
    def from_env(cls) -> VibeguardConfig:
        """Load config from environment variables with sensible defaults."""
        config = cls()

        if model := os.getenv("VIBEGUARD_MODEL"):
            config.llm_model = model

        return config
