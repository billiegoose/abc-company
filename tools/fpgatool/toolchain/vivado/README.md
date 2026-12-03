# Local Vivado 2024.2

Qualified on the Intel MacBook using a dedicated Ubuntu 24.04.5 amd64 VirtualBox VM, `abc-vivado-2024.2`. The official Vivado ML Standard installation selects Artix-7; it resides on a persistent Btrfs volume with Zstandard compression. The operator-authorized reduced RTL-only profile is now permanently installed. See [the engineering record](../../../../docs/engineering/vivado-local-environment-2026-12-01.md) for provisioning, admission, evidence and limitations.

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

## Maintained reduced RTL-only profile

`minimal-2024.2-exclusions.txt` lists the exact twelve paths permanently removed from `/opt/Xilinx` after reversible qualification and explicit operator authorization. Both native fixtures passed again after removal, with configuration payloads identical to the original full installation. The entire host environment now occupies approximately 21.18 GB, down from 26.63 GB. Restoring excluded functionality requires a vendor reinstall or equivalent authorized recovery. The list is not a general-purpose uninstall script. GUI, HLS, XSim, embedded development, arbitrary IP and programming workflows are not qualified. Do not apply additional third-party pruning recipes without separate testing and authorization.

## Storage recovery precautions

VirtualBox 7.0.18 experienced persistent SATA discard timeouts during post-pruning TRIM. The dedicated VM was recovered following a successful filesystem flush; the read-only Btrfs scrub and both native implementation tests passed. VirtualBox discard is now disabled on SATA port 2, and the Btrfs fstab entry uses `compress-force=zstd:6,nodiscard,noatime`. Do not run `fstrim` on `/opt/Xilinx`, enable discard on that disk, or attempt compaction during ordinary builds. Use measured host allocation and actual free space for admission; unallocated guest space is not recovered host capacity. Use orderly shutdown after builds. See the engineering record for measured recovery and qualification evidence.

## Build the maintained PipelineC target

With the VM powered off and a matching admitted worktree capacity record
(see [storage retention](../../docs/storage-retention.md)), run:

```sh
./fpga build --target fpgatool/blink --backend vivado
```

The same recipe is directly selectable as `fpgatool/blink-vivado`. The
ordinary Blink recipe still defaults to OpenXC7. Vivado currently supports
the reviewed Blink profile. PipelineC elaborates in the pinned Podman/Nix
environment with explicit registers. The adapter reads the ordered RTL closure
at the final implementation boundary and stages VHDL plus the checked-in
Vivado XDC. Vivado performs native synthesis through bitstream generation.

The adapter uses the T18 SSH identity and host key, validates the tool mount,
and stages a private attempt on guest tmpfs. Batch invocations are bounded,
and reports and checkpoints are collected by filename before orderly guest
shutdown. Keep the shared lease until the VM is powered off and host usage
has been reconciled. The host attempt records SHA-256 identities for the
staged inputs and collected evidence. The routed design must pass separate
routing, coverage, setup and hold checks before bitstream generation.

Use the provisioned local Podman machine and pinned image. The adapter
checks the worktree, compiler cache, Podman backing image and VirtualBox
backing paths against the admitted host volume. It preflights the bounded
setup, elaboration, VM boot, guest batch and transfer phases separately.
Report collection budgets each file from its guest byte count before
starting SCP. The routed I/O report must match all 29 canonical Basys 3
Blink pin assignments and their electrical settings before packing.

### Provision the pinned elaboration environment

Provisioning can download and build the OpenXC7 shell. Run it separately
under a shared capacity lease whose measured budget includes that work.
From the repository root on the Intel Mac, with the provisioned Podman
machine running and its pinned Nix image and volume available:

```sh
profile=$(PYTHONPATH=tools/fpgatool python3 -c 'import fpgatool; from vivado_backend import nix_profile; print(nix_profile(fpgatool))')
image=$(PYTHONPATH=tools/fpgatool python3 -c 'import fpgatool; print(fpgatool.lock_config()["container"]["nix_image"])')
podman run --rm --pull=never -v fpgatool-nix:/nix \
  -v "$PWD/tools/fpgatool:/workspace:ro" "$image" \
  nix --extra-experimental-features 'nix-command flakes' develop \
  --profile "$profile" path:/workspace/toolchain --command true
```

The profile name identifies the pinned image, architecture, and flake
inputs. The build checks the profile and all store references before
elaboration. Elaboration uses the resolved store path with the Nix
volume mounted read-only and container networking disabled. Refresh the
profile in a separately admitted operation when pins change.
