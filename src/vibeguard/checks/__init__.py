"""Static rule implementations for vibeguard."""

from __future__ import annotations

import tokenize
from io import StringIO
from pathlib import Path

from ..rules import Rule
from .comments import (
    LineNumberCommentRule,
    PragmaTrailingCommentRule,
    RedundantCommentRule,
    RemovedCommentRule,
    RequireBackticksInDocstringsRule,
)
from .patterns import (
    PreferAssertNeverRule,
    PreferUnionIsinstanceRule,
    RejectStacklevelRule,
    RequireEmptySnapshotsRule,
    RequireRefactorForMovesRule,
)


def extract_comments(source: str) -> list[tuple[int, str]]:
    """Extract all comments from Python source code.

    Returns list of (line_number, comment_text) tuples.
    """
    comments: list[tuple[int, str]] = []
    try:
        tokens = tokenize.generate_tokens(StringIO(source).readline)
        for tok in tokens:
            if tok.type == tokenize.COMMENT:
                comments.append((tok.start[0], tok.string))
    except Exception:
        pass
    return comments


def is_python_file(file_path: str) -> bool:
    return Path(file_path).suffix.lower() == '.py'


# Registry of all available rules
ALL_RULES: dict[str, type[Rule]] = {
    # Comment rules
    'reject_line_number_comments': LineNumberCommentRule,
    'no_pragma_trailing_comments': PragmaTrailingCommentRule,
    'preserve_explicatory_comments': RemovedCommentRule,
    'reject_redundant_comments': RedundantCommentRule,
    'require_backticks_in_docstrings': RequireBackticksInDocstringsRule,
    # Pattern rules
    'prefer_assert_never': PreferAssertNeverRule,
    'prefer_union_isinstance': PreferUnionIsinstanceRule,
    'reject_stacklevel_in_warnings': RejectStacklevelRule,
    'require_refactor_for_moves': RequireRefactorForMovesRule,
    'require_empty_snapshots': RequireEmptySnapshotsRule,
}

__all__ = [
    'ALL_RULES',
    'extract_comments',
    'is_python_file',
    'LineNumberCommentRule',
    'PragmaTrailingCommentRule',
    'RemovedCommentRule',
    'RedundantCommentRule',
    'RequireBackticksInDocstringsRule',
    'PreferAssertNeverRule',
    'PreferUnionIsinstanceRule',
    'RejectStacklevelRule',
    'RequireRefactorForMovesRule',
    'RequireEmptySnapshotsRule',
]
