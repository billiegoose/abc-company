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
| `checkout` | `checkout_id` (client-generated random UUID), `checkout_epoch` from status, `thread_id`, `display_name`, optional `ticket` | `lease_token` or a FIFO `ticket` |
| `status` | None | `lease_status` with authorization, checkout epoch, owner display metadata, waiting count, unresolved-operation state and overdue state when the current deadline is known |
| `refresh` | `ticket` | Same ticket, without claiming a lease or changing FIFO position |
| `cancel` | `ticket` | Ticket cancelled |
| `check_in` | `lease_token` | Lease releases after any active operation finishes |
| `begin_operation` | `lease_token`, increasing positive integer `sequence`, `budget_seconds` (1–3600), optional executor `pid` | `operation_token` |
| `finish_operation` | `lease_token`, `operation_token` | Matching operation retired |
| `capture` | `lease_token`, `camera` (`board` or `monitor`) | JPEG reference and capture metadata |

Use **AUTHORIZE** to open the queue before a client arrives.
Keep the same private `checkout_id` across retries and send the issued ticket
when polling for checkout. Give every new checkout a fresh random ID.
Retired IDs are rejected for the lifetime of the current broker process.
After a restart, read status and use the new checkout epoch and a fresh ID.
Refresh a waiting ticket before its 30-second expiry. Start a fresh checkout
if the ticket expires. The per-camera allowlist and macOS permission also
apply to `capture`. The broker's 20-second budget starts at admission and
covers startup, warm-up, frame acquisition, and saving. A startup that
exhausts the budget skips frame acquisition. The broker keeps the interlock
while camera cleanup or an already-started save finishes. Automated capture
stops and drains any stream it opens before releasing the interlock. An existing
matching operator preview can supply the frame and stays active. If cleanup
cannot be confirmed, the operation remains unresolved. Version 1 and 2
capture callers receive `lease_required` and must upgrade before they can capture.

Start hardware work only after admission and at most once per sequence. A
retry of an active sequence must use the original budget and PID and returns its
original token while the budget is valid. At the monotonic deadline, status
reports `operation_overdue: true` and admission retries return
`ok: false` with code `operation_overdue`. That reply includes the original
operation token solely so the client can report verified completion. A
finished sequence cannot be admitted again. The client
must bound the entire operation from the original admission attempt, including
transport drain, and send `finish_operation` only after it has confirmed
the operation and any child or device work have stopped. A lost socket,
deadline, check-in, or authorization revocation cannot confirm quiescence.
Persistent hardware modifications still require separate operator permission.

Before acknowledging admission, the broker creates the private
`operation-unresolved` interlock containing the executor PID when supplied beside the socket. After restart, old
credentials and authorization are gone and the interlock blocks all checkout.
Abandoned operations release automatically when the executor PID exits, or
20 minutes after the admitted operation budget expires. The same timeout
applies across broker restarts, including legacy markers. No operator recovery
procedure is required. Normal checkout authorization still applies after a
broker restart. Expiry releases ownership; it does not certify hardware state.

A successful capture returns `camera`, `filename`, `captured_at`, `width`,
`height`, `byte_count` and `sha256`. JPEG bytes stay on disk.

Captures are saved under `~/Library/Application Support/APPLEPIE/captures/`, directory mode 0700, generated `board-UUID.jpg` or `monitor-UUID.jpg` filenames, file mode 0600. A 16 MiB maximum JPEG size is enforced. Images older than ten minutes are cleared on the next successful capture, but their metadata remains permanently in the private `capture-history.jsonl` history unless explicitly removed outside the app. The PGC client checks the returned path, owner, size, JPEG signature, and SHA-256 and then places the verified bytes into the existing image attachment pipeline. Responses already staged for browser delivery are kept in memory across delivery retries, so capture is not repeated.

Use the PGC protocol v3 client with the
[explicit FPGA checkout workflow](../../../tools/fpgatool/docs/applepie-lease.md).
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
- [ ] Revoke during a capture and verify admissions stop while the admitted capture drains. Confirm idle expiry and app relaunch require authorization again.
- [ ] Confirm no Camera permission is requested by Terminal or PGC; no hardware bitstream or firmware is modified.

## Known software-vs-physical boundary

The Swift app and the mock socket/PGC integration compile and have automated tests. The operator's two physical webcams and TCC approval are needed to prove on-device previews, selection of the highest usable resolution, macOS AVFoundation still-photo delivery, and real ChatGPT image upload. A green software test is not a claim that physical capture has been qualified.

## Combined resource lease policy

`CombinedResourceLeasePolicy` is the in-memory ApplePieCore policy for a
single broker of the Basys 3 and the mapped cameras. The broker serializes calls
and uses elapsed monotonic time. Each cooperative client supplies a stable key
across retries. The app shows the T3 display name and thread ID of the holder
and FIFO waiters. Lease age, the idle countdown, draining and stale-operation expiry
status update without socket traffic.
The broker keeps lease and operation handles private when projecting status
for other clients.
Persistent changes require separate operator authorization.

- **AUTHORIZE** enables checkout in advance. A repeated AUTHORIZE during the
  same grant leaves the idle timer as it was. Authorization expires at one
  continuous hour with no owner, active operation, or live ticket. Becoming
  empty starts a fresh interval. Status polls observe deadlines without
  extending them, including when the last ticket expired between calls.
- **Request** checks out a free resource for the head of the FIFO or returns a
  ticket. The head has exclusive checkout priority once the resource is free
  and claims it on its next request. This keeps an unclaimed handoff subject to
  ticket expiry. A queued retry refreshes the same ticket in place for 30
  seconds. At the exact deadline the ticket expires, and a new request joins
  the tail. Cancel removes only the matching live ticket. An owner's retry
  returns its existing lease generation and preserves its checkout time.
- **Begin operation** requires the current lease and a positive budget of up
  to one hour. The broker must choose the budget for the specific operation
  and enforce the returned deadline using the same injected clock origin. Only
  one operation may be active. At ten
  minutes from checkout, a live waiter stops further admissions for the owner.
  A waiter arriving later triggers the same rule immediately. If the queue
  clears before the operation completes, the tenure rule allows the owner to
  continue. Check-in stops admissions immediately and waits for any active
  operation to finish before releasing the resource. Finishing requires the
  matching operation handle and confirmation that physical work has stopped.
  Even after a missed deadline, the policy holds exclusivity until completion.
- **Revoke** disables admissions and clears the queue immediately. Any active
  operation drains before the old lease is released, even if the operator
  authorizes again in the meantime. A restart starts unauthorized with a fresh
  generation namespace and an empty queue. The broker must confirm any work
  from the old process has stopped before serving new checkouts.

## Compact workbench

Board and monitor previews stack on the left. The independently scrolling
history pane stays visible on the right. Each dropdown lists **Disabled** and
the connected cameras available to that role. A camera can only be assigned
to one role at a time. Disconnected assignments resume when the camera returns
unless you clear the role. Cameras previously set to **Local only** start
disabled until you select them for sharing. Click a camera image to start its
local preview and use the pause overlay
to stop it. The top banner appears whenever macOS Camera permission is missing.
It does not block FPGA checkout.

The workbench uses the highest resolution the camera advertises within
APPLEPIE's image limits for both previews and JPEGs. Resolution is automatic by
design. Older preferences remain in the settings file for compatibility and have
no effect on capture. If the camera cannot start at the chosen resolution, the
app reports the failure.

The lease bar uses the combined-resource broker: Authorize Checkout, Revoke,
current thread, busy/draining and stale-operation expiry states. Its info button shows
full owner metadata, FIFO waiters, lease age and idle expiry. The footer’s network
button exposes the socket status and path.

History shows checkouts, releases and photos together, newest first. Click a
thread name to open it in T3 Code. Links use this Mac’s T3 environment ID. New
photos retain the admitted lease holder’s thread identity, and older photos with
only a PGC session still show that session. Click a thumbnail to reveal the JPEG
in Finder. Thumbnails are generated from available JPEGs and follow their expiry. Checkout events are recorded inside the coordinator, so brief leases
between UI refreshes are retained and retries do not duplicate entries. The latest
500 events are saved privately to `lease-history.json` off the UI/broker path.
Saving is asynchronous: abrupt termination can lose events not yet saved. Release
means the broker relinquished ownership (check-in, revocation, expiry or handoff),
not a claim about which of these caused it. Old versions did not record checkouts;
there is no fabricated backfill. A failed history load preserves the original file
and displays a warning rather than overwriting it.

For layout inspection without touching live equipment, run
`open -n build/APPLEPIE.app --args --ui-preview`. This mode opens no socket,
discovers no devices, reads/writes no operator settings, and cannot request Camera
permission. Native play/pause, settings and history controls use SF Symbols with
accessible labels and help text. Layout follows Apple's [progressive disclosure](https://developer.apple.com/design/human-interface-guidelines/layout) and
[macOS toolbar guidance](https://developer.apple.com/design/human-interface-guidelines/toolbars).

### Visual refresh validation (2026-12-03)

- Release build and ad-hoc signature verification passed with Swift 6.3.3.
- `swift test` is blocked on this host by the pre-existing missing `Testing`
  module in Command Line Tools. The two new history tests were also executed as
  a standalone assertion harness linked against the compiled ApplePieCore; both
  passed (brief leases, retry deduplication, FIFO handoff, revocation, round-trip
  storage, credential exclusion, mode 0600, retention and corrupt-file handling).
- The actual SwiftUI views were rendered at 860 × 700 and 760 × 600 requested content sizes in an isolated AppKit
  hosting window, with fixture thread metadata and no camera/broker access.
  Permission-needed and permission-granted screenshots were inspected. This
  caught and fixed a visible segmented-picker label wrapping into the history
  header. The fixture harness only relaxed model setters in a temporary copy to
  populate display state; production model setters remain private.
- LaunchServices did not expose a window for the separate bundled preview launch
  on this host. Full standalone launch, live camera rendering and physical capture
  remain manual checks; the hosting-window renders do not claim hardware testing.
