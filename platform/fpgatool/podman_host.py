"""Shared host Podman storage and lifecycle primitives."""
import json
from pathlib import Path
import subprocess


def check_storage(reservation, required, *paths):
    for path in paths:
        path = path.resolve()
        while not path.exists():
            path = path.parent
        reservation.check_scratch(path, required)


def remove_container(name, *, quiet=False):
    # A capacity failure leaves a limited write margin. Skip the default
    # ten-second grace period so the guest writer stops promptly.
    subprocess.run(['podman', 'rm', '--force', '--ignore', '--time=0', name], check=True, timeout=20,
                   **({'stdout': subprocess.DEVNULL} if quiet else {}))


def podman_storage():
    info = json.loads(subprocess.check_output(
        ['podman', 'machine', 'inspect', '--format', '{{json .}}'], text=True, timeout=15))
    config = Path(info['ConfigDir']['Path']) / (info['Name'] + '.json')
    backing = Path(json.loads(config.read_text())['ImagePath']['Path']).resolve(strict=True)
    return config, backing
