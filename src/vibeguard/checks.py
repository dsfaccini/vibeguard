"""Static rule implementations for vibeguard."""

from __future__ import annotations

import difflib
import re
import tokenize
from io import StringIO
from pathlib import Path

from .config import RuleConfig
from .rules import Rule, Violation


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
    except tokenize.TokenizeError:
        pass
    return comments


def is_python_file(file_path: str) -> bool:
    return Path(file_path).suffix.lower() == ".py"


class LineNumberCommentRule(Rule):
    """Reject comments that reference specific line numbers."""

    name = "reject_line_number_comments"
    description = "Comments should not reference specific line numbers"

    # Patterns that indicate line number references
    LINE_REF_PATTERNS = [
        r"\bline\s+\d+",  # "line 42", "line  123"
        r"\bL\d+\b",  # "L42"
        r"\blines?\s+\d+\s*[-–—]\s*\d+",  # "lines 10-20"
    ]

    def __init__(self, config: RuleConfig):
        super().__init__(config)
        self._pattern = re.compile(
            "|".join(self.LINE_REF_PATTERNS),
            re.IGNORECASE,
        )

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path):
            return None

        before_comments = set(c for _, c in extract_comments(before or ""))
        after_comments = extract_comments(after)

        # Check only NEW comments
        for line_no, comment in after_comments:
            if comment in before_comments:
                continue
            if self._pattern.search(comment):
                return self.make_violation(
                    f"Comment on line {line_no} references a line number: {comment!r}\n"
                    "Line numbers change frequently; use descriptive references instead."
                )

        return None


class PragmaTrailingCommentRule(Rule):
    """Don't add comments after pragma statements."""

    name = "no_pragma_trailing_comments"
    description = "Pragma statements should not have trailing comments"

    # Matches pragma followed by additional comment content
    PRAGMA_WITH_COMMENT = re.compile(
        r"#\s*pragma:\s*\w+.*?(?:#|<-|←|->|→|--|//)\s*\S",
        re.IGNORECASE,
    )

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path):
            return None

        before_lines = set((before or "").splitlines())

        for i, line in enumerate(after.splitlines(), 1):
            if line in before_lines:
                continue
            if self.PRAGMA_WITH_COMMENT.search(line):
                return self.make_violation(
                    f"Line {i} has a comment after a pragma statement:\n"
                    f"  {line.strip()}\n"
                    "Pragma statements should stand alone without trailing comments."
                )

        return None


class RemovedCommentRule(Rule):
    """Don't remove existing explicatory comments."""

    name = "preserve_explicatory_comments"
    description = "Existing explicatory comments should not be removed"

    # Trivial comments that can be removed
    TRIVIAL_PATTERNS = [
        r"^#\s*$",  # Empty comment
        r"^#\s*TODO\b",  # TODO markers
        r"^#\s*FIXME\b",  # FIXME markers
        r"^#\s*XXX\b",  # XXX markers
        r"^#\s*HACK\b",  # HACK markers
        r"^#\s*-+$",  # Divider lines
        r"^#\s*=+$",  # Divider lines
    ]

    def __init__(self, config: RuleConfig):
        super().__init__(config)
        self._trivial = re.compile(
            "|".join(self.TRIVIAL_PATTERNS),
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
        if not is_python_file(file_path) or before is None:
            return None

        before_comments = extract_comments(before)
        after_comment_texts = set(c for _, c in extract_comments(after))

        removed = []
        for line_no, comment in before_comments:
            if comment not in after_comment_texts and not self._is_trivial(comment):
                removed.append((line_no, comment))

        if removed:
            examples = removed[:3]
            msg_lines = ["The following explicatory comments were removed:"]
            for line_no, comment in examples:
                msg_lines.append(f"  Line {line_no}: {comment}")
            if len(removed) > 3:
                msg_lines.append(f"  ... and {len(removed) - 3} more")
            msg_lines.append(
                "Preserve existing comments unless they are clearly outdated or wrong."
            )
            return self.make_violation("\n".join(msg_lines))

        return None


class RedundantCommentRule(Rule):
    """Reject redundant comments that describe self-explanatory code."""

    name = "reject_redundant_comments"
    description = "Comments should add value, not repeat what code already says"

    # Patterns for obviously redundant comments
    REDUNDANT_PATTERNS = [
        r"increment\s+\w+(\s+by\s+\d+)?",
        r"decrement\s+\w+(\s+by\s+\d+)?",
        r"(set|assign)\s+\w+\s+to\b",
        r"define\s+(a\s+)?(function|method|class|variable)",
        r"(create|initialize)\s+(a\s+)?(new\s+)?(variable|list|dict|set|object)",
        r"return\s+(the\s+)?(result|value)",
        r"loop\s+(through|over)",
        r"iterate\s+(through|over)",
        r"check\s+if\b",
        r"add\s+\w+\s+to\s+\w+$",
        r"remove\s+\w+\s+from\s+\w+$",
        r"import\s+(the\s+)?\w+\s+(module|library|package)",
        r"call\s+(the\s+)?\w+\s+(function|method)",
    ]

    def __init__(self, config: RuleConfig):
        super().__init__(config)
        self._pattern = re.compile(
            "|".join(self.REDUNDANT_PATTERNS),
            re.IGNORECASE,
        )

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path):
            return None

        before_comments = set(c for _, c in extract_comments(before or ""))
        after_comments = extract_comments(after)

        for line_no, comment in after_comments:
            if comment in before_comments:
                continue
            # Strip the # prefix for pattern matching
            text = comment.lstrip("#").strip()
            if self._pattern.search(text):
                return self.make_violation(
                    f"Comment on line {line_no} appears redundant: {comment!r}\n"
                    "Avoid comments that merely describe what the code does when "
                    "the code is self-explanatory."
                )

        return None


class RequireBackticksInDocstringsRule(Rule):
    """Require backticks around code references in docstrings."""

    name = "require_backticks_in_docstrings"
    description = "Code references in docstrings should be wrapped in backticks"

    # Pattern for snake_case identifiers with underscores
    SNAKE_CASE_PATTERN = re.compile(r"\b[a-z_][a-z0-9_]*_[a-z0-9_]+\b")
    # Pattern to detect if already in backticks
    BACKTICK_PATTERN = re.compile(r"`[^`]+`")

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path):
            return None

        import ast

        try:
            tree = ast.parse(after)
        except SyntaxError:
            return None

        # Collect existing docstrings from before
        before_docstrings: set[str] = set()
        if before:
            try:
                before_tree = ast.parse(before)
                before_docstrings = set(self._extract_docstrings(before_tree))
            except SyntaxError:
                pass

        for node in ast.walk(tree):
            if not isinstance(
                node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                continue
            docstring = ast.get_docstring(node)
            if not docstring:
                continue

            # Skip if docstring existed before
            if docstring in before_docstrings:
                continue

            # Remove backtick-wrapped content before checking
            cleaned = self.BACKTICK_PATTERN.sub("", docstring)

            match = self.SNAKE_CASE_PATTERN.search(cleaned)
            if match:
                return self.make_violation(
                    f"Docstring contains code reference without backticks: `{match.group()}`\n"
                    "Wrap code references in backticks for clarity."
                )

        return None

    def _extract_docstrings(self, tree: object) -> list[str]:
        import ast

        docstrings: list[str] = []
        for node in ast.walk(tree):  # type: ignore[arg-type]
            if not isinstance(
                node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                continue
            doc = ast.get_docstring(node)
            if doc:
                docstrings.append(doc)
        return docstrings


class PreferAssertNeverRule(Rule):
    """Prefer exhaustive elif/match with assert_never over pragma: no branch."""

    name = "prefer_assert_never"
    description = "Use exhaustive branching with assert_never instead of pragma: no branch"

    PRAGMA_NO_BRANCH = re.compile(r"#\s*pragma:\s*no\s*branch", re.IGNORECASE)

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path):
            return None

        before_lines = set((before or "").splitlines())

        for i, line in enumerate(after.splitlines(), 1):
            if line in before_lines:
                continue
            if self.PRAGMA_NO_BRANCH.search(line):
                return self.make_violation(
                    f"Line {i} uses 'pragma: no branch':\n"
                    f"  {line.strip()}\n"
                    "Consider using exhaustive elif/match branches with "
                    "`assert_never()` from `typing` instead, which provides "
                    "static type checking for exhaustiveness."
                )

        return None


class RequireRefactorForMovesRule(Rule):
    """Require ast-grep or IDE refactor tools for moving/deleting functions."""

    name = "require_refactor_for_moves"
    description = "Use ast-grep or IDE refactor tools when moving or deleting functions/classes"

    RENAME_SIMILARITY_THRESHOLD = 0.6

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path) or before is None:
            return None

        import ast

        try:
            before_ast = ast.parse(before)
            after_ast = ast.parse(after)
        except SyntaxError:
            return None

        def collect_defs(tree: ast.AST) -> list[str]:
            names: list[str] = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.append(node.name)
            return names

        before_defs = set(collect_defs(before_ast))
        after_defs = set(collect_defs(after_ast))

        removed = before_defs - after_defs
        added = after_defs - before_defs

        if not removed:
            return None

        # Check for renames (removed + added with similar names)
        rename_pairs: list[tuple[str, str, float]] = []
        for r in removed:
            for a in added:
                ratio = difflib.SequenceMatcher(None, r, a).ratio()
                if ratio >= self.RENAME_SIMILARITY_THRESHOLD:
                    rename_pairs.append((r, a, ratio))

        if rename_pairs:
            lines = [
                f"In {file_path} it looks like you are renaming functions or classes:"
            ]
            for old, new, _ in sorted(rename_pairs, key=lambda x: -x[2]):
                lines.append(f"  {old} -> {new}")
            lines.append("")
            lines.append(
                "Use ast-grep, LSP, or IDE rename commands so all references are "
                "updated consistently, then retry the edit."
            )
            return self.make_violation("\n".join(lines))

        # Check for deletions (removed without corresponding adds)
        if removed and not added:
            lines = [f"In {file_path} these definitions are being deleted:"]
            for name in sorted(removed):
                lines.append(f"  {name}")
            lines.append("")
            lines.append(
                "If you are moving them to another file, use ast-grep, LSP, or IDE "
                "move commands so imports and usages stay consistent.\n"
                "If you truly want to delete them, confirm explicitly."
            )
            return self.make_violation("\n".join(lines))

        return None


class PreferUnionIsinstanceRule(Rule):
    """Prefer isinstance(x, A | B) over isinstance(x, (A, B))."""

    name = "prefer_union_isinstance"
    description = "Use isinstance(x, A | B) instead of isinstance(x, (A, B))"

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path):
            return None

        import ast

        try:
            tree = ast.parse(after)
        except SyntaxError:
            return None

        # Parse before to find existing isinstance calls with tuples
        before_locations: set[tuple[int, int]] = set()
        if before:
            try:
                before_tree = ast.parse(before)
                for node in ast.walk(before_tree):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Name)
                        and node.func.id == "isinstance"
                        and len(node.args) >= 2
                        and isinstance(node.args[1], ast.Tuple)
                    ):
                        before_locations.add((node.lineno, node.col_offset))
            except SyntaxError:
                pass

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name):
                continue
            if node.func.id != "isinstance":
                continue
            if len(node.args) < 2:
                continue

            type_arg = node.args[1]
            if isinstance(type_arg, ast.Tuple) and len(type_arg.elts) >= 2:
                # Skip if this existed in the before code
                if (node.lineno, node.col_offset) in before_locations:
                    continue

                return self.make_violation(
                    f"Line {node.lineno}: isinstance() uses tuple syntax.\n"
                    f"Prefer `isinstance(x, A | B)` over `isinstance(x, (A, B))`.\n"
                    "Union syntax is cleaner and supported in Python 3.10+."
                )

        return None


class RejectStacklevelRule(Rule):
    """Don't use stacklevel parameter in warnings.warn()."""

    name = "reject_stacklevel_in_warnings"
    description = "Don't use stacklevel in warnings.warn() calls"

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path):
            return None

        import ast

        try:
            tree = ast.parse(after)
        except SyntaxError:
            return None

        # Collect existing warnings.warn calls with stacklevel from before
        before_locations: set[tuple[int, int]] = set()
        if before:
            try:
                before_tree = ast.parse(before)
                for node in ast.walk(before_tree):
                    if self._is_warn_with_stacklevel(node):
                        before_locations.add((node.lineno, node.col_offset))
            except SyntaxError:
                pass

        for node in ast.walk(tree):
            if not self._is_warn_with_stacklevel(node):
                continue
            if (node.lineno, node.col_offset) in before_locations:
                continue
            return self.make_violation(
                f"Line {node.lineno}: warnings.warn() uses stacklevel parameter.\n"
                "Don't use stacklevel - let warnings show the actual call site."
            )

        return None

    def _is_warn_with_stacklevel(self, node: object) -> bool:
        import ast

        if not isinstance(node, ast.Call):
            return False

        # Check for warnings.warn() or warn()
        func = node.func
        is_warn = False
        if isinstance(func, ast.Attribute) and func.attr == "warn":
            is_warn = True
        elif isinstance(func, ast.Name) and func.id == "warn":
            is_warn = True

        if not is_warn:
            return False

        # Check for stacklevel keyword argument
        for kw in node.keywords:
            if kw.arg == "stacklevel":
                return True

        return False


class RequireEmptySnapshotsRule(Rule):
    """Require empty snapshots; use --inline-snapshot=create to fill."""

    name = "require_empty_snapshots"
    description = "Write empty snapshots and use --inline-snapshot=create to fill them"

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not is_python_file(file_path):
            return None

        # Only check test files
        path = Path(file_path)
        if not (path.name.startswith("test_") or path.name.endswith("_test.py")):
            return None

        import ast

        try:
            after_tree = ast.parse(after)
        except SyntaxError:
            return None

        # Parse before to find existing snapshot calls
        before_snapshots: dict[tuple[int, int], str] = {}
        if before:
            try:
                before_tree = ast.parse(before)
                for node in ast.walk(before_tree):
                    if self._is_snapshot_call(node):
                        content = self._get_snapshot_content(node, before)
                        if content:
                            before_snapshots[(node.lineno, node.col_offset)] = content
            except SyntaxError:
                pass

        for node in ast.walk(after_tree):
            if not self._is_snapshot_call(node):
                continue

            content = self._get_snapshot_content(node, after)
            if not content:
                continue

            # Check if this is a new non-empty snapshot
            loc = (node.lineno, node.col_offset)
            if loc not in before_snapshots:
                return self.make_violation(
                    f"Line {node.lineno}: New snapshot with pre-filled content.\n"
                    "Write an empty snapshot instead:\n"
                    "  assert result == snapshot()\n\n"
                    "Then run: pytest --inline-snapshot=create"
                )

            # Check if snapshot content was modified
            if before_snapshots[loc] != content:
                return self.make_violation(
                    f"Line {node.lineno}: Snapshot content was manually modified.\n"
                    "Don't edit snapshot content directly. Instead:\n"
                    "1. Clear the snapshot: snapshot()\n"
                    "2. Run: pytest --inline-snapshot=create"
                )

        return None

    def _is_snapshot_call(self, node: object) -> bool:
        import ast

        if not isinstance(node, ast.Call):
            return False
        if isinstance(node.func, ast.Name) and node.func.id == "snapshot":
            return True
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "snapshot"
        ):
            return True
        return False

    def _get_snapshot_content(self, node: object, source: str) -> str | None:
        import ast

        if not isinstance(node, ast.Call):
            return None
        if not node.args:
            return None
        arg = node.args[0]
        try:
            return ast.get_source_segment(source, arg)
        except Exception:
            return None


# Registry of all available rules
ALL_RULES: dict[str, type[Rule]] = {
    "reject_line_number_comments": LineNumberCommentRule,
    "no_pragma_trailing_comments": PragmaTrailingCommentRule,
    "preserve_explicatory_comments": RemovedCommentRule,
    "reject_redundant_comments": RedundantCommentRule,
    "require_backticks_in_docstrings": RequireBackticksInDocstringsRule,
    "prefer_assert_never": PreferAssertNeverRule,
    "prefer_union_isinstance": PreferUnionIsinstanceRule,
    "reject_stacklevel_in_warnings": RejectStacklevelRule,
    "require_refactor_for_moves": RequireRefactorForMovesRule,
    "require_empty_snapshots": RequireEmptySnapshotsRule,
}
