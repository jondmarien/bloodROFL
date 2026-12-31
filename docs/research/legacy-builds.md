# Transport and block framing across ROFL2 builds

Twenty-two further private replays, offline, file bytes only. None of them is one
of the seven behind [16.24.md](16.24.md).

There are **three layouts, not two**. The two changes seen in 16.24 did not arrive
together: build 16.21 has the extra record byte but still uses the old blocks.

| Layout | Byte after the 17-byte record header | f32 clock after block time | Builds here |
|---|---|---|---|
| A | absent | absent | 15.15 to 16.18 |
| B | present, always 4 | absent | 16.21 |
| C | present, always 4 | present | 16.24 |

All 18 ROFL2 replays read exactly from the header to the signature, in every
stream: 1,789 records, 1,771 Zstandard frames and 31,531,039 blocks. That includes
the four replays the upstream reader rejects, one in layout B and three in C. The
other four replays are the older format 0 and were only identified.

## Reproduce

Needs Python 3.14 or later. No packages, no network.

```powershell
$env:ROFL_LEGACY_DIR = '<folder of .rofl files>'
python -I scripts/research/legacy_study_test.py
python -I scripts/research/legacy_study.py $env:ROFL_LEGACY_DIR --expect 22
```

The study takes about 20 seconds with its default eight processes. It prints JSON
grouped by build and exits non-zero on any failure, on a build missing from its
allowlist, or on the wrong number of replays. It prints no names, metadata, packet
or entity ids, or payload bytes. The 15 tests use invented data only.

## Evidence per build

| Build | Replays | Layout | Records | Frames | Blocks, stream 1 | Blocks, stream 2 |
|---|---|---|---|---|---|---|
| 15.15.701.6241 | 2 | A | 159 | 157 | 2,355,577 | 503,314 |
| 15.18.710.2811 | 4 | A | 446 | 442 | 6,035,652 | 1,391,436 |
| 15.19.714.7225 | 1 | A | 103 | 102 | 1,442,020 | 328,875 |
| 15.19.715.1836 | 1 | A | 106 | 105 | 1,531,081 | 346,969 |
| 15.23.728.3286 | 1 | A | 100 | 99 | 1,649,229 | 425,453 |
| 16.8.764.3737 | 1 | A | 94 | 93 | 1,305,987 | 202,571 |
| 16.13.791.5903 | 1 | A | 118 | 117 | 1,623,741 | 469,290 |
| 16.14.794.5912 | 1 | A | 116 | 115 | 1,706,315 | 447,605 |
| 16.14.794.9266 | 1 | A | 131 | 130 | 1,783,140 | 561,478 |
| 16.18.817.5716 | 1 | A | 55 | 54 | 638,482 | 128,878 |
| 16.21.834.2754 | 1 | B | 101 | 100 | 1,577,724 | 511,803 |
| 16.24.845.1217 | 1 | C | 112 | 111 | 1,543,472 | 462,410 |
| 16.24.846.9498 | 2 | C | 148 | 146 | 2,064,446 | 494,055 |

Streams 3 and 4 add one record and one block each per replay. Upstream's smoke
test only opens stream 1, so streams 2, 3 and 4 are new coverage.

Format 0, outside scope: three replays of 13.10.509.8402 and one of
13.11.512.9046. The build comes from their plain-text `gameVersion`. Their header
is different and nothing else in them was read.

## How the layout was decided

The study finds the layout from the bytes and compares it with the allowlist only
afterwards. A test checks that a wrong allowlist entry cannot steer the result.

* **Leading byte.** Four rules were tried: absent, present, present but counted in
  the compressed length, and present only on compressed records. Exactly one reads
  and inflates every record in each replay. The other three fail by record 2.
* **Framing.** The same 72 framings as in the 16.24 study were tried on all 1,753
  chunks with more than one block. Exactly one per replay consumes them all.
  Layout C framing fits 0 of 99 chunks in 16.21, and layout A framing fits 0 of
  254 in 16.24.
* **A second reader.** A separately written block decoder gave the same number of
  blocks as the length walk in every chunk.

These also held in all 18 replays:

* The magic-number scan finds exactly the frames the length walk reaches.
* The record total is `lastGameChunkId + lastKeyFrameId`. Streams 3, 4 and 1 share
  one counter and stream 2 has its own, both without gaps.
* Only the stream 4 record is raw. Its body is one full block header plus 2 bytes:
  17 bytes in A and B, 21 in C.
* Marker low bits are 1, 2 or 3, fixed per packet id within a replay. The first
  block of each chunk stores every field in full.
* Time never runs backwards inside a chunk, each stream 2 record has one time, and
  the last time is within 1.2 ms of `gameLength`.
* 99.8% of param steps over 127 land on an id also stored in full when read as
  signed, against 12.8% unsigned. The signed step therefore holds for all builds.
* Reading param before packet gives 1,009 to 1,309 distinct packet ids per replay,
  against 228 to 274 in the documented order.
* In layout C the clock keeps a fixed offset from time **inside each chunk**, to
  within 1 ms. With the two fields swapped, 4,544,063 blocks break that. The offset
  is not the same across a replay: stream 3 stores time 0 and clock 0, while streams
  4, 2 and 1 share another offset. See
  [the scope of the 2 ms rule](16.24.md#scope-of-the-2-ms-rule).
* No frame has a checksum.

## Negative controls

| Control | Tried | Accepted |
|---|---|---|
| Record region start or end moved by one byte | 72 | 0 |
| Chunk with its first byte removed | 1,753 | 40 |
| Chunk with its middle byte removed | 1,753 | 22 |
| Chunk with its middle byte doubled | 1,753 | 54 |
| Chunk with its last byte removed | 1,753 | 0 |

**Landing exactly on the end of one chunk is weak evidence.** A walk that has lost
its place can recover and still finish exactly, as it did in 116 of 7,012 damaged
chunks. The best wrong framing also fits up to 5 chunks in a replay. The result
here rests on every chunk of a replay fitting, at least 53 each time.

Adding the value rules below cuts the 116 accepted chunks to 11. They reduce
silent misreads but do not remove them.

## Recommended allowlist

Select by the exact version string:

| Layout | Exact builds |
|---|---|
| A | `15.15.701.6241`, `15.18.710.2811`, `15.19.714.7225`, `15.19.715.1836`, `15.23.728.3286`, `16.8.764.3737`, `16.13.791.5903`, `16.14.794.5912`, `16.14.794.9266`, `16.18.817.5716` |
| B | `16.21.834.2754` |
| C | `16.24.845.1217`, `16.24.846.9498` |

* Report every other build as transport unverified and do not walk it. That
  includes builds between two listed ones, and builds only upstream has tested.
* Reject format 0 by its format field before reading a version.
* Make the leading byte and the block clock two separate settings, as in the
  [adapter proposal](16.24.md#adapter-proposal).
* Never try one layout and fall back to another.
* Value rules for all layouts: leading byte 4 where present, marker low bits 1 to
  3, first block stored in full, time finite and never decreasing within a chunk.
  For C, also a clock offset within 2 ms of the first block in the same chunk, never
  compared between chunks or streams.
* Count whole milliseconds since the last absolute time. Adding steps in an f32
  drifts by up to 45 ms here too.
* Reject the whole replay on the first error.

## Limits

* Ten of the 13 builds rest on one replay each. 16.24.846.9498 has nine, counting
  the seven in the earlier study.
* The leading byte appeared after 16.18.817.5716 and by 16.21.834.2754. The clock
  appeared after 16.21.834.2754 and by 16.24.845.1217. The exact patches are
  unknown. Upstream reports 16.19 as readable with layout A, which was not checked
  here.
* Queues, remakes and pauses were not distinguished.
* The meaning of the leading byte, the clock and the marker low bits is unknown.
* Payloads and packet meaning were not studied. Event status stays unsupported.
* Python's zstd and the Rust crate both use libzstd, so a shared decoder bug would
  not show. The signature is not verified.
