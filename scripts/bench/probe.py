"""Run unchanged upstream commands with no inherited output or private diagnostics."""
import json
import os
from pathlib import Path
import subprocess
import sys

LIMIT = 3


def probe(command, env):
    try:
        rc = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            stdin=subprocess.DEVNULL, env=env, timeout=LIMIT).returncode
    except subprocess.TimeoutExpired:
        return "timeout"
    return f"exit {rc}"


def main(exe, smoke, directory, report):
    env = dict(os.environ, RAYON_NUM_THREADS="1", RUST_TEST_THREADS="1")
    files = sorted(directory.glob("*.rofl"))
    if len(files) != 7 or any(not f.is_file() or f.is_symlink() for f in files):
        raise SystemExit("Unexpected corpus")
    results = {}
    for cmd in ("inspect", "summary"):
        results[cmd] = [probe([exe, cmd, "--replay", f], env) for f in files]
    env["ROFL_X_SAMPLES_DIR"] = str(directory)
    results["transport_smoke"] = probe([smoke, "--exact", "walks_every_replay_cleanly"], env)
    with report.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(dict(timeoutSeconds=LIMIT, results=results), out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
