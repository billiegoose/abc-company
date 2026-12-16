"""Operator-authorized resizing of the existing, quiescent Nix project quota."""
import argparse
import fcntl
import json
from pathlib import Path
import shutil
import subprocess

from nix_execution import (MARGIN, WRITE_MARGIN, guest_available, machine,
                           podman_storage, provisioned_store, require_guest_quota,
                           snapshot_free, podman_json)
from storage_policy import (capacity_lease_path, load_policy, read_capacity_owner,
                            require_no_unresolved_nix)


def quota_plan(quota, additional_bytes, additional_inodes, host_free, guest_free, reserve):
    """Size the hard limit from current use, never from the previous limit."""
    if (type(additional_bytes) is not int or additional_bytes < 1024
            or additional_bytes % 1024 or type(additional_inodes) is not int
            or additional_inodes < 0):
        raise ValueError('requested byte headroom must be positive and block-aligned; inode headroom must be nonnegative')
    if additional_bytes + WRITE_MARGIN > host_free - reserve:
        raise ValueError('quota headroom plus writer margin breaches host reserve')
    if additional_bytes + MARGIN > guest_free:
        raise ValueError('quota headroom exceeds guest availability')
    return {'project': quota['project'],
            'hard_bytes': quota['used_bytes'] + additional_bytes,
            'hard_inodes': quota['used_inodes'] + additional_inodes if additional_inodes else 0}


def available_for_quota(record, backing):
    """Check both allocation pools; an external backing must be inventoried."""
    home = Path.home()
    if backing.stat().st_dev != home.stat().st_dev and (
            record.get('accounting_complete') is not True or
            record.get('podman_includes_guest_nix') is not True or
            record.get('podman_backing_path') != str(backing)):
        raise ValueError('external backing is not in the capacity inventory')
    return min(shutil.disk_usage(home).free, shutil.disk_usage(backing).free)


def resize(workspace, owner, additional_bytes, additional_inodes):
    def check_owner():
        require_no_unresolved_nix()
        content, _ = read_capacity_owner(owner)
        record = json.loads(content)
        if record.get('decision') != 'maintenance-only' or record.get('workspace') != str(workspace.resolve()):
            raise ValueError('exclusive operator-authorized quota maintenance lease required')
        return record

    def quiescent():
        check_owner()
        if podman_json('ps', '--format', 'json'):
            raise ValueError('running containers prevent quota maintenance')

    record = check_owner()
    with capacity_lease_path().with_suffix('.scratch.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        quiescent()
        _, mount = provisioned_store()
        config, backing = podman_storage()
        home = Path.home()
        if (backing.suffix != '.raw' or backing.stat().st_size <= 0
                or any(p.stat().st_dev != home.stat().st_dev for p in (workspace, config))
                or not snapshot_free(backing)):
            raise ValueError('unverified backing filesystem or snapshots')
        machine('sync', timeout=60)
        before = require_guest_quota(mount)
        reserve = load_policy()['minimum_host_free_bytes']
        quiescent()
        host_actual = shutil.disk_usage(home).free
        backing_actual = shutil.disk_usage(backing).free
        host_free = available_for_quota(record, backing)
        guest_free = guest_available('/var')
        plan = quota_plan(before, additional_bytes, additional_inodes, host_free, guest_free, reserve)
        # The cooperative lease excludes other admitted operations. The caller
        # must also establish that no out-of-band store writer is active.
        quiescent()
        if quota_plan(before, additional_bytes, additional_inodes,
                      available_for_quota(record, backing), guest_available('/var'), reserve) != plan:
            raise ValueError('quota plan changed')
        machine('sudo', '-n', 'xfs_quota', '-x', '-c',
                f"limit -p bhard={plan['hard_bytes']//1024}k {'isoft=0 ' if not plan['hard_inodes'] else ''}ihard={plan['hard_inodes']} {plan['project']}",
                '/var', timeout=60)
        after = require_guest_quota(mount)
        if any(after[key] != value for key, value in plan.items()):
            raise ValueError('quota adjustment not independently verified')
        if (after['used_bytes'] != before['used_bytes']
                or after['used_inodes'] != before['used_inodes']):
            raise ValueError('unexpected allocation during quota maintenance')
        quiescent()
        final_free = available_for_quota(record, backing)
        if additional_bytes + WRITE_MARGIN > final_free - reserve:
            raise ValueError('host capacity changed during maintenance; reconcile quota before release')
        return {'before': before, 'after': after, 'host_available_before': host_actual,
                'host_available_after': shutil.disk_usage(home).free,
                'backing_available_before': backing_actual,
                'backing_available_after': shutil.disk_usage(backing).free,
                'limiting_available_before': host_free,
                'limiting_available_after': final_free, 'guest_available_before': guest_free,
                'availability_basis': 'minimum of host and Podman backing volumes',
                'podman_backing_path': str(backing),
                'minimum_host_free_bytes': reserve, 'required_writer_reservation_bytes': additional_bytes + WRITE_MARGIN}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capacity-owner-sha256', required=True)
    parser.add_argument('--additional-bytes', required=True, type=int)
    parser.add_argument('--additional-inodes', required=True, type=int, help='inode headroom; 0 removes both inode limits')
    args = parser.parse_args()
    try:
        print(json.dumps(resize(Path(__file__).resolve().parents[2],
                                args.capacity_owner_sha256, args.additional_bytes,
                                args.additional_inodes), indent=2))
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'Quota maintenance failed; reconcile before releasing lease: {exc}\n')


if __name__ == '__main__':
    main()
