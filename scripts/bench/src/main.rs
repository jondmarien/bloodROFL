//! Offline benchmark only. Keep the upstream ROFL-X / Mowokuma parser intact.
use rofl_x::rofl::{FileHeader, SIGNATURE_SIZE};
use serde::Serialize;
use serde_json::Value;
use std::fs::{self, File};
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::time::Instant;

type Result<T> = std::result::Result<T, &'static str>;

struct Input {
    id: String,
    version: String,
    json: Vec<u8>,
}

fn match_token(path: &Path) -> Result<String> {
    let name = path
        .file_stem()
        .and_then(|s| s.to_str())
        .ok_or("filename")?;
    let (platform, number) = name.split_once('-').ok_or("token")?;
    if platform.is_empty()
        || !platform
            .bytes()
            .all(|c| c.is_ascii_uppercase() || c.is_ascii_digit())
        || number.is_empty()
        || !number.bytes().all(|c| c.is_ascii_digit())
    {
        return Err("token");
    }
    Ok(name.to_owned())
}

fn load(path: &Path) -> Result<Input> {
    if !fs::symlink_metadata(path).map_err(|_| "stat")?.is_file() {
        return Err("file");
    }
    let id = match_token(path)?;
    let mut f = File::open(path).map_err(|_| "open")?;
    let size = f.metadata().map_err(|_| "stat")?.len();
    if !(15 + 1 + 256 + 4..=256 * 1024 * 1024).contains(&size) {
        return Err("size");
    }
    let mut prefix = [0; 270];
    f.read_exact(&mut prefix[..15]).map_err(|_| "prefix")?;
    let end = 15 + prefix[14] as usize;
    f.read_exact(&mut prefix[15..end]).map_err(|_| "version")?;
    let header = FileHeader::parse(&prefix[..end]).map_err(|_| "header")?;
    let version = header.version;
    if header.format_version != 2
        || !version.contains('.')
        || version
            .split('.')
            .any(|part| part.is_empty() || !part.bytes().all(|b| b.is_ascii_digit()))
    {
        return Err("format");
    }
    let mut tail = [0; 4];
    f.seek(SeekFrom::End(-4)).map_err(|_| "seek")?;
    f.read_exact(&mut tail).map_err(|_| "trailer")?;
    let n = u32::from_le_bytes(tail) as u64;
    let start = (size - 4).checked_sub(n).ok_or("size")?;
    if n == 0 || n > 4 * 1024 * 1024 || start < (end + SIGNATURE_SIZE) as u64 {
        return Err("bounds");
    }
    f.seek(SeekFrom::Start(start)).map_err(|_| "seek")?;
    let mut json = vec![0; n as usize];
    f.read_exact(&mut json).map_err(|_| "footer")?;
    Ok(Input { id, version, json })
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Row {
    schema_version: u8,
    match_id: String,
    version: String,
    duration_ms: u64,
    champion: String,
    role: String,
    team: u64,
    result: &'static str,
    kills: u64,
    deaths: u64,
    assists: u64,
    gold: u64,
    cs: u64,
    damage_to_champions: u64,
    vision: u64,
    items: [u64; 7],
    objectives: Objectives,
    metadata: &'static str,
    transport: &'static str,
    events: &'static str,
}

#[derive(Serialize)]
struct Objectives {
    barons: Option<u64>,
    dragons: Option<u64>,
    elders: Option<u64>,
    heralds: Option<u64>,
    grubs: Option<u64>,
    turrets: Option<u64>,
    inhibitors: Option<u64>,
    nexus: Option<u64>,
    stolen: Option<u64>,
}

fn row(input: &Input, player: (&str, &str)) -> Result<Row> {
    // One parse per layer. Upstream Metadata discards tags and most counters.
    let outer: Value = serde_json::from_slice(&input.json).map_err(|_| "outer")?;
    for key in ["lastGameChunkId", "lastKeyFrameId"] {
        outer[key].as_u64().ok_or("outer counter")?;
    }
    let stats: Value =
        serde_json::from_str(outer["statsJson"].as_str().ok_or("stats")?).map_err(|_| "inner")?;
    let entries = stats.as_array().ok_or("roster")?;
    if entries.len() > 64 || entries.iter().any(|p| !p.is_object()) {
        return Err("roster");
    }
    let mut hits = entries.iter().filter(|p| {
        p["RIOT_ID_GAME_NAME"].as_str() == Some(player.0)
            && p["RIOT_ID_TAG_LINE"].as_str() == Some(player.1)
    });
    let p = hits.next().ok_or("missing")?;
    if hits.next().is_some() {
        return Err("ambiguous");
    }
    let string = |key: &str| p[key].as_str().filter(|s| !s.is_empty()).ok_or("field");
    let number = |key: &str| {
        let raw = string(key)?;
        if !raw.bytes().all(|b| b.is_ascii_digit()) {
            return Err("decimal");
        }
        raw.parse::<u64>().map_err(|_| "range")
    };
    let optional = |key: &str| p.get(key).map(|_| number(key)).transpose();
    let team = number("TEAM")?;
    if !matches!(team, 100 | 200) {
        return Err("team");
    }
    Ok(Row {
        schema_version: 1,
        match_id: input.id.clone(),
        version: input.version.clone(),
        duration_ms: outer["gameLength"].as_u64().ok_or("duration")?,
        champion: string("SKIN")?.to_owned(),
        role: string("TEAM_POSITION")?.to_owned(),
        team,
        result: match string("WIN")? {
            "Win" => "Win",
            "Fail" => "Loss",
            _ => return Err("result"),
        },
        kills: number("CHAMPIONS_KILLED")?,
        deaths: number("NUM_DEATHS")?,
        assists: number("ASSISTS")?,
        gold: number("GOLD_EARNED")?,
        cs: number("MINIONS_KILLED")?
            .checked_add(number("NEUTRAL_MINIONS_KILLED")?)
            .ok_or("cs")?,
        damage_to_champions: number("TOTAL_DAMAGE_DEALT_TO_CHAMPIONS")?,
        vision: number("VISION_SCORE")?,
        items: [
            number("ITEM0")?,
            number("ITEM1")?,
            number("ITEM2")?,
            number("ITEM3")?,
            number("ITEM4")?,
            number("ITEM5")?,
            number("ITEM6")?,
        ],
        objectives: Objectives {
            barons: optional("BARON_KILLS")?,
            dragons: optional("DRAGON_KILLS")?,
            elders: optional("ELDER_DRAGON_KILLS")?,
            heralds: optional("RIFT_HERALD_KILLS")?,
            grubs: optional("HORDE_KILLS")?,
            turrets: optional("TURRETS_KILLED")?,
            inhibitors: optional("BARRACKS_KILLED")?,
            nexus: optional("HQ_KILLED")?,
            stolen: optional("OBJECTIVES_STOLEN")?,
        },
        metadata: "ok",
        transport: "notChecked",
        events: "unsupported",
    })
}

#[derive(Default, Serialize)]
struct Totals {
    games: u64,
    wins: u64,
    losses: u64,
    kills: u64,
    deaths: u64,
    assists: u64,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Batch {
    schema_version: u8,
    rows: Vec<Row>,
    totals: Totals,
}

fn batch(inputs: &[Input], player: (&str, &str)) -> Result<Vec<u8>> {
    let mut totals = Totals::default();
    let mut rows = Vec::new();
    for input in inputs {
        let r = row(input, player)?;
        // Entry cap bounds games, wins and losses.
        totals.games += 1;
        if r.result == "Win" {
            totals.wins += 1;
        } else {
            totals.losses += 1;
        }
        totals.kills = totals.kills.checked_add(r.kills).ok_or("total")?;
        totals.deaths = totals.deaths.checked_add(r.deaths).ok_or("total")?;
        totals.assists = totals.assists.checked_add(r.assists).ok_or("total")?;
        rows.push(r);
    }
    serde_json::to_vec(&Batch {
        schema_version: 1,
        rows,
        totals,
    })
    .map_err(|_| "serialize")
}

fn directory(path: &Path) -> Result<Vec<Input>> {
    let mut files: Vec<PathBuf> = Vec::new();
    for (i, entry) in fs::read_dir(path).map_err(|_| "directory")?.enumerate() {
        if i >= 1024 {
            return Err("directory limit");
        }
        let entry = entry.map_err(|_| "entry")?;
        let file = entry.path();
        if file
            .extension()
            .is_some_and(|ext| ext.eq_ignore_ascii_case("rofl"))
        {
            if !entry.file_type().map_err(|_| "entry")?.is_file() || files.len() >= 64 {
                return Err("file limit");
            }
            files.push(file);
        }
    }
    if files.is_empty() {
        return Err("empty");
    }
    files.sort();
    files.iter().map(|f| load(f)).collect()
}

fn run() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let [mode, path, flag, name, rest @ ..] = args.as_slice() else {
        return Err("usage");
    };
    if flag != "--player" {
        return Err("usage");
    }
    let player = name
        .to_str()
        .and_then(|s| s.split_once('#'))
        .filter(|(a, b)| !a.is_empty() && !b.is_empty() && !b.contains('#'))
        .ok_or("player")?;
    let path = Path::new(path);
    let mut out = match mode.to_str() {
        Some("summary") if rest.is_empty() => {
            serde_json::to_vec(&row(&load(path)?, player)?).map_err(|_| "serialize")?
        }
        Some("batch" | "normalize") if matches!(rest, [f,v] if f=="--format" && v=="json") => {
            let inputs = directory(path)?;
            let start = Instant::now();
            let bytes = batch(&inputs, player)?;
            let elapsed = start.elapsed();
            if mode == "normalize" {
                eprintln!("{}", elapsed.as_nanos());
            }
            bytes
        }
        _ => return Err("usage"),
    };
    out.push(b'\n');
    std::io::stdout().write_all(&out).map_err(|_| "output")
}

fn main() {
    if let Err(stage) = run() {
        eprintln!("benchmark failed at {stage}");
        std::process::exit(1);
    }
}
