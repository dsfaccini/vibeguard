#!/usr/bin/env python3
"""
Claude Code PreToolUse hook: gate file edits with configurable rules + LLM review.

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

This script:
  - Runs on every Edit/Write/MultiEdit tool call.
  - Runs configurable static rules to detect violations.
  - Falls back to LLM review for nuanced cases.
  - Fail-open design: if anything goes wrong, allow the edit.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic_ai import Agent

from .checks import ALL_RULES
from .config import Action, VibeguardConfig
from .rules import Rule, Violation


class EditReview(BaseModel):
    decision: Action
    reason: str


def build_system_prompt(config: VibeguardConfig) -> str:
    """Build system prompt including active rule descriptions."""
    rules_desc = []
    for name, rule_cls in ALL_RULES.items():
        rule_config = getattr(config, name, None)
        if rule_config and rule_config.enabled:
            rules_desc.append(f"- {rule_cls.description}")

    rules_text = "\n".join(rules_desc) if rules_desc else "- General code quality"

    return (
        "You are a strict code review gate in front of an automated coding agent.\n\n"
        "Goals:\n"
        "- Enforce project conventions and safety rules.\n"
        "- Reject edits that rename or move definitions without using proper refactor tools.\n"
        "- When in doubt, return decision=\"ask\" so a human can confirm.\n\n"
        "Active rules to enforce:\n"
        f"{rules_text}\n\n"
        "Decision guidelines:\n"
        "- decision must be one of: \"allow\", \"deny\", \"ask\".\n"
        "- reason must be short, concrete, and actionable.\n"
    )


def guess_language(path: str) -> str | None:
    ext = Path(path).suffix.lower()
    return {
        ".py": "python",
        ".ts": "typescript",
        ".tsx": "tsx",
        ".js": "javascript",
        ".jsx": "jsx",
    }.get(ext)


def run_static_rules(
    config: VibeguardConfig,
    before: str | None,
    after: str,
    file_path: str,
) -> list[Violation]:
    """Run all enabled static rules and collect violations."""
    violations: list[Violation] = []

    for name, rule_cls in ALL_RULES.items():
        rule_config = getattr(config, name, None)
        if not rule_config or not rule_config.enabled:
            continue

        rule: Rule = rule_cls(rule_config)
        violation = rule.check(before, after, file_path)
        if violation:
            violations.append(violation)

    return violations


def run_llm_review(
    config: VibeguardConfig,
    file_path: str,
    language: str | None,
    content_before: str | None,
    content_after: str,
    tool_name: str,
    permission_mode: str | None,
) -> EditReview:
    """Run LLM-based review for nuanced cases."""
    agent: Agent[None, EditReview] = Agent(
        config.llm_model,
        system_prompt=build_system_prompt(config),
    )

    before_snippet = (content_before or "")[:4000]
    after_snippet = content_after[:4000]

    prompt = (
        "You are reviewing a single-file edit from an automated coding agent.\n\n"
        f"Context:\n"
        f"- File: {file_path}\n"
        f"- Language: {language or 'unknown'}\n"
        f"- Tool: {tool_name}\n"
        f"- Permission mode: {permission_mode or 'default'}\n\n"
        "OLD CONTENT (possibly truncated):\n"
        "==== OLD START ====\n"
        f"{before_snippet}\n"
        "==== OLD END ====\n\n"
        "NEW CONTENT (proposed file content, possibly truncated):\n"
        "==== NEW START ====\n"
        f"{after_snippet}\n"
        "==== NEW END ====\n\n"
        "Evaluate:\n"
        "- Does the edit look coherent and safe?\n"
        "- Does it follow typical style and conventions for the language?\n"
        "- Is it obviously breaking public APIs or renaming things in a reckless way?\n"
        "- Would you let this change be applied automatically, or should a human confirm first?\n\n"
        "Return only an EditReview object with:\n"
        "- decision=\"allow\" if you would be comfortable applying this automatically.\n"
        "- decision=\"ask\" if it is probably okay but you want a human to confirm.\n"
        "- decision=\"deny\" if it is risky, low-quality, or clearly violates conventions.\n"
        "Be strict but not pedantic.\n"
    )

    result = agent.run_sync(prompt, result_type=EditReview)
    return result.data


def aggregate_violations(violations: list[Violation]) -> EditReview | None:
    """Aggregate multiple violations into a single decision."""
    if not violations:
        return None

    # Any "deny" takes precedence
    deny_violations = [v for v in violations if v.action == "deny"]
    if deny_violations:
        reasons = [f"[{v.rule_name}] {v.message}" for v in deny_violations]
        return EditReview(
            decision="deny",
            reason="\n\n".join(reasons),
        )

    # Otherwise "ask" for all violations
    ask_violations = [v for v in violations if v.action == "ask"]
    if ask_violations:
        reasons = [f"[{v.rule_name}] {v.message}" for v in ask_violations]
        return EditReview(
            decision="ask",
            reason="\n\n".join(reasons),
        )

    return None


def make_hook_output(review: EditReview) -> dict[str, Any]:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": review.decision,
            "permissionDecisionReason": review.reason,
        }
    }


def check_bash_command(config: VibeguardConfig, command: str) -> EditReview | None:
    """Check bash commands for dangerous patterns."""
    import re

    # Detect git checkout <file> patterns (not branch checkouts)
    # git checkout <file> - restores file from index
    # git checkout -- <file> - explicit file restore
    # git checkout HEAD -- <file> - restore from HEAD
    git_checkout_file = re.search(
        r"\bgit\s+checkout\s+(?:HEAD\s+)?(?:--\s+)?(\S+)",
        command,
    )

    if git_checkout_file:
        target = git_checkout_file.group(1)
        # Skip if it looks like a branch name (common patterns)
        if target in {"main", "master", "develop", "dev", "-b", "-B", "--track"}:
            return None
        # Skip if it's a flag
        if target.startswith("-"):
            return None

        # Check prefer_git_stash_over_checkout rule
        stash_rule = config.prefer_git_stash_over_checkout
        if stash_rule.enabled:
            return EditReview(
                decision=stash_rule.action,
                reason=(
                    f"Detected `git checkout` targeting file: {target}\n\n"
                    "This will discard ALL local changes to this file, including "
                    "work from this session that you may not have committed.\n\n"
                    "Safer alternatives:\n"
                    "1. Run `git status` first to see what changes exist\n"
                    "2. Run `git diff {target}` to review what will be lost\n"
                    "3. Use `git stash` to save changes before discarding\n"
                    "4. If you only want to undo YOUR changes, be more surgical"
                ),
            )

    # Detect rm commands targeting cassette files
    cassette_rule = config.warn_cassette_removal
    if cassette_rule.enabled:
        # Match rm commands
        rm_match = re.search(r"\brm\s+(?:-[rf]+\s+)?(.+)", command)
        if rm_match:
            targets = rm_match.group(1)
            # Check if any target looks like a cassette file/directory
            cassette_patterns = [
                r"cassettes?[/\s]",
                r"fixtures?[/\s].*cassettes?",
                r"vcr[/_]cassettes?",
                r"recordings?[/\s]",
                r"\.yaml\b.*cassette",
                r"\.json\b.*cassette",
            ]
            for pattern in cassette_patterns:
                if re.search(pattern, targets, re.IGNORECASE):
                    return EditReview(
                        decision=cassette_rule.action,
                        reason=(
                            f"Detected removal of cassette file(s): {targets.strip()}\n\n"
                            "Cassette files store recorded HTTP interactions for tests. "
                            "Removing them requires re-recording, which may have side effects.\n\n"
                            "If you want to update the recording, use:\n"
                            "  pytest --record-mode=rewrite <test_file>\n\n"
                            "Only remove cassettes if you're also removing the corresponding test."
                        ),
                    )

    return None


def main() -> int:
    try:
        hook_input: dict[str, Any] = json.load(sys.stdin)
    except Exception:
        print("{}", end="")
        return 0

    tool_name = hook_input.get("tool_name")
    if tool_name not in {"Edit", "Write", "MultiEdit", "WebSearch", "WebFetch", "Bash"}:
        print("{}", end="")
        return 0

    config = VibeguardConfig.from_env()

    # Handle Bash command interceptions
    if tool_name == "Bash":
        tool_input = hook_input.get("tool_input") or {}
        command = tool_input.get("command", "")
        review = check_bash_command(config, command)
        if review:
            json.dump(make_hook_output(review), sys.stdout)
            return 0
        print("{}", end="")
        return 0

    # Handle research tool interceptions (WebSearch/WebFetch)
    if tool_name in {"WebSearch", "WebFetch"}:
        rule_config = config.require_subagent_for_research
        if rule_config.enabled:
            review = EditReview(
                decision=rule_config.action,
                reason=(
                    f"Direct {tool_name} usage detected.\n"
                    "Use a subagent (Task tool) for research tasks instead of "
                    "searching directly. Subagents provide better context management "
                    "and allow the research to be done more thoroughly."
                ),
            )
            json.dump(make_hook_output(review), sys.stdout)
            return 0
        print("{}", end="")
        return 0

    tool_input = hook_input.get("tool_input") or {}
    file_path = tool_input.get("file_path") or tool_input.get("path")
    content_after = (
        tool_input.get("content")
        or tool_input.get("new_content")
        or tool_input.get("file_content")
    )

    if not file_path or content_after is None:
        print("{}", end="")
        return 0

    path = Path(file_path)
    language = guess_language(file_path)
    content_before: str | None = None

    if path.exists() and path.is_file():
        try:
            content_before = path.read_text(encoding="utf-8")
        except Exception:
            content_before = None

    # 1) Run static rules
    try:
        violations = run_static_rules(
            config=config,
            before=content_before,
            after=content_after,
            file_path=file_path,
        )
        if violations:
            review = aggregate_violations(violations)
            if review:
                json.dump(make_hook_output(review), sys.stdout)
                return 0
    except Exception:
        pass

    # 2) LLM-based review
    try:
        review = run_llm_review(
            config=config,
            file_path=file_path,
            language=language,
            content_before=content_before,
            content_after=content_after,
            tool_name=tool_name,
            permission_mode=hook_input.get("permission_mode"),
        )
    except Exception:
        print("{}", end="")
        return 0

    if review.decision not in {"allow", "deny", "ask"}:
        review.decision = "allow"

    json.dump(make_hook_output(review), sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
