# Legacy transport benchmark contract v1

This is a separate benchmark entry point for the verified subset. Restrict
comparison to the approved private manifest. It neither selects a
production adapter by patch nor authorizes unknown files.

## Invocation

```text
verify FILE
verify FILE FILE FILE FILE FILE FILE FILE
measure FILE
measure FILE FILE FILE FILE FILE FILE FILE
```

One native x64 process, one thread, one or seven distinct approved inputs
in argument order. The driver sorts passes by four numeric version parts,
then ascending lowercase SHA-256 as a tie-breaker. It assigns ordinals 01
through 14, batch-a = 01 through 07 and batch-b = 08 through 14. Each
file therefore occurs once in each workload shape per round. No discovery,
hashing, caching across files or interpreter in the measured executable.

Both modes emit a compact JSON array of counts in argument order. Each
object has exactly the following integer keys in wire order. Encode UTF-8
without BOM or spaces and terminate with one LF. Accumulate in u64. Bounds
below keep all counters within range.

| Key | Definition per file |
|---|---|
| fileBytes | Complete original size |
| chunks | All physical records, including both marker types |
| gameChunks | Tag 1 records |
| keyframes | Tag 2 records |
| starts | Tag 3 records |
| sentinels | Tag 4 records |
| compressedBytes | Sum of compressed tag 1 body lengths, excluding chunk headers |
| inflatedBytes | Sum of exact decoded tag 1 body lengths |
| blocks | All framed tag 1 blocks including zero-length payloads |
| payloadBytes | Sum of block payload lengths excluding framing |

Exit 0 only after complete consumption. Verify has empty stderr. Measure
writes two positive decimal integer nanosecond totals to stderr separated
by one space and terminated by LF, inflation first and framing second.
On failure exit nonzero with no JSON or partial result and only a short
stage diagnostic. Never log paths, input bytes, identities or block fields.

## Work and limits

1. Sequentially reject linked or nonregular files, open once, bound length
   to 276 bytes through 256 MiB, allocate a fresh whole-file byte buffer,
   read exactly that length and check EOF. Close before parsing. Release
   the buffer before opening the next file. No mmap or parallel reads.
2. Require RIOT, u16 LE format 2 at offset 4, unsigned version length at
   14 and four nonempty dotted ASCII decimal parts at 15. Read the final
   u32 LE footer length (1 byte through 4 MiB). Subtract 4, that length
   and 256 opaque signature bytes from the file size using checked
   arithmetic. Require a nonempty interval from header end to this boundary.
   Do not parse metadata, validate signatures or interpret packets.
3. Walk up to 65,536 consecutive physical records exactly to the boundary.
   Each header is 17 bytes. The high byte of the second ID at header
   offset 8 selects the stream. Unsigned LE lengths at 9 and 13 specify
   decoded and compressed bytes. Body length is compressed length if
   nonzero, decoded length otherwise. Reject unknown streams, overruns,
   trailing fragments and nonprogress. Count tags 2, 3 and 4 and skip
   their bounded bodies without inflation or framing.
4. For tag 1 require 1 byte through 64 MiB decoded per record and at most
   1 GiB cumulatively per file. Start the inflation timer. Require a
   compressed body, standard Zstandard magic, single-segment descriptor
   0x60 or 0xa0, exactly one frame consuming the body, and frame content
   size equal to the bounded declared decoded length. This limits the
   single-segment window as well. Inflate into a fresh owned byte buffer
   with exact length validation. Stop the timer. Match the same frame
   checks and Zstandard 1.5.7 on the other side. The Rust harness uses
   zstd-safe frame inspection and unchanged ROFL-X decompress_chunk.
5. Start the framing timer. Reset prior timestamp, packet ID and parameter
   to zero **for each GameChunk** as in upstream BlockIterator. Consume one
   marker byte per block, then the following fields in order, all
   multibyte values little-endian.

   | Mask | Set | Clear |
   |---|---|---|
   | 0x80 | add u8 milliseconds times 0.001 to accumulated f32 seconds | replace with f32 |
   | 0x10 | u8 length | u32 length |
   | 0x40 | reuse previous ID | replace with u16 |
   | 0x20 | add signed i8 to parameter modulo 2^32 | replace with u32 |

   Validate remaining length, advance over the borrowed payload, count
   each block and sum payload lengths. Require strict forward progress,
   consecutive boundaries and exact body exhaustion. Stop the timer.
   Free the decoded buffer before the next record. No payload copying,
   classification, semantic decoding or recovery scans. Reject files
   yielding zero blocks. The counts check framing only. They cannot
   validate decoded timestamp, ID or parameter values.
6. Use high-resolution monotonic timers. Sum the two non-overlapping
   intervals independently across all GameChunks in the invocation.
   File I/O, chunk traversal, dispatch, size quotas, buffer release,
   process startup, JSON output and termination contribute to wall time
   only. Peak working set is measured for the entire child. No subtraction
   of separate runs to estimate a stage.

The [driver](../../../scripts/bench-transport/run.py) compares every byte
against the private manifest before accepting any observation. Preserve
the manifest, driver, order, stream scope, checks, timing boundaries,
filesystem, toolchain settings and workload shapes for the later run.
