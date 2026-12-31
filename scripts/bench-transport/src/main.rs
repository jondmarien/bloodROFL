//! Single-threaded legacy transport benchmark using unmodified ROFL-X.
use rofl_x::rofl::{
    block::BlockIterator,
    chunk::{ChunkIterator, ChunkRecord, CHUNK_HEADER_SIZE},
    decompress::decompress_chunk,
    stream::StreamTag,
    FileHeader, SIGNATURE_SIZE,
};
use serde::Serialize;
use std::{
    env, fs,
    io::{Read, Write},
    path::Path,
    time::Instant,
};

type Result<T> = std::result::Result<T, &'static str>;

#[derive(Default, Serialize)]
#[serde(rename_all = "camelCase")]
struct Counts {
    file_bytes: u64,
    chunks: u64,
    game_chunks: u64,
    keyframes: u64,
    starts: u64,
    sentinels: u64,
    compressed_bytes: u64,
    inflated_bytes: u64,
    blocks: u64,
    payload_bytes: u64,
}

#[derive(Default)]
struct Timers {
    inflate: u128,
    frame: u128,
}

fn inflate(c: &ChunkRecord) -> Result<Vec<u8>> {
    // Restrict the benchmark to one single-segment frame with a known,
    // bounded output/window. Stock decompress_chunk alone grows to EOF.
    let b = c.body;
    if !c.is_compressed()
        || !b.starts_with(&[0x28, 0xb5, 0x2f, 0xfd])
        || !matches!(b.get(4), Some(0xa0 | 0x60))
        || zstd::zstd_safe::find_frame_compressed_size(b).ok() != Some(b.len())
        || zstd::zstd_safe::get_frame_content_size(b).ok().flatten()
            != Some(c.uncompressed_len as u64)
    {
        return Err("frame");
    }
    let body = decompress_chunk(c).map_err(|_| "inflate")?;
    if body.len() != c.uncompressed_len as usize {
        return Err("length");
    }
    Ok(body)
}

fn frame(body: &[u8], n: &mut Counts) -> Result<()> {
    let mut cursor = 0;
    for block in BlockIterator::new(body) {
        let b = block.map_err(|_| "block")?;
        // Upstream yields a borrowed slice. Validate adjacency and progress,
        // without touching any payload content.
        let end = b.payload.as_ptr() as usize - body.as_ptr() as usize + b.payload.len();
        if b.offset != cursor || end <= cursor || end > body.len() {
            return Err("cursor");
        }
        cursor = end;
        n.blocks += 1;
        n.payload_bytes += b.length as u64;
    }
    if cursor != body.len() {
        return Err("end");
    }
    Ok(())
}

fn walk(path: &Path, timers: &mut Timers) -> Result<Counts> {
    if !fs::symlink_metadata(path).map_err(|_| "stat")?.is_file() {
        return Err("file");
    }
    let mut f = fs::File::open(path).map_err(|_| "open")?;
    let size = f.metadata().map_err(|_| "stat")?.len();
    if !(276..=256 << 20).contains(&size) {
        return Err("size");
    }
    let mut bytes = vec![0; size as usize];
    f.read_exact(&mut bytes).map_err(|_| "read")?;
    if f.read(&mut [0]).map_err(|_| "eof")? != 0 {
        return Err("changed");
    }
    drop(f);
    let header = FileHeader::parse(&bytes).map_err(|_| "header")?;
    if header.format_version != 2 {
        return Err("format");
    }
    if header.version.split('.').count() != 4
        || header
            .version
            .split('.')
            .any(|s| s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()))
    {
        return Err("version");
    }
    let tail = bytes.len() - 4;
    let footer = u32::from_le_bytes(bytes[tail..].try_into().unwrap()) as usize;
    if !(1..=4 << 20).contains(&footer) {
        return Err("footer");
    }
    let end = tail.checked_sub(footer + SIGNATURE_SIZE).ok_or("bounds")?;
    if end <= header.size {
        return Err("bounds");
    }
    let mut n = Counts {
        file_bytes: size,
        ..Counts::default()
    };
    let mut cursor = header.size;
    for item in ChunkIterator::new(&bytes, header.size, end) {
        let c = item.map_err(|_| "chunk")?;
        if c.offset != cursor || n.chunks >= 65536 {
            return Err("chunk");
        }
        cursor += CHUNK_HEADER_SIZE + c.body.len();
        n.chunks += 1;
        match c.stream_tag {
            StreamTag::Keyframe => n.keyframes += 1,
            StreamTag::StartKeyframe => n.starts += 1,
            StreamTag::StartSentinel => n.sentinels += 1,
            StreamTag::Unknown(_) => return Err("stream"),
            StreamTag::GameChunk => {
                let len = c.uncompressed_len as u64;
                if !(1..=64 << 20).contains(&len) || n.inflated_bytes + len > 1 << 30 {
                    return Err("limit");
                }
                n.game_chunks += 1;
                n.compressed_bytes += c.body.len() as u64;
                n.inflated_bytes += len;
                let start = Instant::now();
                let body = inflate(&c)?;
                timers.inflate += start.elapsed().as_nanos();
                let start = Instant::now();
                frame(&body, &mut n)?;
                timers.frame += start.elapsed().as_nanos();
            }
        }
    }
    if cursor != end || n.blocks == 0 {
        return Err("incomplete");
    }
    Ok(n)
}

fn run() -> Result<()> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let [mode, files @ ..] = args.as_slice() else {
        return Err("usage");
    };
    if !matches!(files.len(), 1 | 7) || !(mode == "verify" || mode == "measure") {
        return Err("usage");
    }
    let mut timers = Timers::default();
    let mut counts = Vec::new();
    for file in files {
        counts.push(walk(Path::new(file), &mut timers)?);
    }
    let mut output = serde_json::to_vec(&counts).map_err(|_| "serialize")?;
    output.push(b'\n');
    std::io::stdout().write_all(&output).map_err(|_| "output")?;
    if mode == "measure" {
        eprintln!("{} {}", timers.inflate, timers.frame);
    }
    Ok(())
}

fn main() {
    if let Err(stage) = run() {
        eprintln!("{stage}");
        std::process::exit(1);
    }
}
