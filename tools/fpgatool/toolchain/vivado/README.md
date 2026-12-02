# Local Vivado 2024.2

Qualified on the Intel MacBook using a dedicated Ubuntu 24.04.5 amd64 VirtualBox VM, `abc-vivado-2024.2`. The official Vivado ML Standard installation selects Artix-7; it resides on a persistent Btrfs volume with Zstandard compression. See [the engineering record](../../../../docs/engineering/vivado-local-environment-2026-12-01.md) for provisioning, admission, evidence and limitations.

## Invoke from the host

Acquire the shared build-capacity lease first, check actual host headroom, and keep the lease until all descendants stop and the guest is shut down. From the repository root, in Bash:

```bash
set -euo pipefail
root="$HOME/.local/share/abc-company/vivado/2024.2"
ssh_opts=(-i "$root/guest_ed25519" -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$root/known_hosts" -o ConnectTimeout=5 -o ConnectionAttempts=1 -o ServerAliveInterval=5 -o ServerAliveCountMax=2)
remote() { ssh "${ssh_opts[@]}" -p 22218 vivado@127.0.0.1 "$@"; }
vm=abc-vivado-2024.2
state=$(VBoxManage showvminfo "$vm" --machinereadable | sed -n 's/^VMState="\([^"]*\)"$/\1/p')
case "$state" in
    poweroff) VBoxManage startvm "$vm" --type headless ;;
    running) ;;
    *) printf 'Unexpected VM state: %s\n' "$state" >&2; exit 1 ;;
esac
# Bounded readiness probe; retain strict host-key verification.
ready=0
for ((i=0; i<30; i++)); do
    if remote true; then ready=1; break; fi
    if ((i<29)); then sleep 2; fi
done
if [[ "$ready" != 1 ]]; then
    echo 'Vivado guest did not become SSH-ready; inspect the VM before proceeding.' >&2
    exit 1
fi
remote 'findmnt -R /opt/Xilinx && test "$(findmnt -n -o UUID -T /opt/Xilinx)" = 1334032c-987a-4d68-9fd4-36086244cd8a && /opt/Xilinx/Vivado/2024.2/bin/vivado -version'
attempt=$(remote 'mkdir -p "$HOME/abc-vivado-attempts" && mktemp -d "$HOME/abc-vivado-attempts/smoke.XXXXXXXX"')
scp "${ssh_opts[@]}" -P 22218 tools/fpgatool/toolchain/vivado/smoke/{blink.v,blink.xdc,smoke.tcl} "vivado@127.0.0.1:$attempt/"
remote "cd '$attempt' && /opt/Xilinx/Vivado/2024.2/bin/vivado -mode batch -source smoke.tcl -log vivado.log -journal vivado.jou"
```

For the primitive fixture, transfer `primitives.v`, `primitives.tcl` and `blink.xdc` into another fresh attempt and use `-source primitives.tcl`. Each script checks the exact part/release, fully routed status, nonnegative setup and hold slack, and bitstream generation. The primitive script also asserts BRAM, DSP and MMCM presence. No board access is performed. Preserve reports and source hashes, inspect warnings, shut down via `remote 'sudo shutdown -h now'`, verify powered-off state and reconcile host storage before releasing the lease.

## Reduced RTL-only candidate

`minimal-2024.2-exclusions.txt` is the exact tested list of paths relative to `/opt/Xilinx`. This is **not** an uninstall script or a guarantee that all Vivado functionality works without these directories. To reproduce the experiment, hold the exclusive capacity lease, ensure no Vivado or installer processes are active, check that all listed paths exist, and move each into a dedicated same-filesystem quarantine preserving its relative path. Run both fixtures in fresh attempt directories. Restore every moved directory to its original path, verify restoration, and remove only the now-empty quarantine. Do not overwrite conflicts. If interrupted, restore the recorded quarantine before running any other task. The full installation is the maintained local baseline. No actual minimum compressed footprint has been established; the tested exclusions were reversible and did not reclaim physical disk space. Avoid applying third-party 2025.2 pruning recipes directly to 2024.2.
