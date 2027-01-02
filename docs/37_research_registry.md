# Read-only research artefact registry

The [registry](../research/registry.py) inspects closed-staged artefacts without writing to their
source. It imports manifest, score, episode arrays, per-seed progress, timings and early/stop
records, and checkpoint markers, indexes, arrays and league sidecars. Archived champions named
by progress are inspected too. It records file digests, decoded JSON and score episode arrays.
Checkpoint arrays are represented by shape, dtype and the digest of their original NPZ file.
Missing, incomplete and corrupt inputs appear in the issues list. Path-dependent metrics remain
unknown when unavailable. Legacy imports are ineligible, with their original scores preserved.

Call inspect(source) to obtain an observation. Call publish(database, source, source_id,
synthetic=...) to append a versioned legacy evidence event to a SQLite registry outside the source.
Synthetic provenance is explicit. Re-importing identical content under the same source ID returns
the same event ID. A change appends another observation. append_event accepts the versioned events
from the [research schema](36_research_record_contract.md). Event IDs are immutable. Schema replay
validates version identities and dependencies before insertion. SQLite transactions publish event
and index together. rebuild replaces the disposable index from the append-only event table. The
reader opens SQLite read-only. An interrupted transaction rolls back both writes.

The importer reports missing checkpoint files and missing champion archives rather than inventing
weights. NPZ files are loaded with object loading disabled. Source provenance, digest verification
against external authorities, access control, economic scoring and qualification belong to later
work. The fixture tests use synthetic projections and temporary directories. They do not establish
trading results.

Planned seeds are taken from the manifest as well as observed runs and directories. The seed view
distinguishes completed, stopped, failed and incomplete attempts. A completed attempt requires its
configured final checkpoint; a stopped attempt requires a stop record. Checkpoint marker version
and iteration, and checkpoint and champion state index names, dtypes and shapes are checked
against array metadata. Incomplete sets remain missing rather than being treated as corrupt.

list_validity returns each original payload with a replay-derived invalidated flag. Publication
and rebuild update the validity index transactionally. An older registry without the validity table
is read by replaying its existing events in a single SQLite read snapshot, and the next write or
rebuild creates the derived table.
