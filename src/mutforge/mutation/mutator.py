"""Zero-LLM-cost Python AST mutator scoped strictly to diff-modified lines."""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass
from typing import Any

OPERATOR_PRIORITY: dict[str, int] = {
    "COMP_BOUNDARY": 1,
    "COND_NEGATE": 2,
    "BOOL_OP": 3,
    "RETURN_NONE": 4,
    "ARITH_OP": 5,
    "UNARY_OP": 6,
    "CONST_OFFSET": 7,
}


@dataclass(frozen=True)
class MutantCandidate:
    mutant_id: str
    file_path: str
    function_name: str
    line_number: int
    operator: str
    original_code: str
    mutated_code: str
    mutated_source: str


COMP_SWAPS: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
}

ARITH_SWAPS: dict[type[ast.operator], type[ast.operator]] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.FloorDiv,
    ast.FloorDiv: ast.Mult,
    ast.Div: ast.Mult,
    ast.Mod: ast.Mult,
}

BOOL_SWAPS: dict[type[ast.boolop], type[ast.boolop]] = {
    ast.And: ast.Or,
    ast.Or: ast.And,
}


def _collect_node_targets(
    tree: ast.AST,
    changed_lines: set[int] | None,
) -> list[tuple[list[tuple[str, int | None]], ast.AST, str]]:
    """Walk AST recording exact parent-field path & enclosing function name for mutable nodes."""
    targets: list[tuple[list[tuple[str, int | None]], ast.AST, str]] = []

    def visit(
        node: ast.AST,
        path: list[tuple[str, int | None]],
        enclosing_fn: str,
        in_annotation: bool = False,
    ) -> None:
        if in_annotation:
            return
        cur_fn = enclosing_fn
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            cur_fn = node.name
        elif isinstance(node, ast.ClassDef):
            cur_fn = f"{enclosing_fn}.{node.name}" if enclosing_fn != "<module>" else node.name

        lineno = getattr(node, "lineno", None)
        end_lineno = getattr(node, "end_lineno", lineno)
        in_scope = True
        if changed_lines is not None and lineno is not None:
            line_span = set(range(lineno, (end_lineno or lineno) + 1))
            in_scope = bool(line_span & changed_lines)

        is_non_numeric_const = isinstance(node, ast.Constant) and (
            not isinstance(node.value, (int, float)) or isinstance(node.value, bool)
        )
        if (
            in_scope
            and isinstance(
                node, (ast.Compare, ast.BinOp, ast.BoolOp, ast.If, ast.UnaryOp, ast.Return, ast.Constant)
            )
            and not is_non_numeric_const
        ):
            targets.append((list(path), node, cur_fn))

        for field_name, value in ast.iter_fields(node):
            is_ann = field_name in {"annotation", "returns", "type_params"}
            if isinstance(value, ast.AST):
                visit(value, [*path, (field_name, None)], cur_fn, in_annotation=is_ann)
            elif isinstance(value, list):
                for idx, item in enumerate(value):
                    if isinstance(item, ast.AST):
                        # Skip module/class/function docstrings
                        if (
                            field_name == "body"
                            and idx == 0
                            and isinstance(item, ast.Expr)
                            and isinstance(item.value, ast.Constant)
                            and isinstance(item.value.value, str)
                        ):
                            continue
                        visit(item, [*path, (field_name, idx)], cur_fn, in_annotation=is_ann)

    visit(tree, [], "<module>")
    return targets


def _replace_at_path(tree: ast.AST, path: list[tuple[str, int | None]], new_node: ast.AST) -> None:
    parent: Any = tree
    for field_name, idx in path[:-1]:
        attr = getattr(parent, field_name)
        parent = attr[idx] if idx is not None else attr
    last_field, last_idx = path[-1]
    if last_idx is None:
        setattr(parent, last_field, new_node)
    else:
        getattr(parent, last_field)[last_idx] = new_node


def _mutate_node(node: ast.AST) -> list[tuple[str, ast.AST]]:
    """Return list of (operator_name, mutated_ast_node) for a single target AST node."""
    mutations: list[tuple[str, ast.AST]] = []

    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        swap_cls = COMP_SWAPS.get(type(node.ops[0]))
        if swap_cls is not None:
            cloned = copy.deepcopy(node)
            cloned.ops = [swap_cls()]
            mutations.append(("COMP_BOUNDARY", cloned))

    elif isinstance(node, ast.BinOp):
        swap_cls = ARITH_SWAPS.get(type(node.op))
        if swap_cls is not None:
            cloned = copy.deepcopy(node)
            cloned.op = swap_cls()
            mutations.append(("ARITH_OP", cloned))

    elif isinstance(node, ast.BoolOp):
        swap_cls = BOOL_SWAPS.get(type(node.op))
        if swap_cls is not None:
            cloned = copy.deepcopy(node)
            cloned.op = swap_cls()
            mutations.append(("BOOL_OP", cloned))

    elif isinstance(node, ast.If):
        cloned = copy.deepcopy(node)
        cloned.test = ast.UnaryOp(op=ast.Not(), operand=cloned.test)
        mutations.append(("COND_NEGATE", cloned))

    elif isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.Not):
            mutations.append(("UNARY_OP", copy.deepcopy(node.operand)))
        elif isinstance(node.op, ast.USub):
            cloned = copy.deepcopy(node)
            cloned.op = ast.UAdd()
            mutations.append(("UNARY_OP", cloned))

    elif isinstance(node, ast.Return) and node.value is not None:
        if not (isinstance(node.value, ast.Constant) and node.value.value is None):
            cloned = copy.deepcopy(node)
            cloned.value = ast.Constant(value=None)
            mutations.append(("RETURN_NONE", cloned))

    elif isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        new_val = 1 if node.value == 0 else (0 if node.value == 1 else node.value + 1)
        mutations.append(("CONST_OFFSET", ast.Constant(value=new_val)))

    return mutations


def _select_diverse_candidates(
    candidates: list[MutantCandidate],
    max_mutants: int,
) -> list[MutantCandidate]:
    """Select high-priority mutants spread across distinct lines & operators."""
    if len(candidates) <= max_mutants:
        return candidates

    ranked = sorted(
        candidates,
        key=lambda c: (OPERATOR_PRIORITY.get(c.operator, 99), c.line_number, c.mutant_id),
    )
    selected: list[MutantCandidate] = []
    seen_lines: set[tuple[str, int]] = set()

    # Pass 1: At most one highest-priority mutant per modified line
    for cand in ranked:
        key = (cand.file_path, cand.line_number)
        if key not in seen_lines:
            selected.append(cand)
            seen_lines.add(key)
            if len(selected) >= max_mutants:
                return selected

    # Pass 2: Fill remaining budget by operator priority
    selected_ids = {c.mutant_id for c in selected}
    for cand in ranked:
        if cand.mutant_id not in selected_ids:
            selected.append(cand)
            if len(selected) >= max_mutants:
                break
    return selected


def generate_mutants_for_source(
    file_path: str,
    source: str,
    changed_lines: set[int] | None = None,
    max_mutants: int = 16,
) -> list[MutantCandidate]:
    """Generate diff-scoped, syntactically valid semantic AST mutants for Python source."""
    try:
        tree = ast.parse(source, filename=file_path)
    except SyntaxError:
        return []

    source_lines = source.splitlines()
    targets = _collect_node_targets(tree, changed_lines)
    candidates: list[MutantCandidate] = []
    seen_sources: set[str] = {source}
    counter = 0

    for path, node, fn_name in targets:
        if not path:
            continue
        lineno = int(getattr(node, "lineno", 1))
        orig_snippet = (
            source_lines[lineno - 1].strip()
            if 1 <= lineno <= len(source_lines)
            else ast.unparse(node)
        )
        for op_name, mutated_node in _mutate_node(node):
            mutated_tree = copy.deepcopy(tree)
            _replace_at_path(mutated_tree, path, mutated_node)
            ast.fix_missing_locations(mutated_tree)
            try:
                mutated_source = ast.unparse(mutated_tree) + "\n"
            except Exception:
                continue
            if mutated_source in seen_sources:
                continue
            seen_sources.add(mutated_source)

            mutated_snippet = (
                f"if not ({ast.unparse(node.test)}):"
                if isinstance(node, ast.If)
                else ast.unparse(mutated_node)
            )
            counter += 1
            candidates.append(
                MutantCandidate(
                    mutant_id=f"M{counter:03d}",
                    file_path=file_path,
                    function_name=fn_name,
                    line_number=lineno,
                    operator=op_name,
                    original_code=orig_snippet,
                    mutated_code=mutated_snippet,
                    mutated_source=mutated_source,
                )
            )

    return _select_diverse_candidates(candidates, max_mutants=max_mutants)
