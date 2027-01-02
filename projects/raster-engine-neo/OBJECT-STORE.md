# Object Store Neo

The trusted environment owns resources, working histories and canonical storage. Evaluators receive values and return results; they do not own document lifetimes or access IndexedDB directly.

## Representations and identity

- Canonical representation: serialized bytes, identified by BLAKE2s-128. Representation metadata belongs to the publication.
- Working representation: an isolated, structured-cloneable value with a versioned representation identifier. Shared memory and executable values are excluded.
- Resource: a stable name whose published binding identifies a publication. Publication IDs distinguish repeated publications of identical content.
- Working generation: a monotonically allocated bigint identifying a volatile history node. Edits do not hash or persist the value.

Conversion is supplied by the environment, independently of the store. The editor uses a string as its working value and UTF-8 bytes as its canonical representation. Its existing document function interface wraps strings in a text field. Codec invocations execute in the document evaluator.

## Working history

Opening a published resource materializes its working representation without allocating history nodes. The first conditional commit creates a baseline and a new generation. An unpublished resource starts with a volatile generation. Undo and redo traverse a branching history; editing after undo preserves alternative branches. Notifications carry a monotonically increasing sequence independent of generation identity. Saving preserves undo history. Discarding a published resource's working history restores its saved value.

## Publication

Publication pins the expected working generation, converts it to canonical bytes, hashes it, and conditionally updates the named binding in one IndexedDB transaction. The transaction stores deduplicated bytes and a publication record with its predecessor. Edits can continue during publication; completion marks only the pinned generation as saved. Conversion failures and conflicting persistent writers leave the working value intact.

## Editor prototype

Primary+S publishes, Primary+Z undoes, Primary+Shift+Z redoes; Ctrl+Y is also supported. These are environment actions, not editor-defined input mappings. The status output reports the generation, dirty state and published hash. Reload restores only the last publication. Browser storage is scoped to the origin, including the development server port.

## Current limits

The host uses a temporary edit capability binding, not a general authority broker. Histories are volatile and currently unbounded. There is no persistent draft recovery, cross-tab synchronization, history pruning, automatic conversion discovery, or general resource picker. IndexedDB is browser-managed storage, not an independent filesystem or backup. Browser sandboxing remains a prototype security boundary. Interaction checkpoints restore the originating view’s cursor and selection on undo/redo. Other views reconcile independently. Checkpoints are volatile and currently unbounded alongside working history. The demo has one named resource and no window manager.

### Interaction grouping

The interaction environment groups consecutive successful edits of the same semantic action and originating view when their input timestamps are at most 1000 ms apart and their generations are contiguous. Cursor movement, selection, focus loss, publication and history navigation close the group. Paste, cut and composition are isolated actions. The object store retains individual generations and supports atomic multi-edge traversal with one notification; it does not interpret grouping policy. Undo restores the first checkpoint and redo the final checkpoint of the group.
