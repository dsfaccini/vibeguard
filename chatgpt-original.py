#!/usr/bin/env python3
"""
Claude Code PreToolUse hook: gate file edits with pydantic-ai + Python AST heuristics.

Usage:
  1. Put this file somewhere in your project, e.g. .claude/hooks/code_guardian.py
  2. Make it executable: chmod +x .claude/hooks/code_guardian.py
  3. Add to .claude/settings.json:

     {
       "hooks": {
         "PreToolUse": [
           {
             "matcher": "Edit|Write|MultiEdit",
             "hooks": [
               {
                 "type": "command",
                 "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/code_guardian.py",
                 "timeout": 10
               }
             ]
           }
         ]
       }
     }

This script:
  - Runs on every Edit/Write/MultiEdit tool call.
  - Detects Python function/class renames or disappearing definitions via AST and diffs.
  - If it looks like a rename/move, it denies or asks with a message telling Claude
    to use refactor tooling (ast-grep, IDE rename, etc.).
  - Otherwise, it asks a pydantic-ai agent whether to allow/deny/ask for confirmation.
"""

import difflib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel
from pydantic_ai import Agent


# ---------------------------------------------------------------------------
# Models and config
# ---------------------------------------------------------------------------

Decision = Literal["allow", "deny", "ask"]


class EditReview(BaseModel):
    decision: Decision
    reason: str


MODEL_NAME = os.getenv("CODE_GUARDIAN_MODEL", "openai:gpt-4.1-mini")

SYSTEM_PROMPT = (
    "You are a strict code review gate in front of an automated coding agent.\n\n"
    "Goals:\n"
    "- Enforce project conventions and safety rules.\n"
    "- Reject edits that rename or move definitions without using proper refactor tools.\n"
    "- When in doubt, return decision=\"ask\" so a human can confirm.\n\n"
    "Rules:\n"
    "- decision must be one of: \"allow\", \"deny\", \"ask\".\n"
    "- reason must be short, concrete, and actionable.\n"
)

agent: Agent[None, EditReview] = Agent(
    MODEL_NAME,
    system_prompt=SYSTEM_PROMPT,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def guess_language(path: str) -> Optional[str]:
    ext = Path(path).suffix.lower()
    return {
        ".py": "python",
        ".ts": "typescript",
        ".tsx": "tsx",
        ".js": "javascript",
        ".jsx": "jsx",
    }.get(ext)


def detect_python_renames_or_moves(
    before: str,
    after: str,
    file_path: str,
) -> Optional[EditReview]:
    """
    Heuristic: detect when functions/classes are renamed or disappear.

    Behaviour:
      - If we see likely rename pairs (old -> new), deny and instruct to use refactor tools.
      - If definitions disappear entirely, ask and warn about possible move/delete.
    """
    import ast

    try:
        before_ast = ast.parse(before)
        after_ast = ast.parse(after)
    except SyntaxError:
        return None

    def collect_defs(tree: ast.AST) -> List[str]:
        names: List[str] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.append(node.name)
        return names

    before_defs = set(collect_defs(before_ast))
    after_defs = set(collect_defs(after_ast))

    removed = before_defs - after_defs
    added = after_defs - before_defs
    if not removed and not added:
        return None

    rename_pairs: List[tuple[str, str, float]] = []
    for r in removed:
        for a in added:
            ratio = difflib.SequenceMatcher(None, r, a).ratio()
            if ratio >= 0.6:
                rename_pairs.append((r, a, ratio))

    if rename_pairs:
        lines: List[str] = [
            f"In {file_path} it looks like you are renaming functions or classes."
        ]
        for old, new, _ in sorted(rename_pairs, key=lambda x: -x[2]):
            lines.append(f"- {old} -> {new}")
        lines.append(
            "Use refactor tooling (for example ast-grep or the IDE rename/move command) "
            "so all references are updated consistently, then retry the edit."
        )
        return EditReview(
            decision="deny",
            reason="\n".join(lines),
        )

    if removed and not added:
        lines = [
            f"In {file_path} these definitions disappear:",
        ]
        for name in sorted(removed):
            lines.append(f"- {name}")
        lines.append(
            "If you are moving them to another file, use a refactor command "
            "(ast-grep, codemod, or IDE move) so imports and usages stay consistent. "
            "If you truly want to delete them, confirm that explicitly first."
        )
        return EditReview(
            decision="ask",
            reason="\n".join(lines),
        )

    return None


def run_llm_review(
    file_path: str,
    language: Optional[str],
    content_before: Optional[str],
    content_after: str,
    tool_name: str,
    permission_mode: Optional[str],
) -> EditReview:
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


# ---------------------------------------------------------------------------
# Main hook entrypoint
# ---------------------------------------------------------------------------

def main() -> int:
    try:
        hook_input: Dict[str, Any] = json.load(sys.stdin)
    except Exception:
        # If we cannot parse input, fail-open so we do not brick development.
        print("{}", end="")
        return 0

    tool_name = hook_input.get("tool_name")
    if tool_name not in {"Edit", "Write", "MultiEdit"}:
        # Not a file-edit tool, do nothing.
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
        # If we do not understand the shape, fail-open.
        print("{}", end="")
        return 0

    path = Path(file_path)
    language = guess_language(file_path)
    content_before: Optional[str] = None

    if path.exists() and path.is_file():
        try:
            content_before = path.read_text(encoding="utf-8")
        except Exception:
            content_before = None

    # 1) Python-specific rename/move guard using AST.
    if language == "python" and content_before is not None:
        rename_review = detect_python_renames_or_moves(
            before=content_before,
            after=content_after,
            file_path=file_path,
        )
        if rename_review is not None:
            out = {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": rename_review.decision,
                    "permissionDecisionReason": rename_review.reason,
                }
            }
            json.dump(out, sys.stdout)
            return 0

    # 2) General LLM-based review.
    try:
        review = run_llm_review(
            file_path=file_path,
            language=language,
            content_before=content_before,
            content_after=content_after,
            tool_name=tool_name,
            permission_mode=hook_input.get("permission_mode"),
        )
    except Exception:
        # If pydantic-ai or the model fails, fail-open.
        print("{}", end="")
        return 0

    if review.decision not in {"allow", "deny", "ask"}:
        review.decision = "allow"

    out = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": review.decision,
            "permissionDecisionReason": review.reason,
        }
    }
    json.dump(out, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())