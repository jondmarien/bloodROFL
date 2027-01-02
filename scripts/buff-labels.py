"""Puts the labels of buffs into viewer/replay/labels.blood.

    python scripts/buff-labels.py

The list is docs/research/16.24-buff-labels.json. How it was made and tested: docs/research/16.24-buffs.md
"""
import json
import pathlib
import re
import sys

root = pathlib.Path(__file__).parent.parent
RANK = {"crowd control": 0, "objective": 1, "summoner spell": 2, "champion ability": 3, "rune": 4, "item": 5}
# They last a moment or hold a number that is no count.
LEFT_OUT = re.compile(r"Smite damage|Baron's target|Recall$")
rows = []
for x in json.loads((root / "docs/research/16.24-buff-labels.json").read_text(encoding="utf-8")):
    text = x["label"]
    if LEFT_OUT.match(text):
        continue
    # The number of stacks stands beside it.
    text = re.sub(r":? stacks$", "", text).replace(" (grubs taken)", "").replace(" (three grubs)", "").split(" / ")[0] + (":" + text.split(":", 1)[1] if " / " in text and ":" in text else "")
    if not text.isprintable() or any(c in text for c in '"$\\'):
        sys.exit(f"cannot be written as text: {text!r}")
    waits = "cooldown" in text or "recharging" in text
    rows.append((int(x["hash"], 16), 6 if waits else RANK[x["group"]], text))
rows.sort()
target = root / "viewer/replay/labels.blood"
target.write_text("""namespace replay

// Made by scripts/buff-labels.py from docs/research/16.24-buff-labels.json. `name` is the hash of the script, and a
// low `rank` goes first: crowd control, objectives, summoner spells, champions, runes, items, and what has to wait.
pub struct Label {
    name: u32
    rank: u64
    text: str
}

pub const LABELS: [Label; %d] = [
%s]
""" % (len(rows), "".join(f'    Label {{ name: 0x{h:x}, rank: {r}, text: "{t}" }},\n' for h, r, t in rows)), encoding="utf-8", newline="\n")
print(f"{len(rows)} labels")
