"""Parser for KRPG DSL.

The parser builds a tree with two node types:
- Section: a block that can contain nested sections and commands
- Command: a leaf node with positional arguments
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum, auto


class ParseError(ValueError):
    """Raised when token stream cannot be parsed into a valid tree."""


class TokenType(Enum):
    """Token kinds produced by the tokenizer."""

    NEWLINE = auto()
    BRACE = auto()
    COMMAND = auto()


@dataclass(slots=True)
class Command:
    """Leaf command node."""

    content: list[str] = field(default_factory=list)
    parent: Section | None = field(default=None, repr=False)

    @property
    def name(self) -> str | None:
        """Command name, or None if command has no tokens."""
        return self.content[0] if self.content else None

    @property
    def args(self) -> list[str]:
        """Command arguments (all tokens except name)."""
        return self.content[1:]


@dataclass(slots=True)
class Section:
    """Section node that can contain nested sections and commands."""

    content: list[str] = field(default_factory=list)
    parent: Section | None = field(default=None, repr=False)
    children: list[Section | Command] = field(default_factory=list)

    @property
    def name(self) -> str | None:
        """Section name, or None if section has no tokens."""
        return self.content[0] if self.content else None

    @property
    def args(self) -> list[str]:
        """Section arguments (all tokens except name)."""
        return self.content[1:]

    def add_child(self, item: Section | Command) -> None:
        """Attach a child node and set its parent reference."""
        item.parent = self
        self.children.append(item)

    def get(
        self,
        name: str,
        command: bool = True,
        section: bool = True,
    ) -> Section | Command | None:
        """Return the first child with matching name and type filter."""
        for child in self.children:
            if child.name == name and _child_matches(child, command=command, section=section):
                return child
        return None

    def all(
        self,
        name: str = "",
        command: bool = True,
        section: bool = True,
    ) -> list[Section | Command]:
        """Return all children matching optional name and type filter."""
        result: list[Section | Command] = []
        for child in self.children:
            if (not name or child.name == name) and _child_matches(
                child,
                command=command,
                section=section,
            ):
                result.append(child)
        return result

    def has(self, name: str, command: bool = True, section: bool = True) -> bool:
        """Return True if a matching child exists."""
        return self.get(name=name, command=command, section=section) is not None


def _child_matches(child: Section | Command, *, command: bool, section: bool) -> bool:
    if isinstance(child, Command):
        return command
    return section


def tokenize(text: str) -> list[tuple[TokenType, str]]:
    """Convert source text into token sequence.

    Rules:
    - braces produce BRACE tokens
    - command words and quoted strings produce COMMAND tokens
    - '#' starts a comment until newline
    - newline produces NEWLINE tokens
    """
    tokens: list[tuple[TokenType, str]] = []
    temp: list[str] = []

    is_string = False
    is_comment = False
    close_char: str | None = None

    def add_temp(token_type: TokenType = TokenType.COMMAND) -> None:
        if temp or is_string:
            token = "".join(temp).strip()
            tokens.append((token_type, token))
            temp.clear()

    for char in text.strip():
        if is_string:
            if char == close_char:
                add_temp()
                is_string = False
                close_char = None
            else:
                temp.append(char)
            continue

        if is_comment:
            if char == "\n":
                is_comment = False
                tokens.append((TokenType.NEWLINE, "\n"))
            continue

        if char in "{}":
            add_temp()
            tokens.append((TokenType.BRACE, char))
            continue

        if char in {'"', "'", "`"}:
            add_temp()
            is_string = True
            close_char = char
            continue

        if char == "#":
            add_temp()
            is_comment = True
            continue

        if char == "\n":
            add_temp()
            tokens.append((TokenType.NEWLINE, "\n"))
            continue

        if char in {" ", "\t", "\r"}:
            add_temp()
            continue

        temp.append(char)

    if is_string:
        raise ParseError("Unclosed string literal")

    add_temp()
    tokens.append((TokenType.NEWLINE, "\n"))
    return tokens


def parse(tokens: list[tuple[TokenType, str]]) -> Section:
    """Parse token stream into a root Section node."""
    root = Section()
    selected = root
    current: list[str] = []

    for token_type, token in tokens:
        if token_type == TokenType.BRACE:
            if token == "{":
                node = Section(content=list(current))
                current.clear()
                selected.add_child(node)
                selected = node
            else:
                if current:
                    selected.add_child(Command(content=list(current)))
                    current.clear()
                if selected.parent is None:
                    raise ParseError("Unexpected closing brace '}'")
                selected = selected.parent
            continue

        if token_type == TokenType.COMMAND:
            current.append(token)
            continue

        if token_type == TokenType.NEWLINE and current:
            selected.add_child(Command(content=list(current)))
            current.clear()

    if selected.parent is not None:
        raise ParseError("Unclosed section block: missing '}'")

    return root


def parse_text(text: str) -> Section:
    """Parse source text directly into a tree."""
    return parse(tokenize(text))


_SAFE_TOKEN_RE = re.compile(r"^[^\s{}#\"'`]+$")


def format_text(text: str) -> str:
    """Parse source text and return a normalized KRPG script."""
    return format_section(parse_text(text))


def format_section(section: Section) -> str:
    """Serialize a section tree back into KRPG source text."""
    lines: list[str] = []

    def emit_node(node: Section | Command, depth: int) -> None:
        indent = "\t" * depth

        if isinstance(node, Command):
            lines.append(f"{indent}{_format_tokens(node.content)}")
            return

        if node.name is None:
            lines.append(f"{indent}{{")
        else:
            header = _format_tokens(node.content)
            lines.append(f"{indent}{header} {{" if header else f"{indent}{{")

        for child in node.children:
            emit_node(child, depth + 1)

        lines.append(f"{indent}}}")

    for child in section.children:
        emit_node(child, 0)

    return "\n".join(lines) + ("\n" if lines else "")


def node_to_dict(node: Section | Command) -> dict[str, object]:
    """Convert a node tree into a JSON-serializable dictionary."""
    if isinstance(node, Command):
        return {
            "kind": "command",
            "name": node.name,
            "args": list(node.args),
        }

    return {
        "kind": "section",
        "name": node.name,
        "args": list(node.args),
        "children": [node_to_dict(child) for child in node.children],
    }


def section_to_json(section: Section, *, indent: int = 2) -> str:
    """Serialize a parsed tree into formatted JSON."""
    return json.dumps(node_to_dict(section), ensure_ascii=False, indent=indent)


def _format_tokens(tokens: Sequence[str]) -> str:
    return " ".join(_format_token(token) for token in tokens)


def _format_token(token: str) -> str:
    if token and _SAFE_TOKEN_RE.fullmatch(token):
        return token

    for quote in ('"', "'", "`"):
        if quote not in token:
            return f"{quote}{token}{quote}"

    raise ValueError(f"Cannot format token containing all quote types: {token!r}")
