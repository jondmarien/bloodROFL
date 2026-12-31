//! Untimed cross-check of the stock whole-file parser. Never walks chunks.
use rofl_x::Replay;
use serde_json::Value;
use std::fs;
use std::path::PathBuf;

#[test]
#[ignore = "requires the private seven-file corpus"]
fn upstream_metadata() {
    let dir = PathBuf::from(std::env::var_os("ROFL_X_SAMPLES_DIR").expect("fixture directory"));
    let manifest: Value =
        serde_json::from_slice(&fs::read(dir.join("before.private.json")).expect("manifest"))
            .expect("private JSON");
    let files = manifest["files"].as_array().expect("files");
    assert_eq!(files.len(), 7);
    for f in files {
        let path = dir.join(f["filename"].as_str().expect("name"));
        assert!(fs::symlink_metadata(&path).expect("stat").is_file());
        assert!(fs::metadata(&path).expect("stat").len() <= 256 << 20);
        let data = fs::read(path).expect("fixture");
        let replay = Replay::parse(&data).unwrap_or_else(|_| panic!("upstream parse failed"));
        assert!(replay.header.version == f["version"]);
        assert!(replay.metadata.game_length_ms == f["row"]["durationMs"]);
        assert_eq!(
            replay.chunks_end + 256 + f["metadataBytes"].as_u64().unwrap() as usize + 4,
            data.len()
        );
        let stats: Value = serde_json::from_str(&replay.metadata.stats_json_raw).expect("stats");
        let mut hits = stats
            .as_array()
            .unwrap()
            .iter()
            .enumerate()
            .filter(|(_, p)| {
                format!(
                    "{}#{}",
                    p["RIOT_ID_GAME_NAME"].as_str().unwrap_or_default(),
                    p["RIOT_ID_TAG_LINE"].as_str().unwrap_or_default()
                ) == manifest["player"]
            });
        let (index, _) = hits.next().expect("missing");
        assert!(hits.next().is_none());
        let player = &replay.metadata.players[index];
        assert!(player.skin == f["row"]["champion"]);
        assert!(player.win == (f["row"]["result"] == "Win"));
    }
}
