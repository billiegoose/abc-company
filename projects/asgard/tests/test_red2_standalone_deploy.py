"""Standalone qualification keeps every board stage inside one admission."""

import json
from contextlib import contextmanager, nullcontext
from uuid import uuid4

import pytest
from scripts.boards.red2_standalone import deploy


@pytest.fixture
def commissioning(tmp_path, monkeypatch):
    import applepie

    image = tmp_path / "program.bin"
    image.write_bytes(b"program")
    (tmp_path / "red2_basys3.bit").write_bytes(b"bitstream")
    log = tmp_path / "deployment.json"
    args = [
        "--prepared",
        str(tmp_path),
        "--image",
        str(image),
        "--log",
        str(log),
        "--serial",
        "mock-serial",
        "--port",
        "mock-uart",
        "--observe-seconds",
        "900",
        "--persistent",
    ]
    state = {"sequence": 0, "lease_token": str(uuid4())}
    monkeypatch.setenv("PGC_SESSION_ID", "asgard-commissioning-test")
    monkeypatch.setattr(applepie.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        applepie, "credentials", lambda session: nullcontext((state, lambda: None))
    )
    monkeypatch.setattr(deploy, "verify", lambda *_: None)
    import programming.activity
    original_artifact = programming.activity.artifact
    monkeypatch.setattr(programming.activity, "artifact", lambda path: original_artifact(path) if path.exists() else {"filename": path.name})
    return applepie, args, log, state


@pytest.mark.parametrize("has_lease", [False, True])
def test_denied_deployment_never_touches_uart_or_attempts_restore(
    commissioning, monkeypatch, has_lease
):
    applepie, args, log, state = commissioning
    if not has_lease:
        del state["lease_token"]

    def deny(*args, **kwargs):
        raise applepie.Denied("lease_yielding")

    def unexpected_hardware(*args, **kwargs):
        pytest.fail("board I/O without admission")

    monkeypatch.setattr(applepie, "request", deny)
    for name in ("cmd_program_data", "run_hardware", "receiver"):
        monkeypatch.setattr(deploy, name, unexpected_hardware)
    with pytest.raises(applepie.LeaseError, match=r"lease_yielding|check out"):
        deploy.main(args)
    record = json.loads(log.read_text())
    assert not record["passed"]
    assert record["stages"] == []
    assert "restore_error" not in record


@pytest.mark.parametrize("observe_fails", [False, True])
def test_deployment_stages_and_restoration_finish_inside_admission(
    commissioning, monkeypatch, observe_fails
):
    applepie, args, log, _ = commissioning
    events = []

    def broker(session, command, **fields):
        events.append(command)
        if command == "begin_operation":
            assert fields["budget_seconds"] == 3300
        return {"operation_token": str(uuid4())}

    def check_stage(name):
        assert applepie.remaining(required=True) > 0
        events.append(name)

    def program_data(args):
        assert args.ftdi_serial == "mock-serial"
        assert args.offset == deploy.FLASH_OFFSET
        check_stage("program-data")

    @contextmanager
    def receiver(port):
        check_stage("open-uart")
        try:
            yield 1234
        finally:
            check_stage("close-uart")

    def observe(*args):
        check_stage("observe")
        if observe_fails:
            raise ValueError("unexpected UART")
        return {"received_hex": "2e"}

    def programmer(command, **kwargs):
        kwargs["stdout"].write("ir: 1 isc_done 1 isc_ena 0 init 1 done 1\nVerifying write\nReading : [====] 100%\n")
        if str(command[-1]).endswith("red2-basys3-shared-multiplier/red2_basys3.bit"):
            check_stage("restore")
        elif "--write-flash" in command:
            check_stage("program-config")
        elif "--reset" in command:
            check_stage("reset")
        else:
            check_stage("load-sram")

    monkeypatch.setattr(applepie, "request", broker)
    monkeypatch.setattr(deploy, "cmd_program_data", program_data)
    monkeypatch.setattr(deploy, "receiver", receiver)
    monkeypatch.setattr(deploy, "observe", observe)
    monkeypatch.setattr(deploy, "run_hardware", programmer)
    monkeypatch.setattr(deploy.termios, "tcflush", lambda *args: None)
    if observe_fails:
        with pytest.raises(ValueError, match="unexpected UART"):
            deploy.main(args)
        last_stages = ["restore"]
    else:
        deploy.main(args)
        last_stages = [
            "open-uart",
            "program-config",
            "observe",
            "close-uart",
            "open-uart",
            "reset",
            "observe",
            "close-uart",
        ]
    assert [e for e in events if e not in ("begin_activity", "end_activity")] == [
        "begin_operation",
        "program-data",
        "open-uart",
        "load-sram",
        "observe",
        "close-uart",
        *last_stages,
        "finish_operation",
    ]
    assert json.loads(log.read_text())["passed"] is not observe_fails
