#!/usr/bin/env bash
# Run in the migration container with a dedicated NBD device and read-only VDI.
set -euo pipefail
dev=/dev/nbd0
source=/source.vdi
tools=/opt/Xilinx
output=/output/vivado.squashfs
test ! -e "$output"
mkdir -p "$tools"
qemu-nbd --read-only --format=vdi --connect="$dev" "$source"
cleanup() {
    status=$?
    if mountpoint -q "$tools"; then umount "$tools" || status=1; fi
    qemu-nbd --disconnect "$dev" || status=1
    exit "$status"
}
trap cleanup EXIT
for ((i=0; i<30; i++)); do
    if [[ $(blockdev --getsize64 "$dev") != 0 ]]; then break; fi
    sleep 1
done
test "$(blockdev --getro "$dev")" = 1
test "$(blkid -p -s UUID -o value "$dev")" = 1334032c-987a-4d68-9fd4-36086244cd8a
mount -t btrfs -o ro,nologreplay,nodiscard "$dev" "$tools"
test -x "$tools/Vivado/2024.2/bin/vivado"
umask 077
# The private host image and private guest mount protect access. Grant read and
# traversal inside the image because the rootless Podman namespace remaps UIDs.
mksquashfs "$tools" "$output" -noappend -comp zstd -Xcompression-level 3 -processors 4 \
    -action 'mode(a+rX)@true'
unsquashfs -stat "$output"
