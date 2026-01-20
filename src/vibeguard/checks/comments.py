"""Comment-related rules for vibeguard."""

from __future__ import annotations

import ast
import re

from ..config import RuleConfig
from ..rules import Rule, Violation


def _extract_comments(source: str) -> list[tuple[int, str]]:
    """Extract all comments from Python source code."""
    import tokenize
    from io import StringIO

    comments: list[tuple[int, str]] = []
    try:
        tokens = tokenize.generate_tokens(StringIO(source).readline)
        for tok in tokens:
            if tok.type == tokenize.COMMENT:
                comments.append((tok.start[0], tok.string))
    except Exception:
        pass
    return comments


def _is_python_file(file_path: str) -> bool:
    from pathlib import Path

    return Path(file_path).suffix.lower() == '.py'


class LineNumberCommentRule(Rule):
    """Reject comments that reference specific line numbers."""

    name = 'reject_line_number_comments'
    description = 'Comments should not reference specific line numbers'

    LINE_REF_PATTERNS = [
        r'\bline\s+\d+',
        r'\bL\d+\b',
        r'\blines?\s+\d+\s*[-–—]\s*\d+',
    ]

    def __init__(self, config: RuleConfig):
        super().__init__(config)
        self._pattern = re.compile(
            '|'.join(self.LINE_REF_PATTERNS),
            re.IGNORECASE,
        )

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not _is_python_file(file_path):
            return None

        before_comments = set(c for _, c in _extract_comments(before or ''))
        after_comments = _extract_comments(after)

        for line_no, comment in after_comments:
            if comment in before_comments:
                continue
            if self._pattern.search(comment):
                return self.make_violation(
                    f'Comment on line {line_no} references a line number: {comment!r}\n'
                    'Line numbers change frequently; use descriptive references instead.'
                )

        return None


class PragmaTrailingCommentRule(Rule):
    """Don't add comments after pragma statements."""

    name = 'no_pragma_trailing_comments'
    description = 'Pragma statements should not have trailing comments'

    PRAGMA_WITH_COMMENT = re.compile(
        r'#\s*pragma:\s*\w+.*?(?:#|<-|←|->|→|--|//)\s*\S',
        re.IGNORECASE,
    )

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not _is_python_file(file_path):
            return None

        before_lines = set((before or '').splitlines())

        for i, line in enumerate(after.splitlines(), 1):
            if line in before_lines:
                continue
            if self.PRAGMA_WITH_COMMENT.search(line):
                return self.make_violation(
                    f'Line {i} has a comment after a pragma statement:\n'
                    f'  {line.strip()}\n'
                    'Pragma statements should stand alone without trailing comments.'
                )

        return None


class RemovedCommentRule(Rule):
    """Don't remove existing explicatory comments."""

    name = 'preserve_explicatory_comments'
    description = 'Existing explicatory comments should not be removed'

    TRIVIAL_PATTERNS = [
        r'^#\s*$',
        r'^#\s*TODO\b',
        r'^#\s*FIXME\b',
        r'^#\s*XXX\b',
        r'^#\s*HACK\b',
        r'^#\s*-+$',
        r'^#\s*=+$',
    ]

    def __init__(self, config: RuleConfig):
        super().__init__(config)
        self._trivial = re.compile(
            '|'.join(self.TRIVIAL_PATTERNS),
            re.IGNORECASE,
        )

    def _is_trivial(self, comment: str) -> bool:
        return bool(self._trivial.match(comment.strip()))

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not _is_python_file(file_path) or before is None:
            return None

        before_comments = _extract_comments(before)
        after_comment_texts = set(c for _, c in _extract_comments(after))

        removed: list[tuple[int, str]] = []
        for line_no, comment in before_comments:
            if comment not in after_comment_texts and not self._is_trivial(comment):
                removed.append((line_no, comment))

        if removed:
            examples: list[tuple[int, str]] = removed[:3]
            msg_lines = ['The following explicatory comments were removed:']
            for ln, cmt in examples:
                msg_lines.append(f'  Line {ln}: {cmt}')
            if len(removed) > 3:
                msg_lines.append(f'  ... and {len(removed) - 3} more')
            msg_lines.append('Preserve existing comments unless they are clearly outdated or wrong.')
            return self.make_violation('\n'.join(msg_lines))

        return None


class RedundantCommentRule(Rule):
    """Reject redundant comments that describe self-explanatory code."""

    name = 'reject_redundant_comments'
    description = 'Comments should add value, not repeat what code already says'

    REDUNDANT_PATTERNS = [
        r'increment\s+\w+(\s+by\s+\d+)?',
        r'decrement\s+\w+(\s+by\s+\d+)?',
        r'(set|assign)\s+\w+\s+to\b',
        r'define\s+(a\s+)?(function|method|class|variable)',
        r'(create|initialize)\s+(a\s+)?(new\s+)?(variable|list|dict|set|object)',
        r'return\s+(the\s+)?(result|value)',
        r'loop\s+(through|over)',
        r'iterate\s+(through|over)',
        r'check\s+if\b',
        r'add\s+\w+\s+to\s+\w+$',
        r'remove\s+\w+\s+from\s+\w+$',
        r'import\s+(the\s+)?\w+\s+(module|library|package)',
        r'call\s+(the\s+)?\w+\s+(function|method)',
    ]

    def __init__(self, config: RuleConfig):
        super().__init__(config)
        self._pattern = re.compile(
            '|'.join(self.REDUNDANT_PATTERNS),
            re.IGNORECASE,
        )

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not _is_python_file(file_path):
            return None

        before_comments = set(c for _, c in _extract_comments(before or ''))
        after_comments = _extract_comments(after)

        for line_no, comment in after_comments:
            if comment in before_comments:
                continue
            text = comment.lstrip('#').strip()
            if self._pattern.search(text):
                return self.make_violation(
                    f'Comment on line {line_no} appears redundant: {comment!r}\n'
                    'Avoid comments that merely describe what the code does when '
                    'the code is self-explanatory.'
                )

        return None


class RequireBackticksInDocstringsRule(Rule):
    """Require backticks around code references in docstrings."""

    name = 'require_backticks_in_docstrings'
    description = 'Code references in docstrings should be wrapped in backticks'

    SNAKE_CASE_PATTERN = re.compile(r'\b[a-z_][a-z0-9_]*_[a-z0-9_]+\b')
    BACKTICK_PATTERN = re.compile(r'`[^`]+`')

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not _is_python_file(file_path):
            return None

        try:
            tree = ast.parse(after)
        except SyntaxError:
            return None

        before_docstrings: set[str] = set()
        if before:
            try:
                before_tree = ast.parse(before)
                before_docstrings = set(self._extract_docstrings(before_tree))
            except SyntaxError:
                pass

        for node in ast.walk(tree):
            if not isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            docstring = ast.get_docstring(node)
            if not docstring:
                continue

            if docstring in before_docstrings:
                continue

            cleaned = self.BACKTICK_PATTERN.sub('', docstring)

            match = self.SNAKE_CASE_PATTERN.search(cleaned)
            if match:
                return self.make_violation(
                    f'Docstring contains code reference without backticks: `{match.group()}`\n'
                    'Wrap code references in backticks for clarity.'
                )

        return None

    def _extract_docstrings(self, tree: ast.AST) -> list[str]:
        docstrings: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            doc = ast.get_docstring(node)
            if doc:
                docstrings.append(doc)
        return docstrings
