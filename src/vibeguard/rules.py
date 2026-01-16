"""Base rule class and violation model."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from .config import Action, RuleConfig


@dataclass
class Violation:
    """Represents a rule violation detected in a code edit."""

    rule_name: str
    message: str
    action: Action


class Rule(ABC):
    """Base class for all vibeguard rules."""

    name: str
    description: str

    def __init__(self, config: RuleConfig):
        self.config = config

    @property
    def enabled(self) -> bool:
        return self.config.enabled

    @property
    def action(self) -> Action:
        return self.config.action

    @abstractmethod
    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        """
        Check if an edit violates this rule.

        Args:
            before: Original file content (None if new file)
            after: Proposed new file content
            file_path: Path to the file being edited

        Returns:
            Violation if rule is violated, None otherwise
        """
        ...

    def make_violation(self, message: str) -> Violation:
        """Helper to create a Violation with this rule's config."""
        return Violation(
            rule_name=self.name,
            message=message,
            action=self.action,
        )
