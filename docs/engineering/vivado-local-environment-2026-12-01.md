# Local Vivado environment — Task 18, 2026-12-01

**Original provisioning — Vivado ML Standard 2024.2 is installed locally on the Intel MacBook in the dedicated Ubuntu x86-64 VM, with compressed Btrfs storage and the operator-authorized reduced RTL-only profile permanently applied. Both native implementation fixtures passed after permanent pruning, producing configuration payloads identical to the original full installation. VirtualBox discard is disabled on the compressed tool disk following a discard failure; do not run TRIM on that volume.** The maintained backend now uses the [Podman cutover](#podman-cutover-and-blink-qualification-2026-12-03). The original provisioning results remain historical evidence.

## Host and virtualization inventory

Measured on the actual host on December 1, 2026, approximately 11:50–11:54 EST, using `uname -m`, `sw_vers`, `sysctl`, `diskutil apfs list`, `df -k`, `vm_stat`, `memory_pressure -Q`, `VBoxManage list hostinfo`, `podman machine list` and `podman machine ssh`:

| Property | Observation |
| --- | --- |
| Model and host OS | MacBookPro16,1; macOS 26.7.3 (25G342) |
| CPU | Intel Core i7-9750H @ 2.60 GHz, x86-64, 6 physical / 12 logical CPUs |
| Memory | 34,359,738,368 bytes (32 GiB); VirtualBox reported 11,817 MiB available at its sample; macOS memory pressure tool reported 71% free percentage at another sample (different definition) |
| Hardware virtualization | `kern.hv_support=1`; VBox reports hardware virtualization and long mode |
| APFS container | 499,963,174,912 bytes capacity; 440,173,912,064 used; 59,789,262,848 unallocated at sample |
| Host actual availability | 58,375,640 KiB = 59,776,655,360 bytes (`df -k "$HOME"`, subsequent sample) |
| Podman | Existing running applehv machine, 6 vCPUs, 8 GiB RAM, nominal 100 GiB disk; x86-64 Fedora CoreOS 41, guest root approximately 71 GiB available |
| VirtualBox | Installed 7.0.18r162988; one inaccessible registered VM, none running. Host inventory works; guest boot on this macOS version not demonstrated; no changes to the inaccessible VM. |
| Docker / other | Rancher Desktop CLI/context and Docker.app present; UTM data directory exists but no UTM app or QEMU executable found. No usable Parallels, Fusion, Lima, Tart or Colima command found. |
| Existing Vivado | No executable, conventional installation, or installer found in inspected paths; not an exhaustive search of private user files. |

The CPU is already the required instruction-set architecture. No Rosetta, ARM-to-x86 emulation or cross-architecture performance penalty is necessary. If the project moves to Apple Silicon later, the selected x86-64 Vivado binaries would require an x86 translation/emulation arrangement rather than ordinary native ARM Linux virtualization; that is outside this host's configuration and has not been benchmarked. VM scheduling, virtual I/O and host thermal limits can still affect implementation performance. Record guest resources and host load for later comparison.

## Release and execution decision

Select **Vivado ML Standard 2024.2, Linux x86-64, Artix-7 only**, on a dedicated Ubuntu 24.04 LTS amd64 guest. This is a pinned candidate, not a claim that 2024.2 is the newest version or smallest historical release. It has a supported modern LTS OS and avoids the annual BASIC license file introduced in 2026.1. AMD's 2024.2 UG973 lists XC7A35T in ML Standard and supports 64-bit Ubuntu 24.04 LTS; macOS and Fedora CoreOS are not in that release's supported OS list. The exact installed package/speed-grade name `xc7a35tcpg236-1` must still be checked using `get_parts`.

The official 2024.2 Linux self-extracting web client is 303.73 MB; the full all-OS archive is 124.06 GB before extraction, which cannot fit. Lab Edition is smaller but provides programming/debug, not the required synthesis/implementation workflow. Do not select it. In the web client choose Vivado ML Standard, Vivado and Artix-7; deselect other selectable device families, Vitis/HLS, Model Composer, embedded development, PDM, DocNav and cable drivers. Keep any mandatory dependencies the official installer selects; record the actual selection and reported size, rather than deleting vendor files by hand. No paid FLEX license is required for Standard; download authentication and EULA acceptance remain separate requirements. Do not assume a license-free download or fabricate credentials.

Candidate execution paths:

- Dedicated Ubuntu x86-64 VM: preferred for isolation and a vendor-listed guest OS. Use hardware virtualization, initially four vCPUs and 8 GiB RAM for the small smoke test, raising memory to 12 GiB only when host load permits. A separate VM is not a separate physical machine. VirtualBox is a candidate, but the observed version is old and compatibility with this host OS is unverified; verify a supported Intel/macOS hypervisor and a successful guest boot before any Vivado download. UG973 lists guest OS and CPU, not an explicit certification of VirtualBox/macOS hosting.
- Ubuntu amd64 container under existing Podman/applehv: plausible near-native CPU execution and avoids a second guest OS disk. The underlying guest is Fedora CoreOS and the container deployment is not established as AMD-supported. Would need separate image/volume, runtime library and performance qualification, and its entire backing-store growth still consumes APFS space. Do not modify the existing OpenXC7 machine or its pinned images and volumes for this task; no silent fallback to this option.
- Native macOS: no supported Vivado binary. Remote workstation/cloud and another physical machine are excluded without authorization.

Vendor references (accessed 2026-12-01):

- [UG973 2024.2 supported operating systems](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/Supported-Operating-Systems)
- [UG973 2024.2 supported devices and Standard licensing](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/Supported-Devices)
- [AMD licensing FAQ, including the 2026.1 licensing change](https://www.amd.com/en/products/software/adaptive-socs-and-fpgas/licensing-faq.html)
- [AMD 2024.2 official downloads and verification](https://www.amd.com/en/support/downloads/adaptive-socs-and-fpgas/development-tools/2024-2.html)
- [UG973 installer options](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/Installer-Download-Options), [batch client extraction](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/Extract-Web-Installer-Batch-Mode-Client), [authentication](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/Acquire-Authentication-Token), [configuration generation](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/Generate-a-Configuration-File), [batch installation](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/Running-the-Installer), [web installation](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/Web-Installer-Download-and-Install), [memory guidance](https://docs.amd.com/r/2024.2-English/ug973-vivado-release-notes-install-license/System-Memory-Recommendations).

## Original storage decision — before operator waiver

The task's original 10 GB reserve and 40 GB total cap were superseded by operator-approved Task 6 policy (main commit `bba128d`, underlying `ff07a21` and `2f6c422`). This task's branch was forked before those files existed; policy was read from `main` without merging or modifying it. Use the more restrictive **20,000,000,000 bytes actual free** and fixed baseline 70,366,486,528 plus 40,000,000,000 = **110,366,486,528 bytes** combined retained/cache cap. Installed toolchains and VM OS are normally infrastructure, but they still consume host space; retained installers, reusable caches and retained build outputs count towards the cap. Respect the conservative baseline treatment of mixed existing infrastructure.

Measured `du -sk` allocated KiB times 1024 across all eleven listed checkouts (main plus ten linked worktrees), and host paths. Read-only samples, not a lease-owned atomic inventory:

| Root/group | Allocated bytes | Treatment |
| --- | ---: | --- |
| Repository output/cache roots, all checkouts | 24,717,840,384 | Inclusive scope; includes primary build 18,271,330,304, out 5,636,653,056, migration backups 687,288,320, cache 24,043,520, Asgard build 88,223,744 and Task 2 build 10,301,440. Other measured build roots were zero. |
| Podman host backing store | 32,384,811,008 | Conservative full charge; do not add guest usage again |
| Host ~/.cache | 3,606,282,240 | Conservative full charge |
| Measured subtotal | 60,708,933,632 | Not complete |
| /nix/store | Unknown | Timed out; historical Task 6 value 11,463,475,200 bytes (not current) |
| Rancher Desktop VM | 16,468,828,160 | Existing infrastructure, mixed contents not classified |
| Docker data | 3,366,014,976 | Existing infrastructure, mixed contents not classified |
| UTM data | Unknown | Timed out |

The scanned repository roots were `tools/fpgatool/build`, `.fpgatool`, `out`, `.migration-backups`, `.cache`, `projects/asgard/build` and `projects/raster-engine/build`, for each path reported by `git worktree list --porcelain`. Existing policy evidence remains protected. The broad scan timed out; subsequent bounded scans narrowed the unknowns above. Do not count those unknowns as zero, treat the earlier Nix value as current, or claim the cap has been reconciled. No capacity lock was observed at one inspection; no lease was acquired, and that observation grants no ownership. Active worktrees and existing VM allocations already share the same APFS capacity. No deletion, pruning, or VM mutation was performed.

Available peak additional physical allocation at the last sample: 59,776,655,360 - 20,000,000,000 = **39,776,655,360 bytes**. Guest free space or sparse VDI maximum cannot increase this headroom. Actual host availability may change before a future attempt.

Planning envelope, decimal GB, not a measurement of the selected installation:

| Phase/component | Planning allowance |
| --- | ---: |
| Ubuntu server media retained on host during installation | 3 GB |
| Fresh guest OS, updates, dependencies, logs and guest swap | 7 GB |
| Web client download/extraction and installer metadata | 1 GB |
| Selected compressed device/tool payloads, extraction and installed tools simultaneously | 58 GB |
| Bounded smoke-test scratch/output, host/guest allocation overhead and margin | 6 GB |
| Conservative simultaneous peak | 75 GB |

The 58 GB planning value is rounded from a **different** 2024.1 Linux selection documented by [George Mason University, Vivado installation guide, pp. 4–5](https://people-ece.vse.gmu.edu/coursewebpages/ECE/ECE545/F24/resources/Vivado_Installation_Linux.pdf): download 13.52 GB, required 57.82 GB, final 32.64 GB; screenshot includes Vitis HLS and Zynq-7000 in addition to Artix-7. That is neither a minimum nor a verified upper bound for 2024.2 Artix-only. The compressed, extraction and final footprints overlap in this planning estimate; do not add the example download and final totals a second time. Obtain the actual 2024.2 minimum selection's peak estimate and refine this envelope before admitting payload download. Final example footprint plus VM OS alone already approaches current headroom; deletion inside a guest might not immediately reclaim host blocks.

The illustrative 75 GB reservation would require at least 95 GB actual host free, i.e. about 35.22 GB more than measured. Even a smaller installation must demonstrate a bounded peak of at most 39.78 GB at this sample and satisfy the aggregate retention cap. A payload with a smaller exact peak could be feasible: we do not establish that every Artix-only install is too large. Current blockers are unverified peak, incomplete accounting, and insufficient space for the conservative planning scenario. Authentication and hypervisor validation remain prerequisites, not evidence that installation has failed. No installer, ISO, VM or other large file was downloaded or created. No alternate physical host was provisioned.

## Reproducible continuation (not yet executed)

1. Read the current [shared policy](../../tools/fpgatool/docs/storage-retention.md) (on the merged main branch) and `docs/engineering/yardmaster-shared-resources.md`. Acquire the host-wide capacity lock by atomic `mkdir` at `$HOME/.yardmaster/resources/abc-company/build-capacity.lock`; record owner, purpose, UTC timestamp and release condition immediately. Under the lease remeasure all worktree roots, full Podman backing, Nix and cache roots, all additional FPGA storage and protected evidence; reconcile unknowns and record `R`, `F`, `P`, `D`. Admit each bounded phase under the current shared policy: `D <= P` and `F - P >= 20000000000` (the fixed aggregate ceiling was superseded on December 9, 2026). Never delete protected evidence; if necessary, seek approval of precise eligible cleanup and remeasure before installation. Keep the lease while disk-intensive descendants run. Use actual backing-file growth and monitor the host reserve, not nominal guest free space.
2. Once a separately bounded VM/bootstrap phase is admitted, use a supported Intel/macOS hypervisor. For VirtualBox, check version/host compatibility first. Create a new VM named `abc-vivado-2024.2`, Linux/Ubuntu (64-bit), four vCPUs, 8192 MiB RAM, dynamically allocated SATA VDI with a nominal ceiling sized to the approved guest requirement (e.g. 80 GiB only if supported by the admitted plan), NAT networking and local-only SSH port forwarding `127.0.0.1:22218` to guest port 22. Keep all guest backing and ISO files under a dedicated external-to-repo directory such as `$HOME/.local/share/abc-company/vivado/2024.2/`; no snapshots or duplicate images during installation. Download the official Ubuntu 24.04 LTS amd64 server ISO (use a release explicitly listed in the selected Vivado version’s OS support table; do not assume later point releases are certified) from [Ubuntu release archives](https://releases.ubuntu.com/), verify publisher checksum, install a minimal system with OpenSSH server, and remove ISO attachment. Use a non-root account `vivado`, SSH key authentication, no USB passthrough. Verify `uname -m` is `x86_64`, `/etc/os-release` identifies Ubuntu 24.04, and `df -k`, `free -h` and host allocation measurements satisfy admission. Check required libraries against UG973; use Ubuntu packages rather than unmanaged library symlinks. If the hypervisor fails or OS/kernel differs from the vendor list, record it before any payload installation.
3. Download only the authenticated, official Linux web client from the 2024.2 AMD download page. Verify its vendor checksum and record filename/digest. Run the GUI installer in the guest (a temporary desktop would need its own bounded allocation), or use the batch client per UG973. For GUI select the minimum components specified above and stop before Install to record the actual download size, disk requirement and final size. For batch, extract the web client using the vendor-documented `--keep --noexec --target` command and run `./xsetup -b ConfigGen` to generate the release-specific configuration. Do not invent module names; review generated module selection, destination, and dependencies. Obtain an actual size estimate for precisely that selection before payload download. Account for any concurrent compressed/extracted copies and the bootstrap separately. Stop if an upper bound cannot be established. Use separate phase admission if needed. Authenticate interactively with `./xsetup -b AuthTokenGen` inside the guest; account credentials, tokens and generated secret-bearing logs stay outside Git. After the operator has reviewed the EULAs and the install phase has been admitted, the vendor command is `./xsetup -b Install -a XilinxEULA,3rdPartyEULA -c /path/to/install_config.txt`. Install to `/opt/Xilinx` inside the isolated guest with the necessary directory ownership. Keep existing OpenXC7 and Asgard installations unchanged. Verify installed size, exact version, selected devices and guest/host free space; reconcile transient downloads and any retained copies under the shared policy.
4. With a fresh capacity admission for the software-only smoke test, use the host-to-guest invocation below. Do not program a board, connect JTAG, install cable drivers, or claim physical qualification. Retain the full log, reports, checkpoints, bitstream hash and source hashes in the shared evidence store after retention admission; record actual version/build, environment, timings, utilization, route and DRC status. Do not copy an entire VM into Git. Close the lease only after the operation is quiescent.

## Host-to-guest batch invocation

The checked-in fixture is `tools/fpgatool/toolchain/vivado/smoke/`. It uses a 24-bit counter, Basys 3 W5 clock (100 MHz) and U16 LED. The asynchronous LED output is explicitly exempted from external timing; internal clocked paths must meet both setup and hold. It checks the pinned release, exact part name, fully routed status, presence and nonnegative slack of both timing path types, and normal bitstream DRC. It reports results and returns a nonzero status on failure. No programming commands are included. See [UG835 route status](https://docs.amd.com/r/2024.2-English/ug835-vivado-tcl-commands/report_route_status) and [timing paths](https://docs.amd.com/r/2024.2-English/ug835-vivado-tcl-commands/get_timing_paths).

From the host checkout, after SSH key setup and host-key verification, under the admitted capacity lease:

```sh
set -eu
attempt=$(ssh -p 22218 vivado@127.0.0.1 'mkdir -p "$HOME/abc-vivado-attempts" && mktemp -d "$HOME/abc-vivado-attempts/smoke.XXXXXXXX"')
scp -P 22218 tools/fpgatool/toolchain/vivado/smoke/{blink.v,blink.xdc,smoke.tcl} "vivado@127.0.0.1:$attempt/"
ssh -p 22218 vivado@127.0.0.1 "cd '$attempt' && /opt/Xilinx/Vivado/2024.2/bin/vivado -mode batch -source smoke.tcl -log vivado.log -journal vivado.jou"
```

Run with bash/zsh for brace expansion. If Vivado's exit code is nonzero, keep the attempt as failure evidence. In a successful attempt require `VIVADO_SMOKE_VERSION 2024.2`, `VIVADO_SMOKE_PART xc7a35tcpg236-1`, both `VIVADO_SMOKE_SLACK` lines, `VIVADO_SMOKE_PASS xc7a35tcpg236-1`, reports and a nonempty bitstream; independently examine timing/DRC reports and hash the bitstream. Before copying results, account for simultaneous guest and host copies and retain only the admitted evidence. Use a fresh attempt directory for any separately authorized retry.

## Initial acceptance state (before resumed work)

Host/virtualization survey and vendor requirements verified; selective installation and invocation documented. Peak planning and host reserve calculation complete as a conservative scenario, but exact selected-installer peak and full retention accounting are not available. Dedicated supported guest, installed device database, actual part recognition, synthesis, route and timing/bitstream qualification are **not run**. Neither a host-side RTL simulation nor a Tcl control-flow check can substitute for those gates. No OpenXC7/Asgard changes, credentials, installers, license secrets or hardware activity.

## Host-only fixture checks

- `iverilog -g2012 -Wall -s blink_tb` followed by `vvp`: PASS, two complete periods of a reduced-width counter.
- `verilator --lint-only -Wall --top-module blink blink.v`: PASS.
- Host `tclsh` with stubbed Vivado commands: 11 scenarios passed (one success and rejection of wrong version, missing part, incomplete route, negative setup, negative hold, invalid slack, missing path, bitstream DRC failure, missing bitstream and pre-existing output). The stubs test script control flow, not AMD command implementation. The `ROUTED_FULLY` boolean is documented in the version-specific UG835 reference.
- No Vivado process, FPGA implementation, VM provisioning, or physical board access occurred.

## Resumed work — local guest qualification

On December 1 the operator explicitly authorized downloading and running the installer despite the storage limits. This exception applies to Task 18, not the shared policy or other tasks. No evidence deletion was authorized or performed. Acquired the shared capacity lease at 17:23:02 UTC and retained it through guest shutdown.

Successfully created and booted a dedicated VirtualBox 7.0.18 VM named `abc-vivado-2024.2` on the Intel MacBook. This uses hardware-assisted x86-64 virtualization, not instruction-set emulation. The existing Podman machine and pinned OpenXC7/Asgard environments were left unchanged.

- Source: official Ubuntu Noble cloud image `https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.vmdk`, 590,749,696 bytes; SHA-256 `9a1e3959c9f4ad9d4752101fd4ff9a43191fb7d72e61fa20e033f9fd235ce794`, verified against the publisher checksum list. The current URL is mutable; use the recorded digest to distinguish this exact image.
- Created a dynamic VDI, resized to 81,920 MiB nominal, attached via SATA, BIOS boot, four vCPUs, 8,192 MiB RAM, VMSVGA, USB and audio disabled, NAT with SSH forwarded only to `127.0.0.1:22218`. Cloud-init NoCloud `cidata` ISO creates the `vivado` user with SSH key authentication and password login disabled.
- Initial SSH attempt timed out during boot. Console showed Linux initialization and a VMSVGA driver warning. Subsequent SSH and `cloud-init status --wait` succeeded without modifying the VM. The headless workload does not require working accelerated graphics.
- Actual guest: Ubuntu 24.04.5 LTS, kernel `6.8.0-147-generic`, `x86_64`, Intel i7-9750H, four CPUs, 7.8 GiB usable RAM, 78,446,444 KiB root filesystem availability. `lscpu` identifies full virtualization (KVM paravirtualization interface presented by VirtualBox). This later Ubuntu point release is not independently certified against the 2024.2 support matrix; record the distinction.
- Guest was shut down cleanly via SSH. `VBoxManage showvminfo` confirmed `VMState="poweroff"`; shared capacity lease released. Final VM directory allocation 2,551,316 KiB (2,612,547,584 bytes), host availability 54,791,088 KiB (56,106,074,112 bytes). No proprietary payload was downloaded.

### Official installer access blocker

AMD's official 2024.2 download page links to `https://account.amd.com/en/forms/downloads/xef.html?filename=FPGAs_AdaptiveSoCs_Unified_2024.2_1113_1122_Lin64.bin`. Repeated direct requests from macOS timed out, and a guest request returned an HTTP/2 stream error. The public vendor digest endpoint worked from both host and guest. Expected installer SHA-256: `780cca854ddb00d815722422ee6edbe07b7bdfca06bec8ed74fbef453760fa3b`. Opened the official download page in the host browser for interactive authentication; the installer was not present in Downloads when checked. No alternate unverified installer source was used. The download endpoint failures do not independently establish an authentication rejection. Account authentication and EULA review are required for the official workflow; do not share credentials in chat or Git.

### Resume the existing guest

Use the existing local VM rather than creating a duplicate. Obtain the shared capacity lease before installer work; record the operator exception and current actual free space. The external directory is `$HOME/.local/share/abc-company/vivado/2024.2`. Its `guest_ed25519` private key and `known_hosts` file are deliberately outside the repository.

```sh
root="$HOME/.local/share/abc-company/vivado/2024.2"
VBoxManage startvm abc-vivado-2024.2 --type headless
ssh -i "$root/guest_ed25519" -o IdentitiesOnly=yes \
  -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$root/known_hosts" \
  -p 22218 vivado@127.0.0.1 'cloud-init status --wait; uname -m; df -k /'
```

Once the official installer is available in host Downloads, verify the recorded SHA-256, transfer it into the guest using `scp -i "$root/guest_ed25519" -o UserKnownHostsFile="$root/known_hosts" -o StrictHostKeyChecking=yes -P 22218`, and use the official batch extraction, authentication, configuration and installation procedure above. Install only required Artix-7 components; observe actual host backing growth and physical free space even with the operator's exception (a full physical disk remains a hard limit). The smoke invocation above also needs the same SSH identity and host-key options. Shut down the guest and release the lease after all related processes stop. Actual Vivado part recognition, synthesis, routing and bitstream generation remain unrun.

## Authenticated installer obtained

The operator downloaded `FPGAs_AdaptiveSoCs_Unified_2024.2_1113_1122_Lin64.bin` into host Downloads on December 1. The file is 318,492,558 bytes and its SHA-256 matches the official digest recorded above. No proprietary file is tracked in Git. At this admission attempt Task 3 held the shared capacity lease for its Raster regression. Task 18 requested a coordinated handoff and did not interrupt the regression or bypass the lock. The operator’s storage-limit exception does not waive exclusive resource ownership. Guest installation and actual Vivado smoke qualification remain pending.

## Installer extraction and selective configuration

Task 3 released its capacity reservation and Task 18 acquired the shared lease at 18:01:05 UTC on December 1. The existing guest was restarted, the authenticated web installer was copied in and SHA-256 independently reverified in Linux, and the official `--keep --noexec --target` extraction succeeded. `xsetup --help` confirmed the batch interface. The configuration generator needed an adequately long timeout for catalog loading and both menu selections on stdin; an initial EOF-driven attempt timed out and its verified child processes were terminated. The successful command was `printf '2\n1\n' | ./xsetup -b ConfigGen`, selecting Vivado and Vivado ML Standard from the actual release menus.

The generated configuration was narrowed to `Artix-7:1` and every other selectable module set to `0`, including Spartan-7, Kintex, Zynq, UltraScale, Versal, Kria, Model Composer and DocNav. Destination is `/opt/Xilinx` in the guest, owned by the unprivileged `vivado` account. Desktop/menu/file-association integration is disabled and vendor disk usage optimization remains enabled. The actual nonsecret configuration resides at `~/vivado-artix7-install.txt` inside the VM. No payload installation has occurred, and an exact installed footprint has not yet been measured.

`xsetup -b AuthTokenGen` validated internet connectivity and explicitly requested the AMD account email and password. The browser installer download does not supply this separate payload token. The authentication probe was cancelled without entering credentials. The harness does not expose a secret request tool or ACP MCP fallback, so credentials must be entered in a private interactive Terminal session connected to the guest, not in conversation or tool arguments. Once authentication succeeds, reacquire the capacity lease and invoke `./xsetup -b Install -a XilinxEULA,3rdPartyEULA -c "$HOME/vivado-artix7-install.txt"` from the extracted installer directory after operator authorization of the terms; monitor actual host and guest free space. No token or secret belongs in the engineering record.

## Authenticated installation attempt and measured physical capacity blocker

The operator successfully completed private AMD authentication. The capacity lease was reacquired at 19:32:16 UTC. The official batch installer authenticated successfully, selected Vivado ML Standard and `/opt/Xilinx`, accepted the configured EULAs, and downloaded its entire selected payload (reported 15.29 GiB). The installation was supervised with a guest systemd user service and a host physical free-space monitor; despite the operator's exception to the ordinary storage policy, an emergency 5 GiB floor was retained to protect the macOS host. The host free-space floor was reached at approximately 68% installation progress. The supervisor stopped the service and the vendor installer completed rollback. No installed Vivado executable remained. No further installation retry was admitted.

The 245 downloaded archives remain at `/opt/Xilinx/Downloads/Vivado_2024.2/payload`, totaling 16,415,735,311 logical bytes. Guest filesystem allocation after rollback was about 19.6 million KiB, while the VDI alone occupied 44,407,808 KiB on the host. VirtualBox SATA discard had been disabled, although the guest ext4 root was mounted with discard. With the VM powered off, enabled `--discard on --nonrotational on` for its existing SATA disk. Booted, verified discard support, ran `sudo fstrim -v /`, shut down and ran `VBoxManage modifymedium disk ... --compact`. The VDI allocation fell to 20,126,720 KiB, reclaiming 24,863,834,112 host bytes; the compact command itself made no additional material reduction. The payload was retained intact by file count and aggregate size (not a separate cryptographic verification of every archive). The guest was booted again for read-only catalog analysis.

The official `arc.dat` ZIP contains `archiveContent.txt`, a JSON catalog of 1,268 archives. Matched 237 of the 245 retained archive names to this catalog. Summed their listed uncompressed file sizes: 45,535,225,136 bytes across 308,034 file entries; rounding each file entry to 4 KiB gives 46,317,244,416 bytes. Eight archives were absent from the catalog: rdi_0130, rdi_0181, rdi_0283, rdi_0386, rdi_0396, sdk_gnu_0003, sdk_gnu_0009 and vitis_cplus_0002 (all release suffix 2024.2_1113_1122). The sum is an expansion planning estimate, not a measurement of final installed footprint: duplicate paths, vendor post-install disk optimization, symlinks, filesystem metadata, and transient extraction may alter the realized peak. At the last catalog sample host free space was 29,341,360 KiB (30,045,552,640 bytes). The matched-archive allocation estimate plus the emergency floor alone exceeds that by about 21.64 GB; the unmatched archives and other overhead require further margin. The current official installer strategy cannot be responsibly retried with unchanged host headroom. No other physical disk was listed by the external physical disk query. Do not delete unrelated host or project data, or disable the emergency floor.

At the time of the failed installation, the decision was to resume only after operator-provided additional capacity or a demonstrably bounded installation arrangement. Keep the existing downloaded payload, recheck token validity and actual host headroom, acquire the shared lease and use the official installer. Verify its actual cache reuse rather than assuming it. The required actual Vivado version, exact part recognition, synthesis, placement, route, setup and hold timing and bitstream checks remain unexecuted. No physical FPGA operations occurred.

## Minimal installation research and successful compressed installation

The operator requested investigation of minimal Vivado Docker images and alternatives to a full uncompressed installation. The public [vivado-docker-minimal](https://github.com/ALVAROPING1/vivado-docker-minimal) repository, inspected at commit `8b07183caeb649e5cbd0b5645c680d5471a384ee`, uses Ubuntu 24.04 amd64, an Artix-7 selection, bind-mounted installer media, and post-install cleanup in one image layer. Its approximately 8 GB final-image claim is not a measurement on this host. Its recipe targets 2025.2 and requires substantial temporary storage; its deletion list was not executed verbatim. Alpine is not selected: the actual 2024.2 Vivado ELF executable uses the glibc interpreter `/lib64/ld-linux-x86-64.so.2`, and changing the base distribution does not address the dominant proprietary tool data footprint. The upstream [Btrfs compression documentation](https://btrfs.readthedocs.io/en/latest/Compression.html) describes transparent compression. This is a locally tested storage arrangement, not a claim of AMD certification for VirtualBox or Btrfs.

Under the existing operator-approved storage exception and an exclusive capacity lease, created a separate dynamically allocated 70 GiB VDI named `vivado-compressed.vdi`, UUID `ce72cfa9-3251-46b3-9424-bfee760f9052`, attached to SATA port 2 with discard and nonrotational enabled. Formatted only the verified new blank guest disk with Btrfs (`mkfs.btrfs -L vivado-compressed /dev/sdb`); filesystem UUID `1334032c-987a-4d68-9fd4-36086244cd8a`. Moved the old `/opt/Xilinx` directory to `/opt/Xilinx-retained` on ext4 and mounted the compressed filesystem at `/opt/Xilinx`, with `compress-force=zstd:6,discard=async,noatime`. Bind-mounted `/opt/Xilinx-retained/Downloads` to `/opt/Xilinx/Downloads`, preserving and reusing the existing 245 downloaded archives without duplicating them. The original system disk was not reformatted. Btrfs tools version 6.6.3 were already installed. Use the UUID rather than an assumed device name for persistent mounts.

The official installer ran with the existing Artix-7-only configuration and authentication token. A supervised systemd user service plus host free-space monitoring retained the emergency 5 GiB floor. Cache verification reused the existing payload; the official installer completed successfully and removed its downloaded archives itself. At 97% installation, observed host free space was 8,055,046,144 bytes; subsequent final output was truncated, so no exact minimum or peak is claimed. The installed executable independently reported Vivado 2024.2, SW build 5239630, IP build 5239520, SharedData build 5239561. No paid license file was supplied. The successful native tests obtained synthesis and implementation licenses. Full installed Btrfs usage after qualification was 19,206,995,968 physical bytes, including duplicated metadata (data used 18,401,067,008 bytes). Following TRIM, the tool VDI occupied 21,350,400 KiB and system VDI 4,064,256 KiB at the measured sample. The host had 25,046,868 KiB available at that sample. Guest filesystem usage, VDI host allocation, and apparent file sizes are different metrics; do not add them together.

Historical initial `/etc/fstab` entries (original backed up to `/etc/fstab.before-abc-vivado`; the compressed volume now uses `nodiscard`, as documented below):

```fstab
UUID=1334032c-987a-4d68-9fd4-36086244cd8a /opt/Xilinx btrfs compress-force=zstd:6,discard=async,noatime 0 0
/opt/Xilinx-retained/Downloads /opt/Xilinx/Downloads none bind,x-systemd.requires-mounts-for=/opt/Xilinx 0 0
```

`findmnt --verify` reported zero parse errors, zero errors and one warning about systemd's stale fstab view before `systemctl daemon-reload`. A complete VM shutdown and restart verified both mounts and `vivado -version` successfully. No modifications to the existing OpenXC7 or Asgard environments; no alternate host, JTAG, flash writes or board programming.

## Actual Vivado implementation qualification

Native batch qualification on `xc7a35tcpg236-1` used the checked-in blink fixture and a new representative fixture with a synchronous inferred BRAM, signed multiply inferred as DSP48, explicit MMCM and BUFG clock network. Initial primitive fixture failed its BRAM assertion because synthesis chose LUTRAM; corrected the RTL to separate synchronous memory read/write from the gated arithmetic logic, then reran both profiles. This was a fixture failure, not a missing Vivado component.

| Fixture / profile | Setup WNS (ns) | Hold WHS (ns) | Routed nets | BRAM / DSP / MMCM | Bitgen |
| --- | ---: | ---: | ---: | --- | --- |
| Blink / full | 7.319 | 0.324 | 33/33 | n/a | PASS |
| Blink / reduced | 7.319 | 0.324 | 33/33 | n/a | PASS |
| Primitives / full | 5.864 | 0.160 | 85/85 | 1 / 1 / 1 | PASS |
| Primitives / reduced | 5.864 | 0.160 | 85/85 | 1 / 1 / 1 | PASS |

All four commands returned zero, with zero routing errors, zero setup and hold failing endpoints, and successful default bitstream DRC. The blink DRC reports CFGBVS-1 (configuration voltage properties unspecified) as a warning, not a bitgen error; the simple smoke tests are not physical board qualification. The primitives report shows automatically derived 100 MHz feedback and generated clocks, and production speed file 1.23. Reduced runs also warn that the default XILINX_HLS location is missing; this is expected for the excluded functionality.

Full bitstream SHA-256 values: blink `6cf53f2febb48b64136ec702beae8b8a5e85833ad48d999b08f8458298fad39b`, primitives `b94589e95c2d50c5640baad1e6b5fb8a0a72277454c982fb09d668ba3486ca2f`. Reduced bitstream SHA-256 values: blink `6d4e87d8d25429dcd4d4e02d4a2c7ecd7603fef40535a44bca27d5cec5b4000a`, primitives `ae9d3067e20b244dd840ce4b7ca6d300a085dfb5550cec384472fc3ef9e40bc6`. Parsed the Xilinx `.bit` header and compared the 2,192,012-byte configuration data field: full and reduced payloads are exactly identical for each fixture. Payload SHA-256: blink `3032a7c39d02f7d14cbc1667d1edf885764064e2da89197445f9c3e17b528856`, primitives `dee88fd93d458ae1de154a93a9ecbe3f5e42e064bb89a99db7b37dfcea01f472`.

Evidence retained outside Git at `$HOME/.local/share/abc-company/vivado/2024.2/evidence/`: `smoke.UKubY4i4`, `minimal.n2Qn6gMs`, `primitives.4YOWXumL` (full and minimal subdirectories). Each contains source, logs, reports, checkpoints, bitstreams and a verified SHA256SUMS manifest. The guest also retains original attempts. No proprietary installer or credential is committed.

## Initial reversible reduced-profile experiment and limitations

The exact twelve release-specific paths excluded during qualification are in `tools/fpgatool/toolchain/vivado/minimal-2024.2-exclusions.txt`. They were temporarily moved into a same-filesystem quarantine, with no copy of the installation, then restored after each test. The quarantine measured 18,165,212 KiB using `du -sk`; remaining Vivado directory measured 17,279,444 KiB, excluding installer metadata and xic. These are filesystem-reported file allocations, not compressed physical extent savings. At this experimental stage, no permanent pruning was performed. Subsequent authorized permanent-pruning measurements are recorded below. A true global minimum has not been established. Do not delete device databases, Tcl/Python libraries, IP catalog, secure IP or simulation models beyond the specific tested list based on this evidence. In particular secure IP was **retained**. The profile is suitable only as a candidate for the exercised RTL workflows; GUI, HLS, XSim, embedded development, debug/programming and arbitrary IP workflows are not qualified. The full installation was preserved at that stage; the operator subsequently authorized permanent pruning. See the closeout below and the adjacent README for the current baseline.

## Permanent pruning and post-recovery qualification (2026-12-02 UTC)

The operator explicitly authorized permanent removal of the twelve previously qualified paths to reclaim storage for FPGA builds. Acquired the shared capacity lease after Task 3 released it. Matched the exclusion manifest against both earlier qualification bundles, checked the expected mounted filesystem UUID and directory identities, and confirmed no nested mounts, snapshots or active Vivado/installer processes. Removed exactly the twelve listed directories, retaining the device database, timing and implementation libraries, IP catalog, secure IP and required Python/Tcl runtimes. All twelve exclusions were verified absent after reboot and before shutdown. No unrelated project or host data was deleted.

### Discard failure and recovery

Deletion succeeded, but `fstrim -v /opt/Xilinx` stalled in uninterruptible discard I/O. Guest ATA DATA SET MANAGEMENT commands repeatedly timed out; VirtualBox 7.0.18 logged canceled DISCARD requests and an AHCI assertion involving more than 32 active requests. Btrfs device error counters remained zero. Disabling the guest discard limit and canceling the owned TRIM process did not resolve outstanding requests. Both filesystems successfully completed `sync -f` before an orderly shutdown was attempted. Guest shutdown and VirtualBox poweroff stalled. After verifying the exact dedicated VM UUID, process identity and exclusive open handles to both VDIs, terminated only its hung VBoxHeadless process (SIGTERM followed by SIGKILL). This was an unclean shutdown despite the successful preceding flush; Ubuntu subsequently replaced unclean journal files.

Changed only SATA port 2 (compressed tool VDI UUID `ce72cfa9-3251-46b3-9424-bfee760f9052`) to VirtualBox `--discard off --nonrotational on`. Changed its persistent guest mount entry, preserving `/etc/fstab.before-vivado-discard-workaround`:

```fstab
UUID=1334032c-987a-4d68-9fd4-36086244cd8a /opt/Xilinx btrfs compress-force=zstd:6,nodiscard,noatime 0 0
```

The Downloads bind mount remains unchanged. On reboot, verified filesystem UUID, VirtualBox discard-off configuration, zero device discard limit and absence of active discard mount options. Btrfs may omit `nodiscard` from displayed options when discard is unavailable. A read-only `btrfs scrub start -B -r /opt/Xilinx` completed over 9.59 GiB in 3 minutes 46 seconds with no errors found. All five Btrfs device error counters were zero before and after requalification. **Do not run TRIM on the compressed Vivado disk or re-enable discard without separately qualifying a recovery/reclamation procedure.** Offline compaction and migration were not attempted.

### Measured storage recovery

Host allocations use `du -k` or `du -sk`, multiplied by 1024. Btrfs usage is measured separately inside the guest and must not be added to VDI host allocation.

| Metric | Before (bytes) | After (bytes) | Reduction (bytes) |
| --- | ---: | ---: | ---: |
| Entire host environment | 26,628,096,000 | 21,182,255,104 | 5,445,840,896 |
| Compressed tool VDI | 21,862,809,600 | 16,377,708,544 | 5,485,101,056 |
| Btrfs used space | 19,206,995,968 | 10,293,907,456 | 8,913,088,512 |

The environment decreased from 26.63 GB to 21.18 GB, reclaiming 5.45 GB of host allocation (20.5%). Guest Btrfs usage decreased by 46.4%. The difference is not guaranteed to be recoverable from the VDI, particularly with discard disabled. At final shutdown, host free space was 27,488,522,240 bytes (27.49 GB); this is a point-in-time observation, not attribution of all host changes to this task. The shared retention cap and reserve remain unchanged.

### Permanent-profile native qualification

| Fixture | Setup WNS (ns) | Hold WHS (ns) | Routed nets | Bitgen |
| --- | ---: | ---: | ---: | --- |
| Blink | 7.319 | 0.324 | 33/33 | PASS |
| BRAM/DSP/MMCM | 5.864 | 0.160 | 85/85 | PASS |

Both runs used native Vivado 2024.2 build 5239630 and exact part `xc7a35tcpg236-1`, returned zero, had zero routing errors and zero failing timing endpoints, and generated bitstreams with default DRC enabled. The expected missing-HLS warning remained. The primitives run found one BRAM, one DSP and one MMCM. Both 2,192,012-byte configuration payloads matched the original full-installation reference byte for byte. Pruned bitstream SHA-256: blink `b239f73023bdb1ca1b59c0ade41ff9886da33732f01690d7b65db336dd284ea6`; primitives `5aceda6822c6b17f226c33703bfd34bfced22142335dd89e87c87c50ac56f3f5`. Evidence resides at `$HOME/.local/share/abc-company/vivado/2024.2/evidence/pruned.3uCh556L`, including removed-path manifest, scrub/device reports, sources, logs, reports, checkpoints, bitstreams, configuration comparison and SHA256SUMS. All four evidence bundles passed checksum verification after shutdown.

The reduced RTL profile is now the maintained installation. Removed components are not retained in quarantine; restoring them requires a vendor reinstall or equivalent authorized recovery. Qualification covers the two exercised software-only RTL workflows, not GUI, HLS, XSim, arbitrary IP, embedded development, hardware debugging or programming. No global minimum is claimed. Final filesystem flush and orderly shutdown succeeded with discard disabled, and the capacity lease was released. OpenXC7 and Asgard were unchanged.

## Podman-only backend investigation

The operator's goal is one local FPGA build runtime, Podman, with no dependency
on VirtualBox or Rancher Desktop. The initial probe used the existing Podman
5.4.2 applehv machine on the Intel MacBook (x86-64 Fedora CoreOS, six vCPUs,
8 GiB RAM). A disposable Ubuntu 24.04.5 amd64 container provided the runtime
libraries and `en_US.UTF-8`. The probe mounted the original Vivado Artix-7
Btrfs installation read-only using QEMU NBD, with the VirtualBox VM powered
off. Mount setup required temporary guest privileges. Vivado ran as the
installation owner (UID 1000) with networking disabled. The original VDI
remained unchanged. [Investigation thread](t3-thread://v2/a04b34df-91f8-4044-8cca-ed382e1b1441/51b1fb20-da50-4302-b7c6-3512f261f154)

Vivado 2024.2 build 5239630 recognized `xc7a35tcpg236-1`, acquired synthesis
and implementation licenses, and completed Blink routing with zero unrouted
nets. It then aborted in libudev device enumeration during WebTalk host
discovery through `libXil_lmgr11`. The follow-up resolved the crash by
preloading Ubuntu's `libudev.so.1` only for the Vivado process.
[Related hls4ml report](https://github.com/fastmachinelearning/hls4ml-tutorial/issues/81) · [Related Lakeroad report](https://github.com/gussmith23/lakeroad-evaluation/issues/44)

```sh
runuser -u ubuntu -- env LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libudev.so.1 \
  /opt/Xilinx/Vivado/2024.2/bin/vivado ...
```

The Ubuntu 24.04.5 image used `libudev1` 255.4-1ubuntu8.19,
`libc6` 2.39-0ubuntu8.12, `en_US.UTF-8`, and UID 1000. Vivado build
5239630 ran with networking disabled and the original VDI mounted
read-only. The VirtualBox VM stayed powered off. Both unmodified fixtures
passed default bitstream DRC with zero errors.

| Fixture | Fully routed nets | Routing errors | Setup WNS (ns) | Hold WHS (ns) |
| --- | ---: | ---: | ---: | ---: |
| Blink | 33 | 0 | +7.319 | +0.324 |
| Primitives | 85 | 0 | +5.864 | +0.160 |

Primitives used one BRAM, one DSP, and one MMCM. Both 2,192,012-byte
configuration payloads matched the qualified VirtualBox references byte
for byte with identical source fixtures. The Blink payload SHA-256 was
`3032a7c39d02f7d14cbc1667d1edf885764064e2da89197445f9c3e17b528856`.
The Primitives payload SHA-256 was
`dee88fd93d458ae1de154a93a9ecbe3f5e42e064bb89a99db7b37dfcea01f472`.
Probe runtimes were 80.751 s and 77.011 s respectively under uncontrolled
host conditions. The probe removed its container, image, and temporary
NBD module, rechecked VDI metadata, and released the capacity lease.
[Console log](/private/tmp/abc-vivado-podman.Cxk5hfzj/console.log) · [Payload comparison](/private/tmp/abc-vivado-podman.Cxk5hfzj/payload-comparison.txt)

OpenXC7 and the Vivado recipe's PipelineC elaboration already use
Podman/Nix. Rancher Desktop appears only in the tracked host inventories.
The fixture results establish Podman compatibility for the two headless RTL
flows. Production cutover still needs a provisioned runtime and private
compressed installation, a complete maintained PipelineC VHDL build through
artifact publication and replay, and measured peak storage and RAM.
Physical board qualification remains outside the scope of this probe.

Treat Podman as a candidate execution transport for the existing Vivado
adapter. Reuse the staged HDL, checked-in constraints, exact pin and timing
gates, artifact manifest, and capacity checks. Keep proprietary files in
a private read-only installation on bounded compressed storage, with only
Ubuntu runtime packages in the container image. The probe measured 21.25 GB
for the current VM environment and 16.38 GB for the tool VDI. The default
Podman guest XFS does not preserve the Btrfs compression savings. Measure
actual host allocation and verify a complete maintained Blink build through
timing, bitstream generation and artifact replay before replacing the
VirtualBox transport.

## Podman cutover and Blink qualification, 2026-12-03

The Intel MacBook now uses its existing x86-64 Podman machine for PipelineC
elaboration and both Vivado 2024.2 batch phases. Vivado build 5239630 runs
offline in a rootless Ubuntu 24.04 container. The runtime image ID is
`610403dbc548d328c5ffb98480b24a9d2f1f5bd32906faaf999e44b2b225f2a8`.
The proprietary Artix-7 installation is mounted read-only from the guest's
private `~/.local/share/abc-company/vivado/2024.2/vivado.squashfs`.

The original Btrfs tools volume and the Zstandard SquashFS produced the same
normalized archive SHA-256
`e07bb68399b527e3277a41df786b740ce57d513eb9a8851ba768f9e92c84a169`.
The comparison streamed both trees with tar sorted by name, normalized
timestamps, numeric owners and the same read/traverse permissions. The
9,013,047,296-byte SquashFS image has SHA-256
`bbc8edddadb66f6415a07db6fff97152e0024d27e7304ec1754abf7597b1dd6d`.
After verification and operator approval, the 16,377,708,544-byte
`abc-vivado-2024.2/vivado-compressed.vdi` was removed. Restarting the idle
Podman machine released the host file-sharing helper's cached VDI handle.
The host measured 76.70 GB free after retirement, up from 69.35 GB at
admission. The old VM's separate system disk remains for historical recovery.

`./fpga qualify --target fpgatool/blink-vivado` built and published the
bitstream in attempt
`fpgatool_blink_vivado_20261203_221042_2de3ae276f8d44dfa04169a27c83e9ea`
at source revision `d30ba8e`. Synthesis, constraints, optimization,
placement, routing, and reporting all completed. Vivado routed all 53
routable nets, matched all 29 package pin assignments, and passed bitstream
DRC with zero errors. At 100 MHz, worst setup slack was +4.370 ns and worst
hold slack was +0.251 ns, with zero hold violations. The build used 41
slice LUTs, 33 slice registers, one clock buffer, zero BRAMs, and zero DSPs.
The first qualification reader expected the retired upload stage. After
`75325f0` updated the reader, the same retained manifest passed with
`--build-manifest`. The programmed bitstream SHA-256 was
`66f233cbd4c37ada71b507e94d5f37e63d2e3d052a99e91ffe488cea1a23d36b`.
Replaying the routed checkpoint after VDI retirement reproduced all
2,192,012 configuration payload bytes, SHA-256
`24690c3b2633df65fab2cf3e4ce220baee2b1c3f173c660ef6c66ae9383ee6c1`.

The operator authorized an APPLEPIE checkout, volatile load, and leaving
Blink running. The exact initial SRAM image was unknown. The
`qualify-physical` session used Basys 3 adapter serial `210183735787`,
matched device IDCODE `0x0362d093`, and got `isc_done 1` and `done 1`.
After several cycles the operator confirmed LD0 blinked about once per
second while LD1–LD15 and the seven-segment display stayed dark. The
physical record passed at 19:39 EST. Blink remained loaded in SRAM, and
the APPLEPIE lease was checked in. The operation used volatile
configuration only.

The raw build, software, and physical records, programmed snapshot, and
migration logs are retained under
`~/.local/share/abc-company/vivado/2024.2/evidence/podman-cutover-2026-12-03`.
The physical record SHA-256 is
`849c9a1250a3a0e8186728b3d1c93723d02fdc97a92487b055545bcf7741aa33`.
The compact baseline exporter still expects the OpenXC7 utilization
fields. This engineering record accompanies the passing native Vivado
qualification records.
