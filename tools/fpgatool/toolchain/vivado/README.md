# Local Vivado 2024.2

Vivado runs in an Ubuntu 24.04 amd64 container on the local Podman machine.
The proprietary Artix-7 installation lives outside the runtime image, in a
private read-only Zstandard-compressed SquashFS image on the Podman machine's
native filesystem. The runtime needs an
x86-64 Podman machine with the host home directory shared into the guest.
Use the machine's default rootless connection.

The [engineering record](../../../../docs/engineering/vivado-local-environment-2026-12-01.md)
documents the original installation, its RTL-only scope, and the earlier
Podman fixture results. The original VDI can recover the same installation
without booting the old guest. Keep the original until the migrated image has
been verified.

## Build the maintained PipelineC target

With a matching admitted worktree capacity record
(see [storage retention](../../docs/storage-retention.md)), run:

```sh
./fpga build --target fpgatool/blink --backend vivado
```

The same recipe is directly selectable as `fpgatool/blink-vivado`. The
ordinary Blink recipe defaults to OpenXC7. PipelineC elaborates in the pinned
Podman/Nix environment. Vivado synthesizes the ordered VHDL closure and
implements it with the reviewed Basys 3 XDC. Routing, timing coverage,
setup, hold and exact pin assignments gate bitstream generation.

The adapter mounts the installation read-only inside the Podman machine for
the lifetime of the attempt. Both Vivado phases use offline, rootless
containers and the exact locally inspected runtime image ID. The build
records reports, checkpoints and container logs in the attempt directory.
The packing container receives the accepted routed checkpoint read-only.
Keep the capacity lease until the containers stop, the image is unmounted,
and host usage has been reconciled.

## Provision the runtime and migrate the installation

Provisioning downloads Ubuntu runtime packages and creates a second compressed
copy of the installation. Admit the peak space for both copies, image
layers and scratch under the shared capacity lease. Check host headroom and
guest free space before and during conversion. Quiesce any other use of the
source disk and of the guest NBD device. Run from the repository root on the Intel Mac:

```bash
set -euo pipefail
umask 077
profile="$PWD/tools/fpgatool/toolchain/vivado"
base="$HOME/.local/share/abc-company/vivado/2024.2"
source="$base/abc-vivado-2024.2/vivado-compressed.vdi"
test -f "$source"
podman machine ssh 'test ! -d /sys/module/nbd'
podman build --target runtime -t localhost/abc-vivado-runtime:2024.2 "$profile"
podman machine ssh "sudo -n podman build --target migration -t localhost/abc-vivado-migration:2024.2 '$profile'"
podman machine ssh "bash -s" <<GUEST
set -euo pipefail
umask 077
install_dir="\$HOME/.local/share/abc-company/vivado/2024.2"
mkdir -p "\$install_dir"
test ! -e "\$install_dir/vivado.squashfs"
scratch=\$(mktemp -d "\$install_dir/migration.XXXXXXXX")
sudo -n modprobe nbd nbds_max=1 max_part=0
trap 'sudo -n rmmod nbd' EXIT
sudo -n udevadm settle --timeout=10
sudo -n podman run --rm --pull=never --network=none \
  --security-opt label=disable --cap-add SYS_ADMIN --device /dev/nbd0 \
  -v '$source:/source.vdi:ro' -v "\$scratch:/output:rw" \
  -v '$profile/migrate-vdi.sh:/migrate-vdi.sh:ro' \
  localhost/abc-vivado-migration:2024.2 bash /migrate-vdi.sh
sudo -n chown "\$(id -u):\$(id -g)" "\$scratch/vivado.squashfs"
chmod 600 "\$scratch/vivado.squashfs"
ln "\$scratch/vivado.squashfs" "\$install_dir/vivado.squashfs"
rm "\$scratch/vivado.squashfs"
rmdir "\$scratch"
GUEST
```

The converter checks the original Btrfs volume UUID and mounts with log replay
and discard disabled. It reads the files directly into SquashFS, avoiding an
intermediate uncompressed disk. The image is published to the private guest
installation directory. Stop a failed conversion and verify the migration
container, NBD attachment and mount are gone before releasing the lease.
A failed conversion can leave a partial image in its private staging directory.
The runtime uses the published image and the original VDI remains available
for recovery.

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
