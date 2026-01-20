"""Code pattern rules for vibeguard."""

from __future__ import annotations

import ast
import difflib
import re
from pathlib import Path

from ..rules import Rule, Violation


def _is_python_file(file_path: str) -> bool:
    return Path(file_path).suffix.lower() == '.py'


class PreferAssertNeverRule(Rule):
    """Prefer exhaustive elif/match with assert_never over pragma: no branch."""

    name = 'prefer_assert_never'
    description = 'Use exhaustive branching with assert_never instead of pragma: no branch'

    PRAGMA_NO_BRANCH = re.compile(r'#\s*pragma:\s*no\s*branch', re.IGNORECASE)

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
            if self.PRAGMA_NO_BRANCH.search(line):
                return self.make_violation(
                    f"Line {i} uses 'pragma: no branch':\n"
                    f'  {line.strip()}\n'
                    'Consider using exhaustive elif/match branches with '
                    '`assert_never()` from `typing` instead, which provides '
                    'static type checking for exhaustiveness.'
                )

        return None


class RequireRefactorForMovesRule(Rule):
    """Require ast-grep or IDE refactor tools for moving/deleting functions."""

    name = 'require_refactor_for_moves'
    description = 'Use ast-grep or IDE refactor tools when moving or deleting functions/classes'

    RENAME_SIMILARITY_THRESHOLD = 0.6

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not _is_python_file(file_path) or before is None:
            return None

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

        rename_pairs: list[tuple[str, str, float]] = []
        for r in removed:
            for a in added:
                ratio = difflib.SequenceMatcher(None, r, a).ratio()
                if ratio >= self.RENAME_SIMILARITY_THRESHOLD:
                    rename_pairs.append((r, a, ratio))

        if rename_pairs:
            lines = [f'In {file_path} it looks like you are renaming functions or classes:']
            for old, new, _ in sorted(rename_pairs, key=lambda x: -x[2]):
                lines.append(f'  {old} -> {new}')
            lines.append('')
            lines.append(
                'Use ast-grep, LSP, or IDE rename commands so all references are '
                'updated consistently, then retry the edit.'
            )
            return self.make_violation('\n'.join(lines))

        if removed and not added:
            lines = [f'In {file_path} these definitions are being deleted:']
            for name in sorted(removed):
                lines.append(f'  {name}')
            lines.append('')
            lines.append(
                'If you are moving them to another file, use ast-grep, LSP, or IDE '
                'move commands so imports and usages stay consistent.\n'
                'If you truly want to delete them, confirm explicitly.'
            )
            return self.make_violation('\n'.join(lines))

        return None


class PreferUnionIsinstanceRule(Rule):
    """Prefer isinstance(x, A | B) over isinstance(x, (A, B))."""

    name = 'prefer_union_isinstance'
    description = 'Use isinstance(x, A | B) instead of isinstance(x, (A, B))'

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

        before_locations: set[tuple[int, int]] = set()
        if before:
            try:
                before_tree = ast.parse(before)
                for n in ast.walk(before_tree):
                    if not isinstance(n, ast.Call):
                        continue
                    if (
                        isinstance(n.func, ast.Name)
                        and n.func.id == 'isinstance'
                        and len(n.args) >= 2
                        and isinstance(n.args[1], ast.Tuple)
                    ):
                        before_locations.add((n.lineno, n.col_offset))
            except SyntaxError:
                pass

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not isinstance(node.func, ast.Name):
                continue
            if node.func.id != 'isinstance':
                continue
            if len(node.args) < 2:
                continue

            type_arg = node.args[1]
            if isinstance(type_arg, ast.Tuple) and len(type_arg.elts) >= 2:
                if (node.lineno, node.col_offset) in before_locations:
                    continue

                return self.make_violation(
                    f'Line {node.lineno}: isinstance() uses tuple syntax.\n'
                    f'Prefer `isinstance(x, A | B)` over `isinstance(x, (A, B))`.\n'
                    'Union syntax is cleaner and supported in Python 3.10+.'
                )

        return None


class RejectStacklevelRule(Rule):
    """Don't use stacklevel parameter in warnings.warn()."""

    name = 'reject_stacklevel_in_warnings'
    description = "Don't use stacklevel in warnings.warn() calls"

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

        before_locations: set[tuple[int, int]] = set()
        if before:
            try:
                before_tree = ast.parse(before)
                for n in ast.walk(before_tree):
                    if isinstance(n, ast.Call) and self._is_warn_with_stacklevel(n):
                        before_locations.add((n.lineno, n.col_offset))
            except SyntaxError:
                pass

        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            if not self._is_warn_with_stacklevel(n):
                continue
            if (n.lineno, n.col_offset) in before_locations:
                continue
            return self.make_violation(
                f'Line {n.lineno}: warnings.warn() uses stacklevel parameter.\n'
                "Don't use stacklevel - let warnings show the actual call site."
            )

        return None

    def _is_warn_with_stacklevel(self, node: ast.Call) -> bool:
        func = node.func
        is_warn = False
        if isinstance(func, ast.Attribute) and func.attr == 'warn':
            is_warn = True
        elif isinstance(func, ast.Name) and func.id == 'warn':
            is_warn = True

        if not is_warn:
            return False

        for kw in node.keywords:
            if kw.arg == 'stacklevel':
                return True

        return False


class RequireEmptySnapshotsRule(Rule):
    """Require empty snapshots; use --inline-snapshot=create to fill."""

    name = 'require_empty_snapshots'
    description = 'Write empty snapshots and use --inline-snapshot=create to fill them'

    def check(
        self,
        before: str | None,
        after: str,
        file_path: str,
    ) -> Violation | None:
        if not _is_python_file(file_path):
            return None

        path = Path(file_path)
        if not (path.name.startswith('test_') or path.name.endswith('_test.py')):
            return None

        try:
            after_tree = ast.parse(after)
        except SyntaxError:
            return None

        before_snapshots: dict[tuple[int, int], str] = {}
        if before:
            try:
                before_tree = ast.parse(before)
                for n in ast.walk(before_tree):
                    if isinstance(n, ast.Call) and self._is_snapshot_call(n):
                        content = self._get_snapshot_content(n, before)
                        if content:
                            before_snapshots[(n.lineno, n.col_offset)] = content
            except SyntaxError:
                pass

        for n in ast.walk(after_tree):
            if not isinstance(n, ast.Call):
                continue
            if not self._is_snapshot_call(n):
                continue

            content = self._get_snapshot_content(n, after)
            if not content:
                continue

            loc = (n.lineno, n.col_offset)
            if loc not in before_snapshots:
                return self.make_violation(
                    f'Line {n.lineno}: New snapshot with pre-filled content.\n'
                    'Write an empty snapshot instead:\n'
                    '  assert result == snapshot()\n\n'
                    'Then run: pytest --inline-snapshot=create'
                )

            if before_snapshots[loc] != content:
                return self.make_violation(
                    f'Line {n.lineno}: Snapshot content was manually modified.\n'
                    "Don't edit snapshot content directly. Instead:\n"
                    '1. Clear the snapshot: snapshot()\n'
                    '2. Run: pytest --inline-snapshot=create'
                )

        return None

    def _is_snapshot_call(self, node: ast.Call) -> bool:
        if isinstance(node.func, ast.Name) and node.func.id == 'snapshot':
            return True
        if isinstance(node.func, ast.Attribute) and node.func.attr == 'snapshot':
            return True
        return False

    def _get_snapshot_content(self, node: ast.Call, source: str) -> str | None:
        if not node.args:
            return None
        arg = node.args[0]
        try:
            return ast.get_source_segment(source, arg)
        except Exception:
            return None
