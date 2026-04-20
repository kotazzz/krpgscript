from __future__ import annotations

from pathlib import Path

from krpgscript import Command, Section, compile_project


def _write(path: Path, content: str) -> None:
    path.write_text(content.strip() + "\n", encoding="utf-8")


def test_include_schema_and_type_coercion(tmp_path: Path) -> None:
    schema = tmp_path / "types.krpg"
    script = tmp_path / "main.krpg"

    _write(
        schema,
        """
        root {
            init
        }
        init {
            pass int
        }
        """,
    )

    _write(
        script,
        """
        !include types.krpg
        init {
            pass 1
        }
        """,
    )

    project = compile_project(script)
    init = project.root.get("init", command=False, section=True)
    assert isinstance(init, Section)

    command = init.get("pass", command=True, section=False)
    assert isinstance(command, Command)
    assert command.args[0] == 1


def test_overloaded_child_name_command_and_section(tmp_path: Path) -> None:
    schema = tmp_path / "types.krpg"
    script = tmp_path / "main.krpg"

    _write(
        schema,
        """
        root {
            action
        }
        say string...
        require ...
        action {
            require?... ...
            require?... ... {
                say...
            }
        }
        """,
    )

    _write(
        script,
        """
        !include types.krpg
        action {
            require quest alpha stage 1
            require quest alpha stage 1 {
                say done
            }
        }
        """,
    )

    project = compile_project(script)
    action = project.root.get("action", command=False, section=True)
    assert isinstance(action, Section)
    assert action.has("require", command=True, section=False)
    assert action.has("require", command=False, section=True)


def test_anonymous_section_uses_identifier_when_needed(tmp_path: Path) -> None:
    schema = tmp_path / "types.krpg"
    script = tmp_path / "main.krpg"

    _write(
        schema,
        """
        root {
            items
        }
        stack int:0:10
        items {
            item*... string string {
                stack?...
            }
        }
        """,
    )

    _write(
        script,
        """
        !include types.krpg
        items {
            blade "Нож" {
                stack 3
            }
        }
        """,
    )

    project = compile_project(script)
    items = project.root.get("items", command=False, section=True)
    assert isinstance(items, Section)

    blade = items.get("blade", command=False, section=True)
    assert isinstance(blade, Section)

    stack = blade.get("stack", command=True, section=False)
    assert isinstance(stack, Command)
    assert stack.args[0] == 3


def test_real_bs_script_is_semantically_valid_and_typed() -> None:
    script = Path("examples/bs/main.krpg")

    project = compile_project(script)

    init = project.root.get("init", command=False, section=True)
    assert isinstance(init, Section)
    pass_command = init.get("pass", command=True, section=False)
    assert isinstance(pass_command, Command)
    assert pass_command.args[0] == 1

    items = project.root.get("items", command=False, section=True)
    assert isinstance(items, Section)
    throwing_knife = items.get("throwing_knife", command=False, section=True)
    assert isinstance(throwing_knife, Section)
    stack = throwing_knife.get("stack", command=True, section=False)
    assert isinstance(stack, Command)
    assert stack.args[0] == 10
