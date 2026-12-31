# Native offline replay reader

## Scope and evidence

The reference is Toastaspiring/ROFL-X 88954be66da506f188fbd134944fdfd8334ad846.
The fork and upstream HEAD agreed at intake. Retain LICENSE and CREDITS.md,
including Mowokuma's original parser credit and the permission terms. All
new parsing belongs in a separate Blood package under `blood/`. Never call
Rust or Python from the shipped executable. No client, archive emulator,
live process, account, network or game automation.

Rust uses clap, serde/serde_json, rayon, thiserror, zip and zstd. Its default
emulator feature adds unicorn-engine 2.1.1. Disable defaults for the reference.
`file`, `decode` and `fields` concern decoder archives. `inspect`, `summary`
and `explore` include transport analysis. The upstream transport smoke test
can return early without ROFL_X_SAMPLES_DIR. Count actual replay walks separately.
See [upstream coverage](COMPATIBILITY.md). Evidence does not transfer between patches.

| Source | Blood responsibility | Evidence required |
|---|---|---|
| rofl/header, mod, signature | container, bounded reads, trailer ranges, opaque signature | exact boundaries and every truncation |
| rofl/metadata, summary, replay_info | scoreboard and sanitized rows | nested JSON and differential goldens |
| cli, main, error | command validation, output, rename planning and failures | process exit, JSON, CSV and path tests |
| rofl/chunk, decompress, stream | physical records, exact bounded inflation, stream state | older oracle and corrupt frames |
| rofl/block | patch-selected framing with monotonic cursor | exact consumption and matching counts |
| packet, game, explore | optional independently evidenced analytics | per-field proof and scoreboard reconciliation |
| emulator, archive tools | excluded | no runtime dependency |

## Parsing contract

Use unsigned 64-bit offsets. Check offset <= end and length <= end - offset
before advancing or slicing. Reject arithmetic overflow. Start with a
256 MiB regular-file cap, 4 MiB footer, 64 players, 64 MiB per inflated
chunk and 1 GiB cumulative inflation. Limit directory enumeration and JSON
depth. Prefer positional reads for metadata if the same strategy is used
for both benchmark programs. Otherwise use identical bounded whole-file reads.
Do not allocate by a wire count until remaining bytes and quotas allow it.

Require RIOT at 0, little-endian u16 2 at 4, preserve bytes 6..14 as
opaque, read unsigned version length at 14 and nonempty dotted decimal
version at 15. Read final u32 LE metadata size. Footer begins that many
bytes before the length. Reserve 256 opaque bytes immediately before the
footer. Reject overlap with header. The signature is not authenticated.
Validate UTF-8, parse gameLength in ms, lastGameChunkId, lastKeyFrameId
and statsJson string, then parse its player array separately. Require a
unique exact game name and tag match. Do not infer roles by index. Distinguish
absent optional fields from zero. Do not echo private JSON or names in errors.

Use typed failures for IO, magic, format, version, length, limit, UTF-8,
outer/inner JSON, field, player missing/ambiguous, conflict and unsupported.
Report stage and absolute byte offset where known. Give a relative decoded
index for inner JSON when available. Escaping makes a decoded index unsuitable
as a file offset. Fail the command on any invalid input without partial success.

The legacy chunk header is 17 bytes. Select a version adapter before reading
the body. Each adapter yields the next offset, borrowed payload, stream and
expected output size. Require forward progress, bounded Zstandard output,
exact decompressed length and exact end before the signature. Keep framing
state per logical stream. A successful inflation proves no packet semantics.
Treat unknown packet types as opaque. Never scan ahead and silently resync.

## CLI v1

* `inspect FILE` emits a JSON object with schemaVersion, format, version,
  durationMs, playerCount and distinct metadata, transport and event status.
* `summary FILE --player NAME#TAG` emits one privacy-filtered scoreboard row.
* `batch DIR --player NAME#TAG --format json|csv` processes regular .rofl
  files only, in deterministic order. JSON contains rows and totals. CSV has
  a fixed header, escaped fields and one row per game. Never print a Riot
  ID, PUUID, raw filename or raw metadata in these outputs.
* `rename DIR --player NAME#TAG --dry-run` previews changes. Require an
  exclusive --apply for mutation. Extract a unique platform-match token
  from the basename, never guess an ID from opaque bytes. Use safe filename
  components, preflight the entire set case-insensitively and perform an
  atomic no-replace operation per file. Refuse links, ambiguous IDs and
  destinations occupied after preflight. Disclose partial application on IO failure.

Freeze the exact benchmark JSON keys with the BEFORE harness. Minimum row
semantics are match ID (filename provenance), version, duration, champion
(SKIN), role (TEAM_POSITION), team, result, kills, deaths, assists, gold,
CS (lane plus neutral), damage to champions, vision, seven item slots and
available objective counts. Include explicit support states. Sum counts
with checked arithmetic. Public goldens use invented IDs and values.

## Compatibility at design review

| Input | Rust history | Blood evidence required |
|---|---|---|
| 15.1–15.5, 16.7–16.9, 16.19 | upstream reports transport coverage | real older fixtures pending |
| 16.24.846.9498 | seven scoreboards independently read during intake | private oracle, transport study, events unsupported |
| Other ROFL2 | unknown | identify version, report unverified, no speculative transport |
| Other container | outside scope | typed rejection |

Review decisions: a scoreboard can succeed without a valid packet decoder.
Do not gate it on walking chunks. Distinguish a missing match token from a
corrupt replay. Do not convert a hanging upstream command into a timing.
Reject shared writable output between workers and keep the original corpus read-only.
