"""A rejected image or failed flash write must never trigger a board restart."""

import json
import subprocess
from contextlib import nullcontext
from types import SimpleNamespace
from uuid import uuid4

import pytest
from scripts.boards.red2_standalone import run


def test_explicit_quantum_overrides_program_budget():
    source = run.ROOT / "examples/uart-alphanumerics.thor"
    assert run.quantum_for(source, None) == 20
    assert run.quantum_for(source, 5) == 5
    # Invalid explicit values must reach the compiler's rejection, not silently
    # select a different budget before programming the board.
    assert run.quantum_for(source, 0) == 0


def test_external_program_does_not_inherit_budget_by_filename(tmp_path):
    assert run.quantum_for(tmp_path / "uart-alphanumerics.thor", None) == 5


@pytest.fixture
def runner(monkeypatch, tmp_path):
    source = tmp_path / "program.thor"
    source.write_text("(UART-TX 65)")
    tool = tmp_path / "tools/fpgatool/fpgatool.py"
    tool.parent.mkdir(parents=True)
    tool.touch()
    monkeypatch.setattr(run, "ROOT", tmp_path)
    monkeypatch.setattr(run.shutil, "which", lambda name: "/mock/programmer")
    monkeypatch.setattr(
        run,
        "compile_image",
        lambda *args: (b"image", {"command_count": 1, "sha256": "digest"}),
    )
    monkeypatch.setattr(run.sys, "argv", ["fpga", str(source)])
    return tmp_path


def test_image_rejection_never_touches_board(runner, monkeypatch):
    attempts = []

    def reject(*args):
        raise ValueError("image does not match hardware")

    monkeypatch.setattr(run, "verify", reject)
    monkeypatch.setattr(run, "cmd_program_data", attempts.append)
    monkeypatch.setattr(run, "run_hardware", attempts.append)
    with pytest.raises(ValueError, match="does not match hardware"):
        run.main()
    assert attempts == []


def test_compile_only_does_not_request_admission(runner, monkeypatch):
    monkeypatch.setattr(run, "verify", lambda *args: None)
    monkeypatch.setattr(run.sys, "argv", [*run.sys.argv, "--compile-only"])
    monkeypatch.setattr(run, "operation", lambda: pytest.fail("compile-only admitted"))
    run.main()
    assert list(runner.glob("build/red2-standalone/programs/*/program.bin"))


def test_failed_flash_write_never_restarts_board(runner, monkeypatch):
    attempts = []
    monkeypatch.setattr(run, "verify", lambda *args: None)

    def fail(args):
        attempts.append(args)
        raise subprocess.CalledProcessError(1, "program-data")

    monkeypatch.setattr(run, "operation", nullcontext)
    monkeypatch.setattr(run, "cmd_program_data", fail)
    monkeypatch.setattr(run, "run_hardware", attempts.append)
    with pytest.raises(subprocess.CalledProcessError):
        run.main()
    assert len(attempts) == 1
    assert attempts[0].offset == run.FLASH_OFFSET
    receipt_path = next(runner.glob("build/red2-standalone/programs/*/deployment.json"))
    receipt = json.loads(receipt_path.read_text())
    assert not receipt["passed"]
    assert receipt["stages"] == []
    assert "error" in receipt


@pytest.mark.parametrize("runner_name", ["standalone", "live"])
def test_runners_refuse_draining_owner_and_finish_admitted_session(
    runner, runner_name, monkeypatch
):
    import applepie
    from scripts.boards.red2_basys3 import run as live

    events = []
    state = {"sequence": 0, "lease_token": str(uuid4())}
    draining = True
    monkeypatch.setenv("PGC_SESSION_ID", "asgard-test")
    monkeypatch.setattr(applepie.Path, "home", lambda: runner)
    monkeypatch.setattr(
        applepie, "credentials", lambda session: nullcontext((state, lambda: None))
    )

    def broker(session, name, **fields):
        events.append(name)
        if name == "begin_operation" and draining:
            raise applepie.Denied("lease_yielding")
        return {"operation_token": str(uuid4())}

    monkeypatch.setattr(applepie, "request", broker)

    def transfer(name):
        nonlocal draining
        assert applepie.remaining(required=True) > 0
        events.append(name)
        draining = True  # A handoff begins during the first admitted transfer.

    if runner_name == "standalone":
        monkeypatch.setattr(run, "verify", lambda *args: None)
        monkeypatch.setattr(run, "cmd_program_data", lambda args: transfer("write"))
        monkeypatch.setattr(run, "run_hardware", lambda argv: transfer("reset"))
        main = run.main
        stages = ["write", "reset"]
    else:
        (runner / "red2_basys3.bit").touch()
        hw = SimpleNamespace(
            SystemClockSource=object,
            TextRed2IoHost=lambda **kw: None,
            terminal_input_mode=lambda stream: nullcontext(),
        )
        monkeypatch.setattr(live, "runtime", lambda: hw)
        monkeypatch.setattr(live, "compile_program", lambda *args: (None, None, None))
        monkeypatch.setattr(
            live,
            "verify_preparation",
            lambda *args: ({"candidate_source_sha256": "fixture"}, None),
        )
        def programmer(*a, **kw):
            transfer("load")
            kw["stdout"].write("ir: 1 isc_done 1 isc_ena 0 init 1 done 1\n")
        monkeypatch.setattr(live, "run_hardware", programmer)
        monkeypatch.setattr(
            live,
            "execute",
            lambda device, *a, **kw: (
                device.exchange(0, 0) or {"completed": False, "status": "fixture"}
            ),
        )

        def open_uart(port):
            transfer("open")
            return SimpleNamespace(
                timeout=3,
                exchange=lambda *args: transfer("uart"),
                close=lambda: transfer("close"),
            )

        monkeypatch.setattr(live, "SerialLink", open_uart)

        def main():
            live.main(
                [
                    "--expr",
                    "7",
                    "--prepared",
                    str(runner),
                    "--serial",
                    "fake",
                    "--port",
                    "fake",
                    "--log",
                    str(runner / f"run-{len(events)}.json"),
                ]
            )

        stages = ["load", "open", "uart", "close"]
    with pytest.raises(applepie.Denied, match="lease_yielding"):
        main()
    assert events == ["begin_operation"]
    draining = False
    main()
    assert [e for e in events if e not in ("begin_activity", "end_activity")] == ["begin_operation", "begin_operation", *stages, "finish_operation"]
    with pytest.raises(applepie.Denied, match="lease_yielding"):
        main()
    assert events[-2:] == ["finish_operation", "begin_operation"]
