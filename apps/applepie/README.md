# A.P.P.L.E.P.I.E.

**ANANA Permissions Protected Lab Equipment Proxy for Internet Entities**

*Anana Banana Computing Company — Experimental Systems Division*

The laboratory is pleased to announce **A.P.P.L.E.P.I.E.**, an unusually scrupulous machine observer. Its present remit is to inspect the Digilent Basys 3 experimental computing apparatus (`board`) and the associated VGA monitor (`monitor`) using ordinary webcams. While the acronym is an administrative triumph, the photographic evidence is quite real.

A.P.P.L.E.P.I.E. is a native macOS camera endpoint and optional operator interface for the [headless lab broker](../../platform/lab_broker/README.md). It owns no leases. The company assures its operators that no instrument will be reprogrammed in the course of observation.

## Commissioning

A.P.P.L.E.P.I.E. requires macOS 14 or later and a Swift 6 toolchain. Full Xcode is not necessary when the selected Apple Command Line Tools include Swift Testing. Build and test from `apps/applepie/`:

```sh
bash scripts/test-swift.sh
bash scripts/build-app.sh release
open build/APPLEPIE.app
```

### Swift Testing toolchain

The standalone Command Line Tools 26.6 (Apple Swift 6.3.3) were verified on the Intel lab Mac. They already contain `Testing.framework`, its macro plugin and `lib_TestingInterop.dylib`. No additional installation, package dependency, or full Xcode download is needed on that host.

The test launcher supplies the missing framework and runtime search paths to SwiftPM, including its generated test runner. It also rejects a successful exit with no executed Swift Testing tests. The workspace command `./test applepie` uses the same launcher. With a compatible full Xcode toolchain, the launcher uses ordinary SwiftPM discovery.

For direct `swift test` on the verified standalone Command Line Tools, configure the compiler environment in a subshell:

```sh
(
    developer=$(xcode-select -p)
    frameworks="$developer/Library/Developer/Frameworks"
    libraries="$developer/Library/Developer/usr/lib"
    export ADDITIONAL_SWIFT_DRIVER_FLAGS="-F $frameworks -L $libraries -Xlinker -rpath -Xlinker $frameworks -Xlinker -rpath -Xlinker $libraries"
    swift test
)
```

This example assumes the standard Command Line Tools installation path without spaces. Prefer the launcher for automatic discovery and correctly quoted paths. Confirm that the output reports a nonempty passing Swift Testing run; a build-only success is not test evidence. Older Command Line Tools without the bundled framework need a compatible toolchain upgrade. Do not install full Xcode solely for testing without checking the available standalone tools first.

The resulting `.app` owns its macOS Camera permission via bundle ID `com.ananabanana.APPLEPIE` and `NSCameraUsageDescription`. Camera permission is requested only when the operator presses **Grant macOS Camera Access**. Merely launching A.P.P.L.E.P.I.E. or connecting a local socket does not open a camera.

For stable Camera authorization across rebuilds, sign with the same Apple Development or Developer ID certificate and launch from a consistent app path:

```sh
APPLEPIE_SIGN_IDENTITY="Apple Development: Your Name (TEAMID)" bash scripts/build-app.sh release
```

The default ad-hoc signature is for iteration only; macOS may treat a rebuilt ad-hoc-signed app as a different Camera-permission identity. The new `com.ananabanana.APPLEPIE` identity requires a fresh macOS Camera grant after replacing the old app.


1. Complete the headless broker cutover and start its service before opening the app. Grant Camera permission through macOS.
2. Choose a connected camera for Board and Monitor. Selected cameras support previews, manual photos and photos requested by the current lease holder. **Disabled** clears the role.
3. Click the camera image to start its local preview. Previews and photos use the highest supported resolution. Choose **Camera → Save Board JPEG** or **Save Monitor JPEG** for a local still. An already-running preview stays running during capture.
4. Press **Authorize Checkout** to enable shared lab checkout, even before an agent connects. Authorization expires after one continuous hour with no holder, active operation, or live waiter. **Revoke** blocks new admissions and lets any admitted operation finish.
5. A protocol v3 client checks out a hardware lease before requesting a still. The PGC bridge needs the protocol v3 update to use this socket and attach JPEGs. Native Codex T3 agents use the same lease and `./fpga capture board|monitor`, then their native image reader. Closing or restarting the app does not invalidate the broker lease. The **History** pane shows thumbnails while JPEGs are available, alongside broker checkout/release and verified or attempted FPGA programming, named flash uploads, no-ops and failures. Agent thread links retain their T3 destination; shell and application identities are plain text. Older lease records are read-only and deduplicated by event ID.

No background recording, remote server, cloud video stream, or FPGA programming is included.

For a software-only integration check that also works without the Swift Testing module, run `python3 scripts/test-headless-broker.py` from `apps/applepie`. Optionally pass `--pgc-checkout /absolute/path/to/pgc-v3-worktree` to exercise the actual PGC credential reader. The check uses temporary sockets and mock camera handlers, not webcams.

From a real native Codex T3 thread, `python3 scripts/test-native-codex.py --images /tmp/new-fixture-directory` exercises the actual runtime identity, temporary broker, mock FPGA admission and generated JPEGs for both roles. It does not use production lab state or physical devices. Read the two fixture JPEGs using Codex’s native image tool.

For protocol details, safety rules, limitations, and physical qualification steps, see [engineering operation notes](docs/operation.md). The [implementation brief](docs/implementation-brief.md) remains the original specification.

On first launch, A.P.P.L.E.P.I.E. copies any existing camera mappings and capture-history log from `~/Library/Application Support/A-LIAR/` into its new private `~/Library/Application Support/APPLEPIE/` directory, without overwriting newer settings. The old directory and any old JPEGs remain in place for recovery; the prior unattended session grant is deliberately not transferred.

## Icon credit

<a href="https://www.flaticon.com/free-icons/pie" title="pie icons">Pie icons created by Magnific - Flaticon</a>

## Registered applications

Open **Applications** in the checkout bar. Enter an application ID (for example,
`raster-engine` or `flash-atlas`) and press **Register…**, then confirm. The
list shows registered and revoked identities and whether a structurally valid
private local credential is present; presence does not verify its broker digest.
Use **Refresh** after changes made in an ordinary operator terminal. **Revoke…**
requires confirmation and prevents new admissions while admitted work drains.
Registration is independent of **Authorize Checkout** and never opens cameras,
checks out a lease or programs the FPGA. Camera permission is not required.

The native interface and `./fpga lease register-app`, `list-apps` and `revoke-app`
share the same private credential files, administration lock and broker authority.
An active missing, damaged or mismatched credential requires explicit revocation
before registration again. If local cleanup fails after revocation, use **Retry
cleanup…** after correcting the storage problem. For uncertain replies, refresh
and repeat the confirmed action. No credential value is displayed or sent to a
browser or camera client. See the [application access contract](../../platform/fpgatool/docs/applepie-lease.md#registered-local-applications).

Offline UI preview: `swift run ApplePie --ui-preview --applications` (synthetic
registrations, no real credentials or broker access).

Run `python3 scripts/test-applications.py` for isolated native/CLI registration,
revocation and failure checks. It uses disposable broker and credential directories
without accessing hardware, and works without the Swift Testing module.

## Complete lab activity

See the [consolidated operator guide and compatibility audit](../../docs/engineering/lab-broker-migration-closeout.md). Run `python3 scripts/test-history.py` for the isolated native history regression; run `swift run ApplePie --ui-preview` for offline mock activity (add `--history-warning` to see the unavailable-history state). Neither opens production hardware.

History projects each board activity into one row using its public `operation_id`
and `activity_id`. An admitted operation can contain several activities, so both
IDs are required; filenames, actors, times and secret tokens never determine a
pair. Records missing either ID remain separate, including unmatched legacy
starts and completions. Checkout, release and photos retain their own rows.

An activity keeps its first event ID and start position while its latest journal
outcome updates in place. Completion durations of **two seconds or more** show
both start and end times, including dates across midnight; shorter activities
show only the start time. Clock rollback never changes pairing or which outcome
is latest. Pending attempts, verified writes/activations, no-ops, failures,
interruptions and unresolved outcomes remain distinct. Projection uses all
loaded pages, rebuilds on refresh/restart, and leaves the audit journal and its
individual event IDs untouched.
