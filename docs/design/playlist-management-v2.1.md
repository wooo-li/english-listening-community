# 2.1 playlist management

Status: implemented in `2.1.0.dev1` on `develop/2.1`, for local development and
validation. This does not update a NAS installation. The 2.0 line remains
separate. See the [local verification record](../../validation/v2.1-playlists.md).

## User model

Music Assistant (MA) owns the playlist catalog and playlist identity. English
Listening reads and edits that catalog; it has no parallel saved playlist,
archive, Trash or copy-to-edit workflow. The Library page lists playlists
immediately. A playlist opens read-only until **Edit playlist** is selected.
There is no separate Audio library tab. **Choose existing audio** lives inside
the new/edit playlist editor and searches MA's indexed tracks, with pagination,
multi-selection and already-added indicators. User titles are never translated.

The editor supports name, track order, removal from the list, multiple audio
files selected together in the system file dialog. ZIP uploads are not supported
in the 2.1 standalone interface or its upload endpoint. Upload validation stages files without publishing a
playlist. Save publishes the validated audio and updates one MA playlist.
Cancel leaves existing lists unchanged; abandoned, unstarted upload previews
expire after 24 hours through the existing importer cleanup. Published audio is
retained for reuse even if a later save fails. Neither removing an entry nor
**Delete playlist** deletes audio files.

The interface defaults to the browser language and keeps the shared English /
Simplified Chinese preference. Language changes preserve the editor and picker
selection. **Use in a plan** updates the selected plan's draft and opens its
editor. The user must review/save the plan, including any learning-progress reset
required for changing the selected playlist.

## Source capabilities

| Source | Track edits | Rename | Delete |
| --- | --- | --- | --- |
| MA built-in, user-created playlist | Yes | Yes | Yes, after source sync verifies removal |
| Writable root M3U/M3U8 in the configured shared local folder | Yes; tracks from that folder/provider | No; name derives from filename | Yes; original list file and MA index, audio retained |
| MA generated/dynamic, unsupported source, nested or read-only file playlist | Read-only here | No | No |

New playlists use MA's built-in provider. Existing playlists keep their original
URI; the editor never silently migrates or clones them. The first release only
claims mutation compatibility for the two verified sources above. An upstream
provider's `is_editable` flag alone is not enough to guarantee rename, ordering
and delete behavior. Other sources remain accessible for listening and can be
managed in MA.

## Implementation

- `listening/library.py`: source capability checks, revision fingerprints,
  authenticated management routes and serialized mutation coordination.
- `listening/static/library.html` / `library.js`: native ES modules, responsive
  layout, accessible native dialogs, bilingual editor and existing-audio picker.
- `Importer.publish_audio`: existing path/size/audio validation, atomic
  publication of the validated batch, missing-tag supplementation, MA indexing,
  and upload-ID to MA-URI receipts. No extra M3U playlist is created.
- Existing `/api/uploads` and import previews are reused. HA authentication mode
  retains the legacy import page and its routes; the new manager is standalone.

| Route | Purpose |
| --- | --- |
| `GET /api/library/playlists` | Live MA catalog with capabilities and local plan references |
| `GET /api/library/playlist?uri=…` | Details, track identities, capabilities and revision |
| `GET /api/library/audio?search=…&offset=…` | MA indexed tracks; 50 results per page |
| `POST /api/library/save` | New/edit, immutable operation ID, revision and ordered entries |
| `POST /api/library/delete` | Revision-checked deletion after reference checks |

The same local login, same-origin protection and request logging protect these
routes. No MA credential is sent to the browser. Inputs cannot designate local
paths; staged upload IDs are resolved on the server. Filesystem mutation is
restricted to the configured provider and writable root M3U/M3U8 files; symlink
list files and paths escaping the shared audio root are rejected.

## Consistency, recovery and limits

MA 2.10.9 playlist add/remove commands return background task receipts. The
application waits for success and then reads back the track order and name.
MA can merge equivalent tracks during indexing, so verification uses MA provider
mappings, never guesses based on title or duration. Partial-success tasks are
reported as failures. Empty playlists are allowed for preparation but cannot be
used to start listening.

MA does not expose an atomic ordered-list replacement or revision compare-and-
swap. Built-in reordering removes old entries and adds the desired sequence;
other MA clients can observe intermediate states. Revision fingerprints catch
changes made before the save begins, but cannot guarantee isolation from an
external client editing during the same save. Do not edit the same list in two
applications simultaneously. The local engine lock prevents this installation
from loading a transient list at a new round boundary. Existing rounds retain
their snapshot and progress. Other installations sharing MA have their own
engine and cannot be locked by this application.

MA 2.10.9 caches built-in playlist tracks using whole-second file modification
times and does not replace the cached value when a forced read returns an empty
list. Before rebuilding an existing list, this adapter crosses a filesystem clock
tick (1.05 seconds), waits for removal, and forces an empty-list read before adding
the new order. This avoids MA treating the previous cached entries as duplicates
and silently adding nothing. Consecutive-save real-MA checks cover the workaround;
read-back validation still fails closed if actual contents differ.

SQLite `playlist-operation:` records are execution receipts, not the playlist
catalog: they retain the request signature, original/desired entries, MA task ID
and verified result so a retry does not blindly repeat a destructive command.
A lost create acknowledgement is reconciled through a unique temporary MA
playlist name; the final name is applied after contents are verified. A lost
mutation acknowledgement with an unconfirmed outcome fails closed. The UI keeps
that request unchanged for retry; if MA reports partial results, reload and
inspect before editing again. It does not claim automatic rollback or an
all-or-nothing MA transaction. Interrupted temporary playlists may remain visible
in MA and can be inspected; no second editable copy is created as a recovery
strategy.

Deletion blocks references in this installation's saved plans, drafts and saved
session configurations, including paused sessions. It does not know plans in
other independent applications. A source resync must confirm removal before
success is reported. Sync-back settings that retain a built-in source cause an
unconfirmed-delete error rather than a false success.

Limits remain 1 GB per upload, 256 MB per file, 1,000
uploaded audio files per batch and 2,000 tracks per managed playlist. MA deduplicates
track entries; use the plan's repeat count for repeated listening.

### Upload metadata review

After choosing audio files, review their original filenames, titles and albums.
Edit individual fields, use filenames without the final extension as titles,
or apply one album to the checked rows. Selection only scopes bulk edits.
Add the entire reviewed batch to the draft, then save the playlist to publish.
Changed tags are written and read back on the imported copies before publication
and MA indexing. Existing MA tracks keep their source metadata. Files without
writable tags can still be added with their original metadata.

In **Edit playlist**, owned uploads show their filename and inline Title and
Album fields. Both the upload review and playlist editor offer filename titles
and a batch album for the checked rows. Removing or moving a row removes or
moves its pending tag edits. Cancel discards the draft. **Save** writes the
edited shared files and syncs their filesystem provider once for all existing
files in the batch. Other playlists that use those files show the updated tags.

MA built-in playlists can retain the tags captured when a track was added.
The v2 library and new listening rounds resolve owned uploads from their file
tags. The read cache is keyed by file identity, size and modification time.
The track URI and playlist order stay stable across metadata edits.

### Playlist artwork

The cards and detail header use the first saved item's album thumbnail from
Music Assistant, with the track's embedded thumbnail as a fallback. Reordering
and saving invalidates the artwork cache. Empty lists and unavailable images
show a music note. Images load separately from the playlist and playback.

For audiobooks, a valid ISBN can identify an Open Library cover. If no ISBN is
available, audiobook items, M4B files, spoken-word genre tags, or a story-like
album title on an unclassified track can trigger a book search. The query uses
the album title and available author and accepts a single exact normalized
match with a cover. Search results are cached and requests are rate limited.
The browser loads book images from Open Library. MA credentials stay on the server.
