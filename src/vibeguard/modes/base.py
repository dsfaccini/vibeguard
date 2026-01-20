"""Base reviewer interface for all modes."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel

from ..config import Action, VibeguardConfig


class EditReview(BaseModel):
    """Result of reviewing an edit."""

    decision: Action
    reason: str


class BaseReviewer(ABC):
    """Abstract base class for all review modes."""

    def __init__(self, config: VibeguardConfig):
        self.config = config

    @abstractmethod
    def review(self, hook_input: dict[str, Any]) -> EditReview | None:
        """
        Review a hook input and return a decision.

        Args:
            hook_input: The hook input from Claude Code (tool_name, tool_input, etc.)

        Returns:
            EditReview with decision and reason, or None to allow by default
        """
        ...

    def make_hook_output(self, review: EditReview) -> dict[str, Any]:
        """Format review as Claude Code hook output."""
        return {
            'hookSpecificOutput': {
                'hookEventName': 'PreToolUse',
                'permissionDecision': review.decision,
                'permissionDecisionReason': review.reason,
            }
        }
