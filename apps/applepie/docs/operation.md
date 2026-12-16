# A.P.P.L.E.P.I.E. — engineering operation notes

## Build and application identity

- macOS 14+; Xcode 26.5 and Swift 6.3 verified during development.
- `swift test` tests pure configuration, camera selection, authorization, capture files, and the socket against mock capture handlers. It never opens a webcam.
- `bash scripts/build-app.sh [debug|release]` creates `build/APPLEPIE.app`, copies the privacy-bearing `Info.plist`, signs with `APPLEPIE_SIGN_IDENTITY` (default `-` for ad hoc), and verifies the signature. Run it with `bash`; the script need not be executable.
- Bundle identifier is `com.ananabanana.APPLEPIE`. For a durable TCC identity, always use the same signing certificate and a consistent app location such as `/Applications/APPLEPIE.app`. The default ad-hoc signature is not a durable identity across rebuilds. Check with `codesign -dv --verbose=4 build/APPLEPIE.app`.
- The app is unsandboxed. No Terminal/Python/PGC process requests Camera permission; only this app uses AVFoundation.
- This rename changes the bundle ID to `com.ananabanana.APPLEPIE`, so macOS Camera permission must be granted again. At first launch, a one-time migration copies only `settings.json` and `capture-history.jsonl` from the former `A-LIAR` Application Support directory when the new files do not already exist. Original files (including prior JPEGs) stay untouched for recovery; previous unattended access is never migrated. Old JPEG paths recorded in the copied history remain readable from the original directory while those files exist.

## Explicit privacy boundaries

1. App launch may list camera *names* but does not start sessions or ask for Camera permission.
2. A press on **Allow Camera…** invokes the ordinary macOS TCC prompt. A denied prompt must be changed in System Settings → Privacy & Security → Camera.
3. Click the camera image to start its local preview. Choose **Save Board JPEG** or **Save Monitor JPEG** from the **Camera** menu to save a local still without a lease. These commands require a connected, assigned camera, macOS Camera permission and no capture already in progress.
4. Automation starts denied. Press **Authorize Checkout** before or after clients connect to enable checkout of the shared FPGA and camera lease. Authorizing checkout alone opens no camera and touches no FPGA. Only the current lease holder can request automated stills. Selecting a camera allows the current lease holder to take photos, and **Disabled** clears the role. The camera must also be connected and permitted by macOS. Manual previews are local operator controls and require no agent lease. The broker trusts cooperative same-user clients to supply their T3 thread identity.
5. Local agent requests and capture activity appear in the app status line; a red **Capturing** indicator appears during still capture. Each successful manual or PGC photo is appended to a private `capture-history.jsonl` log, visible in the app with timestamp, role, source, dimensions, size, optional PGC session, and a Reveal action while the JPEG exists. History survives app restarts even after JPEG expiry. The app now JPEG-encodes exactly one on-demand frame from the same AVFoundation video stream used for the preview, at the highest usable preview resolution. It does not configure a separate AVCapturePhotoOutput. An already-running preview is reused rather than restarted; a newly started stream gets a brief auto-exposure warm-up before its frame is captured. Idle frames are discarded rather than recorded.
6. A.P.P.L.E.P.I.E. creates no TCP or HTTP listener and never streams video or uploads images. PGC may send one explicitly authorized JPEG as a ChatGPT image attachment using the normal conversation channel; that is the only intended external image transmission.

## Local Unix socket (protocol version 3)

The socket lives at `~/Library/Application Support/APPLEPIE/capture.sock` (0600)
in a private directory (0700). Only the app's Unix user can connect.
Send one JSON object followed by a newline per connection, up to 4096 bytes.
Replies contain `ok` and `version`, with `code` and `error` on failure.
Unknown request fields are rejected.

Every request includes `version: 3`, `command` and a stable PGC `session`.
The session and T3 `thread_id` use the same 128-byte ASCII identifier format.
The T3 `display_name` is nonblank UTF-8 of at most 128 bytes without control
characters. T3 metadata is for display and is supplied by cooperative clients.

| Command | Additional fields | Successful reply |
| --- | --- | --- |
| `capture` | `lease_token`, `camera` (`board` or `monitor`) | JPEG reference and capture metadata |

The camera-only endpoint accepts capture; lease commands go directly to the
[headless broker](../../../platform/lab_broker/README.md). Its UI controls send
administrative requests to that same authority. The per-camera allowlist and macOS permission also
apply to `capture`. The broker's 20-second budget starts at admission and
covers startup, warm-up, frame acquisition, and saving. A startup that
exhausts the budget skips frame acquisition. The broker keeps the interlock
while camera cleanup or an already-started save finishes. Automated capture
stops and drains any stream it opens before releasing the interlock. An existing
matching operator preview can supply the frame and stays active. If cleanup
cannot be confirmed, the operation remains unresolved. Version 1 and 2
capture callers receive `lease_required` and must upgrade before they can capture.

The headless broker commits durable admission before the native app opens a
camera. The adapter starts its conservative budget before admission and reports
completion only after capture and cleanup return. An ambiguous admission or
completion, or unconfirmed camera cleanup, fails closed. The SQLite journal
owns operation recovery; the old `operation-unresolved` directory is a durable
cutover fence, not a current operation record. Never delete it manually.
Closing/relaunching the GUI preserves live leases; broker restart changes the
epoch and requires new authorization. Persistent hardware modifications still
require separate operator permission.

A successful capture returns `camera`, `filename`, `captured_at`, `width`,
`height`, `byte_count` and `sha256`. JPEG bytes stay on disk.

Captures are saved under `~/Library/Application Support/APPLEPIE/captures/`, directory mode 0700, generated `board-UUID.jpg` or `monitor-UUID.jpg` filenames, file mode 0600. A 16 MiB maximum JPEG size is enforced. Images older than ten minutes are cleared on the next successful capture, but their metadata remains permanently in the private `capture-history.jsonl` history unless explicitly removed outside the app. The PGC client checks the returned path, owner, size, JPEG signature, and SHA-256 and then places the verified bytes into the existing image attachment pipeline. Responses already staged for browser delivery are kept in memory across delivery retries, so capture is not repeated.

Use the PGC protocol v3 client with the
[explicit FPGA checkout workflow](../../../platform/fpgatool/docs/applepie-lease.md).
In the abc-company shell, set `PGC_SESSION_ID` to the calling PGC routing ID,
then run `./fpga lease checkout --thread-id '<T3 thread ID>' --display-name '<T3 thread name>'`.
If queued, repeat that checkout within 30 seconds or use `./fpga lease cancel`.
Once APPLEPIE shows the T3 owner and checkout succeeds, make the tool call
from the same PGC session.

```json
{"session":"<current-PGC-routing-id>","id":"inspect-board","tool":"camera","camera":"board"}
```

When done, run `./fpga lease check-in` with the same session ID. Capture
reads the session's current checkout for each call. If the broker restarts,
is revoked, or expires, have the operator AUTHORIZE again and check out
before requesting another capture.

If the app is closed, Camera permission is denied, the chosen webcam disconnects, the camera isn't allowlisted, or the client has no valid lease, the request fails without attaching an image. Batch calls can request both roles; PGC's 40 MiB total image limit still applies. The `chatgpt-web` backend supports attachments; the `terminal-browser` backend returns an unsupported-tool error.

## Physical qualification checklist (requires Billie)

- [ ] With the app launched from its final signed location, approve Camera access through macOS and confirm it appears under Camera privacy settings.
- [ ] With both webcams connected, verify they appear separately, assign `board` and `monitor`, relaunch, and verify mappings persist.
- [ ] Start each preview and confirm it shows the expected instrument. Save a JPEG from each camera using the **Camera** menu, then repeat through a checked-out client. Check the red capture indicator, photo history, dimensions, and contents.
- [ ] Unplug/replug one USB webcam: expect a disconnected state, unchanged mapping, and restoration on reappearance without accidental remapping.
- [ ] Press **Authorize Checkout** before connecting a client. Verify the idle countdown appears. Check out with a synthetic client and verify its name, T3 thread ID and advancing lease age. Queue another client and verify FIFO order. Check in and cancel any remaining tickets to see a fresh idle countdown.
- [ ] With a lease and an allowlisted camera, expect a JPEG attachment and a persistent history entry. Verify other clients and disallowed cameras are denied.
- [ ] Revoke during a capture and verify admissions stop while the admitted capture drains. Confirm idle expiry and broker restart require authorization again, while GUI relaunch preserves a live checkout.
- [ ] Confirm no Camera permission is requested by Terminal or PGC; no hardware bitstream or firmware is modified.

## Known software-vs-physical boundary

The Swift app and the mock socket/PGC integration compile and have automated tests. The operator's two physical webcams and TCC approval are needed to prove on-device previews, selection of the highest usable resolution, macOS AVFoundation still-photo delivery, and real ChatGPT image upload. A green software test is not a claim that physical capture has been qualified.

## Combined resource lease policy

The headless service is authoritative for FIFO, tenure, idle countdown, busy,
draining, recovery and checkout/release history. APPLEPIE polls status and
history and presents the generic client identity or optional T3 display
metadata. The prior Swift coordinator and policy have been removed. Camera
mapping, automation allowlist, operator previews and macOS TCC stay native.
The GUI retains its prior local display history and merges stable broker event
IDs without duplicating retries. A broker outage disables its authorization
controls and prevents agent captures, but local operator previews remain
available. The service never opens a camera itself.
