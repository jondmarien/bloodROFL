# Metadata comparison v1

This is the timed subset of the [design](../BLOOD-DESIGN.md). Both programs
must use these cases, caps, reads, selection rules and serialization. The
Rust executable is a separate offline comparator. Keep benchmark-only
instrumentation out of the shipping CLI.

## Commands and outputs

```text
summary FILE --player NAME#TAG
batch DIR --player NAME#TAG --format json
normalize DIR --player NAME#TAG --format json
```

* Summary emits one row. Batch emits one object with the ordered keys
  `schemaVersion` (1), `rows` (array of rows), `totals` (object).
  Normalize is a benchmark entry point with the same stdout as batch. It
  also writes elapsed integer nanoseconds and a newline to stderr. The
  other two commands leave stderr empty on success.
* A successful process exits 0. On error return nonzero, no JSON, and a
  sanitized diagnostic. No partial batch. Treat stdout and process
  arguments as private even though the row omits player identity.
* Encode compact UTF-8 JSON without BOM, spaces or ASCII-only escaping.
  Escape quote, backslash and controls per JSON, leave slash unescaped,
  and append one LF. Use the exact key order below and unsigned decimal
  integers, with no floating point or numeric strings. Compare bytes.
* This subset covers original filenames matching
  `^[A-Z0-9]+-[0-9]+[.]rofl$` (extension case-insensitive). Preserve the
  full stem as the private matchId string. No match inference from file
  contents. Renamed files, CSV, inspection and failure taxonomies are
  outside this benchmark.

## Work per process

1. One thread, no persistent worker. Batch and normalize enumerate the
   directory once, non-recursively, at most 1,024 entries and 1–64 regular
   replay files. Ignore other extensions. Reject linked replay entries.
   Sort the original ASCII filenames in ascending ordinal order.
2. For each file open once, check size (maximum 256 MiB), read exactly
   15 prefix bytes, then exactly the unsigned length at byte 14 in version
   bytes. Require RIOT, format 2 (u16 LE at 4) and nonempty dotted ASCII
   decimal components. Seek to end minus four, read the u32 LE footer
   length, require 1 byte through 4 MiB and space for a disjoint
   256-byte opaque signature before it. Seek to the start of that footer,
   read its exact length into memory, close. Use checked 64-bit offsets.
   Never read the body or signature. Retain all footers before batch
   parsing. No mmap, whole-file read, hashing or signature verification
   in the child.
3. Parse each entire UTF-8 JSON footer once. Require gameLength,
   lastGameChunkId and lastKeyFrameId as unsigned integers and statsJson
   as a string. Parse that decoded string once as a JSON array of at most
   64 objects. Match both RIOT_ID_GAME_NAME and RIOT_ID_TAG_LINE using
   exact case-sensitive string equality, splitting the supplied selector
   at its single # with both parts nonempty. Require exactly one hit.
4. Build the selected rows in order, compute totals and serialize to one
   byte buffer. For normalize start the monotonic timer immediately
   before parsing the first buffered footer, stop after serializing the
   batch, before the terminal LF or writing any output. No pre-parsed
   objects, repeated loops or reuse across launches. In the ordinary
   commands the driver times process creation through exit, including
   argument parsing, file operations and writing the LF-terminated buffer.

## Row in wire order

| Key | Value or source |
|---|---|
| schemaVersion | 1 |
| matchId | original filename stem |
| version | dotted header string |
| durationMs | gameLength |
| champion | SKIN |
| role | TEAM_POSITION without fallback |
| team | TEAM, 100 or 200 |
| result | WIN maps Win to Win and Fail to Loss |
| kills | CHAMPIONS_KILLED |
| deaths | NUM_DEATHS |
| assists | ASSISTS |
| gold | GOLD_EARNED |
| cs | MINIONS_KILLED + NEUTRAL_MINIONS_KILLED |
| damageToChampions | TOTAL_DAMAGE_DEALT_TO_CHAMPIONS |
| vision | VISION_SCORE |
| items | array of seven integers from ITEM0 through ITEM6 in order |
| objectives | ordered object below |
| metadata | "ok" |
| transport | "notChecked" |
| events | "unsupported" |

The objective keys below are always present. Emit JSON null for an absent
source field and preserve zero. These are player scoreboard counters.
They indicate neither when events occurred nor who else participated.

| Key | Source |
|---|---|
| barons | BARON_KILLS |
| dragons | DRAGON_KILLS |
| elders | ELDER_DRAGON_KILLS |
| heralds | RIFT_HERALD_KILLS |
| grubs | HORDE_KILLS |
| turrets | TURRETS_KILLED |
| inhibitors | BARRACKS_KILLED |
| nexus | HQ_KILLED |
| stolen | OBJECTIVES_STOLEN |

Require nonempty strings for champion and role. Player numeric inputs
are nonempty ASCII decimal strings converted to u64. Reject invalid
values and checked-add overflow. Totals contain exactly `games`, `wins`,
`losses`, `kills`, `deaths`, `assists` in that order. Count one result per
row and sum each K/D/A column. Counts are bounded by the file limit.
