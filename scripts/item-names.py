"""Puts the item names of a Data Dragon list into viewer/items.blood.

    python scripts/item-names.py item.json

The list is public: https://ddragon.leagueoflegends.com/cdn/16.24.1/data/en_US/item.json
"""
import json
import pathlib
import re
import sys

listed = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
target = pathlib.Path(__file__).parent.parent / "viewer" / "items.blood"
# Some names hold markup, and a few items have no name.
names = {int(k): " ".join(re.sub(r"<[^>]*>", " ", v["name"]).split()) for k, v in listed["data"].items()}
rows = [(k, n) for k, n in sorted(names.items()) if n]
for _, name in rows:
    if not name.isprintable() or any(c in name for c in '"$\\'):
        sys.exit(f"cannot be written as text: {name!r}")
table = f"priv const ITEMS: [Item; {len(rows)}] = [\n" + "".join(f'    Item {{ id: {k}, name: "{n}" }},\n' for k, n in rows) + "]\n"
code = target.read_text(encoding="utf-8")
code, tables = re.subn(r"priv const ITEMS: .*?\n\]\n", lambda _: table, code, flags=re.S)
code, versions = re.subn(r"list for \S+\. Made", f"list for {listed['version']}. Made", code)
if tables != 1 or versions != 1:
    sys.exit("viewer/items.blood has another shape")
target.write_text(code, encoding="utf-8", newline="\n")
print(f"{len(rows)} items of {listed['version']}")