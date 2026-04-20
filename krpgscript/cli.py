"""Command line interface for KRPGScript."""

from __future__ import annotations

import argparse
import glob
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from krpgscript.parser import (
    Command,
    ParseError,
    Section,
    format_text,
    format_traceback,
    node_to_dict,
    parse_text,
)
from krpgscript.semantic import (
    SemanticError,
    build_semantic_annotations,
    compile_project,
    format_semantic_traceback,
)

_SCRIPT_SUFFIX = ".krpg"
_TREE_TOKEN_COLLAPSE_THRESHOLD = 24
_TREE_TOKEN_EDGE = 3


def build_parser() -> argparse.ArgumentParser:
    """Build the KRPGScript CLI argument parser."""
    parser = argparse.ArgumentParser(prog="krpgscript")
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_parser = subparsers.add_parser("check", help="validate KRPG syntax")
    check_parser.add_argument(
        "paths",
        nargs="+",
        help="source file, directory, or glob pattern to validate",
    )

    format_parser = subparsers.add_parser("format", help="format KRPG source in place")
    format_parser.add_argument(
        "paths",
        nargs="+",
        help="source file, directory, or glob pattern to format",
    )

    json_parser = subparsers.add_parser("json", help="export KRPG tree to JSON")
    json_parser.add_argument(
        "paths",
        nargs="+",
        help="source file, directory, or glob pattern to export",
    )
    json_parser.add_argument("-o", "--output", type=Path, help="output JSON file")

    tree_parser = subparsers.add_parser("tree", help="print KRPG tree")
    tree_parser.add_argument(
        "paths",
        nargs="+",
        help="source file, directory, or glob pattern to render",
    )
    tree_parser.add_argument(
        "-semantic",
        "--semantic",
        action="store_true",
        help="include semantic argument type annotations",
    )

    return parser


def run(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return an exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    paths = _resolve_paths(args.paths, parser)

    if args.command == "check":
        return _run_check(paths)

    if args.command == "format":
        return _run_format(paths)

    if args.command == "json":
        return _run_json(paths, args.output)

    if args.command == "tree":
        return _run_tree(paths, args.semantic)

    parser.exit(2, "Unknown command\n")
    return 2


def main() -> None:
    """Entry point for the installed console script."""
    raise SystemExit(run())


def _run_check(paths: list[Path]) -> int:
    errors: list[str] = []

    for path in paths:
        try:
            compile_project(path)
        except (OSError, ParseError, SemanticError, ValueError) as error:
            if isinstance(error, ParseError):
                errors.append(format_traceback(error))
            elif isinstance(error, SemanticError):
                errors.append(format_semantic_traceback(error))
            else:
                errors.append(f"{path}: {error}")
            continue

        print(f"OK: {path}")

    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1

    return 0


def _run_format(paths: list[Path]) -> int:
    errors: list[str] = []

    for path in paths:
        try:
            source = path.read_text(encoding="utf-8")
            formatted = format_text(source, source_name=str(path))
            if formatted != source:
                path.write_text(formatted, encoding="utf-8")
                print(f"Formatted: {path}")
            else:
                print(f"Unchanged: {path}")
        except (OSError, ParseError, ValueError) as error:
            if isinstance(error, ParseError):
                errors.append(format_traceback(error))
            else:
                errors.append(f"{path}: {error}")

    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1

    return 0


def _run_json(paths: list[Path], output: Path | None) -> int:
    trees: list[dict[str, object]] = []
    errors: list[str] = []

    for path in paths:
        try:
            root = compile_project(path).root
        except (OSError, ParseError, SemanticError, ValueError) as error:
            if isinstance(error, ParseError):
                errors.append(format_traceback(error))
            elif isinstance(error, SemanticError):
                errors.append(format_semantic_traceback(error))
            else:
                errors.append(f"{path}: {error}")
            continue

        trees.append({"path": str(path), "tree": node_to_dict(root)})

    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1

    payload: object = trees[0]["tree"] if len(trees) == 1 else trees

    data = json.dumps(payload, ensure_ascii=False, indent=2)
    if output is None:
        print(data)
    else:
        output.write_text(data + "\n", encoding="utf-8")
        print(f"Wrote: {output}")

    return 0


def _run_tree(paths: list[Path], semantic: bool) -> int:
    errors: list[str] = []
    rendered: list[str] = []

    for path in paths:
        try:
            if semantic:
                project = compile_project(path)
                root = project.root
                annotations = build_semantic_annotations(root, project.schema_registry)
            else:
                source = path.read_text(encoding="utf-8")
                root = parse_text(source, source_name=str(path))
                annotations = {}
        except (OSError, ParseError, SemanticError, ValueError) as error:
            if isinstance(error, ParseError):
                errors.append(format_traceback(error))
            elif isinstance(error, SemanticError):
                errors.append(format_semantic_traceback(error))
            else:
                errors.append(f"{path}: {error}")
            continue

        lines = [str(path)]
        lines.extend(_render_tree_lines(root, annotations=annotations))
        rendered.append("\n".join(lines))

    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1

    print("\n\n".join(rendered))
    return 0


def _render_tree_lines(root: Section, *, annotations: dict[int, str]) -> list[str]:
    lines: list[str] = []
    children = root.children
    for index, child in enumerate(children):
        is_last = index == len(children) - 1
        lines.extend(_render_node_lines(child, prefix="", is_last=is_last, annotations=annotations))
    return lines


def _render_node_lines(
    node: Section | Command,
    *,
    prefix: str,
    is_last: bool,
    annotations: dict[int, str],
) -> list[str]:
    branch = "`- " if is_last else "|- "
    lines = [f"{prefix}{branch}{_node_label(node, annotations=annotations)}"]

    if isinstance(node, Section) and node.children:
        child_prefix = f"{prefix}{'   ' if is_last else '|  '}"
        for index, child in enumerate(node.children):
            child_is_last = index == len(node.children) - 1
            lines.extend(
                _render_node_lines(
                    child,
                    prefix=child_prefix,
                    is_last=child_is_last,
                    annotations=annotations,
                )
            )

    return lines


def _node_label(node: Section | Command, *, annotations: dict[int, str]) -> str:
    raw = " ".join(_collapse_tree_token(str(token)) for token in node.content)
    label = raw or "<root>"
    annotation = annotations.get(id(node))
    if annotation:
        return f"{label} + {annotation}"
    return label


def _collapse_tree_token(token: str) -> str:
    if len(token) <= _TREE_TOKEN_COLLAPSE_THRESHOLD:
        return token
    return f"{token[:_TREE_TOKEN_EDGE]}...{token[-_TREE_TOKEN_EDGE:]}"


def _resolve_paths(raw_paths: Sequence[str], parser: argparse.ArgumentParser) -> list[Path]:
    resolved: list[Path] = []
    seen: set[Path] = set()

    for raw_path in raw_paths:
        expanded = _expand_path(raw_path)
        for path in expanded:
            normalized = path.expanduser().absolute()
            if normalized in seen:
                continue

            seen.add(normalized)
            resolved.append(normalized)

    if not resolved:
        parser.exit(1, "No KRPG files matched\n")

    return resolved


def _expand_path(raw_path: str) -> list[Path]:
    candidate = Path(raw_path).expanduser()

    if _has_glob(raw_path):
        matches = [Path(match) for match in glob.glob(raw_path, recursive=True)]
        return _collect_krpg_files(matches)

    if candidate.is_dir():
        return sorted(path for path in candidate.rglob(f"*{_SCRIPT_SUFFIX}") if path.is_file())

    if candidate.is_file() and candidate.suffix == _SCRIPT_SUFFIX:
        return [candidate]

    return []


def _collect_krpg_files(paths: list[Path]) -> list[Path]:
    collected: list[Path] = []

    for path in paths:
        if path.is_dir():
            collected.extend(
                sorted(item for item in path.rglob(f"*{_SCRIPT_SUFFIX}") if item.is_file())
            )
            continue

        if path.is_file() and path.suffix == _SCRIPT_SUFFIX:
            collected.append(path)

    return collected


def _has_glob(raw_path: str) -> bool:
    return any(char in raw_path for char in "*?[")
