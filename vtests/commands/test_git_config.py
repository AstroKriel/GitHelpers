## { SCRIPT

##
## === DEPENDENCIES
##

## stdlib
from pathlib import Path

## third-party
import pytest

## personal
from huginn import manage_cli

## local
from git_helpers import user_interface

##
## === HELPERS
##


def _run(
    command_name: str,
) -> None:
    manage_cli.run_cli(
        command_line_tool=user_interface.COMMAND_LINE_TOOL,
        argv=[command_name],
    )


##
## === TESTS
##


def test_set_global_config_leaves_the_other_global_file_alone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    other_path = tmp_path / ".config" / "git" / "config"
    other_path.parent.mkdir(parents=True)
    other_text = "[user]\n\tname = Someone\n"
    other_path.write_text(other_text)
    _run("set-global-config")
    assert other_path.read_text() == other_text
    assert "rebase = true" in (tmp_path / ".gitconfig").read_text()
    capsys.readouterr()
    _run("show-global-config")
    assert "(unset)" not in capsys.readouterr().out


## } SCRIPT
