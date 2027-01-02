"""Puts champion and spell names of a Data Dragon list into viewer/replay/kits.blood.

    python scripts/spell-names.py championFull.json

The list is public: https://ddragon.leagueoflegends.com/cdn/16.24.1/data/en_US/championFull.json
"""
import json
import pathlib
import re
import sys

listed = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
target = pathlib.Path(__file__).parent.parent / "viewer" / "replay" / "kits.blood"
rows = []
for key, champion in sorted(listed["data"].items(), key=lambda c: c[0].lower()):
    texts = [key.lower(), champion["name"], champion["passive"]["name"], *(s["name"] for s in champion["spells"])]
    # Some spells have two forms, such as Javelin Toss / Takedown. The first is enough beside the key.
    texts = [re.split(r" [|/] ", " ".join(t.split()))[0] for t in texts]
    for text in texts:
        if not text.isprintable() or any(c in text for c in '"$\\'):
            sys.exit(f"cannot be written as text: {text!r}")
    scripts = [s["id"] for s in champion["spells"]]
    if len(texts) != 7 or any(not s.isidentifier() for s in scripts):
        sys.exit(f"{key} does not have four spells")
    rows.append('    Kit { id: "%s", name: "%s", passive: "%s", q: "%s", w: "%s", e: "%s", r: "%s", scripts: "%s" },\n' % (*texts, " ".join(scripts)))
table = f"priv const KITS: [Kit; {len(rows)}] = [\n" + "".join(rows) + "]\n"
code = target.read_text(encoding="utf-8")
code, tables = re.subn(r"priv const KITS: .*?\n\]\n", lambda _: table, code, flags=re.S)
code, versions = re.subn(r"list for \S+\. Made", f"list for {listed['version']}. Made", code)
if tables != 1 or versions != 1:
    sys.exit("viewer/replay/kits.blood has another shape")
target.write_text(code, encoding="utf-8", newline="\n")
print(f"{len(rows)} champions of {listed['version']}")
