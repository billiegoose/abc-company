"""Graph and scalar state diagnostics keep physical UART I/O in one admission."""

import json
from contextlib import nullcontext
from types import SimpleNamespace
from uuid import uuid4

import pytest
from scripts.boards.red2_basys3 import diagnose_memory, diagnose_state


@pytest.fixture
def diagnostic(tmp_path, monkeypatch):
    import applepie

    def write_json(name, value):
        path = tmp_path / name
        path.write_text(json.dumps(value))
        return path

    source = tmp_path / "machine.py"
    source.touch()
    image = tmp_path / "red2_basys3.bit"
    image.touch()
    image_hash = diagnose_state.sha(image)
    write_json(
        "provenance.json",
        {
            "mapped_core_path": str(source),
            "candidate_source_sha256": diagnose_state.sha(source),
        },
    )
    write_json("board-placement-options.json", {"burst_clock": True})
    build = write_json(
        "build-result.json", {"built": True, "files_sha256": {image.name: image_hash}}
    )
    loaded = write_json(
        "loaded.json",
        {
            "loaded_on_board": True,
            "bitstream_sha256": image_hash,
            "build_result_sha256": diagnose_state.sha(build),
        },
    )
    log = tmp_path / "diagnostic.json"
    software = ["--prepared", str(tmp_path), "--log", str(log)]
    physical = [
        "--port",
        "/dev/mock",
        "--image",
        str(image),
        "--load-result",
        str(loaded),
    ]
    state = {"sequence": 0, "lease_token": str(uuid4())}
    monkeypatch.setenv("PGC_SESSION_ID", "asgard-diagnostic-test")
    monkeypatch.setattr(applepie.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        applepie, "credentials", lambda session: nullcontext((state, lambda: None))
    )
    monkeypatch.setattr(diagnose_state, "PortLayout", lambda top: None)
    monkeypatch.setattr(diagnose_state, "state_layout", lambda _: (0, 0, []))
    monkeypatch.setattr(
        diagnose_state,
        "RTLServer",
        lambda top: SimpleNamespace(
            binary=source,
            exchange=lambda cmd: 0,
            close=lambda: None,
        ),
    )
    return applepie, software, physical, log


@pytest.mark.parametrize("module", [diagnose_memory, diagnose_state])
@pytest.mark.parametrize("admitted", [False, True])
def test_physical_diagnostics_admit_before_open_and_finish_after_close(
    diagnostic, monkeypatch, module, admitted
):
    applepie, software, physical, log = diagnostic
    events = []
    words = {}

    def broker(session, name, **fields):
        events.append(name)
        if name == "begin_operation" and not admitted:
            raise applepie.Denied("lease_yielding")
        return {"operation_token": str(uuid4())}

    class Serial:
        def __init__(self, port):
            assert applepie.remaining(required=True) > 0
            events.append("open")

        def exchange(self, command, sequence):
            assert applepie.remaining(required=True) > 0
            index = (command >> 4) & 0xFFFF
            if command & 15 == 2:
                words[index] = command >> 20
            return words.get(index, 0) << diagnose_memory.MEMORY_READ_OFFSET

        def close(self):
            assert applepie.remaining(cleanup=True, required=True) > 0
            events.append("close")

    monkeypatch.setattr(applepie, "request", broker)
    monkeypatch.setattr(module, "SerialLink", Serial)
    if admitted:
        module.main(software + physical)
        assert events == ["begin_operation", "open", "close", "finish_operation"]
    else:
        with pytest.raises(applepie.Denied, match="lease_yielding"):
            module.main(software + physical)
        assert events == ["begin_operation"]
    assert ("error" not in json.loads(log.read_text())) is admitted


def test_scalar_state_rtl_only_stays_lease_free(diagnostic, monkeypatch):
    applepie, software, _, log = diagnostic

    def unexpected(*args, **kwargs):
        pytest.fail("RTL-only check requested hardware")

    monkeypatch.setattr(applepie, "credentials", unexpected)
    monkeypatch.setattr(diagnose_state, "SerialLink", unexpected)
    diagnose_state.main(software)
    record = json.loads(log.read_text())
    assert record["rtl"]["passed"]
    assert record["physical"] is None
