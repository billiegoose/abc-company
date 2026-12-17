"""Guard routine simulation containers using the shared capacity policy."""
import subprocess
import signal
import time
import uuid
from pathlib import Path
from build_guard import build_guard
from podman_host import podman_storage, remove_container
from nix_execution import create_marker, verify_absent


def run_simulation(command, workspace):
    try:
        return _run_simulation(command, workspace)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f'Simulation blocked: {error}', flush=True)
        return 125


def _run_simulation(command, workspace):
    with build_guard(workspace) as guard:
        guard.paths.update(podman_storage())
        guard.check()
        name = 'abc-regression-' + uuid.uuid4().hex
        marker = create_marker(name, Path(workspace), 'regression')
        def interrupted(signum, frame):
            raise KeyboardInterrupt

        previous = signal.signal(signal.SIGTERM, interrupted)
        try:
            with subprocess.Popen([*command[:2], '--name', name, '--timeout', '7200', *command[2:]]) as child:
                try:
                    deadline = time.monotonic() + 7200
                    while child.poll() is None:
                        guard.check()
                        if time.monotonic() >= deadline:
                            print('Simulation timed out', flush=True)
                            return 124
                        time.sleep(1)
                    return child.returncode
                finally:
                    if child.poll() is None:
                        child.kill()
        finally:
            try:
                remove_container(name)
                verify_absent(name)
                marker.unlink()
            finally:
                signal.signal(signal.SIGTERM, previous)
