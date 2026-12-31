"""Build private goldens without using Rust or consulting benchmark outputs."""
import hashlib
import json
import re
import sys
from pathlib import Path


def require(condition):
    if not condition:
        raise ValueError("private oracle or fixture mismatch")


def expected(file, player, golden):
    require(file.is_file() and not file.is_symlink() and file.stat().st_size <= 256 << 20)
    require(re.fullmatch(r"[A-Z0-9]+-[0-9]+", file.stem))
    data = file.read_bytes()
    require(data[:6] == b"RIOT\x02\x00")
    version = data[15:15 + data[14]].decode("ascii")
    require(version == "16.24.846.9498")
    length = int.from_bytes(data[-4:], "little")
    require(0 < length <= 4 << 20 and len(data) >= length + 260 + 15 + data[14])
    outer = json.loads(data[-4-length:-4].decode("utf-8"))
    p, = [p for p in json.loads(outer["statsJson"])
          if (p.get("RIOT_ID_GAME_NAME"), p.get("RIOT_ID_TAG_LINE")) == tuple(player.split("#"))]
    champion, result, k, d, a = golden
    require([p["SKIN"], {"Win": "Win", "Fail": "Loss"}[p["WIN"]],
             int(p["CHAMPIONS_KILLED"]), int(p["NUM_DEATHS"]), int(p["ASSISTS"])] == golden)
    objectives = dict(barons="BARON_KILLS", dragons="DRAGON_KILLS", elders="ELDER_DRAGON_KILLS",
                      heralds="RIFT_HERALD_KILLS", grubs="HORDE_KILLS", turrets="TURRETS_KILLED",
                      inhibitors="BARRACKS_KILLED", nexus="HQ_KILLED", stolen="OBJECTIVES_STOLEN")
    row = dict(schemaVersion=1, matchId=file.stem, version=version, durationMs=outer["gameLength"],
               champion=champion, role=p["TEAM_POSITION"], team=int(p["TEAM"]), result=result,
               kills=k, deaths=d, assists=a, gold=int(p["GOLD_EARNED"]),
               cs=int(p["MINIONS_KILLED"]) + int(p["NEUTRAL_MINIONS_KILLED"]),
               damageToChampions=int(p["TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"]),
               vision=int(p["VISION_SCORE"]), items=[int(p[f"ITEM{i}"]) for i in range(7)],
               objectives={key: int(p[v]) if v in p else None for key, v in objectives.items()},
               metadata="ok", transport="notChecked", events="unsupported")
    return dict(filename=file.name, sha256=hashlib.sha256(data).hexdigest(), size=len(data),
                version=version, metadataBytes=length, readBytes=19 + data[14] + length, row=row)


def prepare(directory, source):
    oracle = json.loads(source.read_text(encoding="utf-8-sig"))
    paths = sorted(directory.glob("*.rofl"))
    require(len(paths) == 7 and {f.stem for f in paths} == set(oracle["games"]))
    files = [expected(f, oracle["player"], oracle["games"][f.stem]) for f in paths]
    require(len({f["sha256"] for f in files}) == 7)
    rows = [f["row"] for f in files]
    totals = dict(games=len(rows), wins=sum(r["result"] == "Win" for r in rows),
                  losses=sum(r["result"] == "Loss" for r in rows),
                  **{key: sum(r[key] for r in rows) for key in ("kills", "deaths", "assists")})
    require(totals == oracle["totals"] == dict(games=7, wins=1, losses=6, kills=35, deaths=41, assists=37))
    return dict(player=oracle["player"], files=files, totals=totals)


if __name__ == "__main__":
    try:
        directory, source = map(Path, sys.argv[1:])
        manifest = prepare(directory, source)
        with (directory / "before.private.json").open("x", encoding="utf-8") as output:
            json.dump(manifest, output, ensure_ascii=False, indent=2)
    except Exception as exc:
        sys.exit(f"Preparation failed ({type(exc).__name__})")
    print("Verified 7 distinct files and aggregate oracle")
