# TIMESTAMP START 2026-12-24T16:00:33-05:00 | REVISION R000097
"""Validate local plugin layout without installing or contacting any service."""
import argparse,json,re,sys
from pathlib import Path
ALLOWED={"$schema","name","version","description","author","homepage","repository","license","keywords","extensions"}
EXPECTED_PLUGIN_NAME='hermes-harness'
PLUGIN_SCHEMA="https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
NAME=re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
VERSION=re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?\Z")
def verify(root):
    root=Path(root)
    m=json.loads((root/"plugin.json").read_text(encoding="utf-8"))
    if not isinstance(m,dict) or set(m)-ALLOWED:raise ValueError("Unsupported manifest fields")
    if m.get("$schema")!=PLUGIN_SCHEMA or not NAME.fullmatch(m.get("name","")) or len(m["name"])>64 or m["name"]!=EXPECTED_PLUGIN_NAME:raise ValueError("Invalid plugin identity")
    if not VERSION.fullmatch(m.get("version","")) or not m.get("description"):raise ValueError("Version or description missing")
    skill=root/"skills"/m["name"]/"SKILL.md"
    if not skill.is_file():raise ValueError("Missing fixed-location skill")
    text=skill.read_text(encoding="utf-8")
    if not text.startswith("---\n") or not re.search(r"^name: "+re.escape(m["name"])+r"$",text.split("---\n",2)[1],re.M) or not re.search(r"^description: .+\S",text.split("---\n",2)[1],re.M):raise ValueError("Invalid skill frontmatter")
    docs=["README.md","MANUAL-INSTALL.md","WARNINGS.md","PROTOCOL.md","RELEASE-CHECKLIST.md"]
    for doc in docs:
        f=root/doc
        if not f.is_file():raise ValueError("Missing documentation: "+doc)
        for link in re.findall(r"\]\(([^)]+)\)",f.read_text(encoding="utf-8")):
            if "://" not in link and not link.startswith("#"):
                dest=(f.parent/link.split("#",1)[0]).resolve()
                if not dest.is_relative_to(root.resolve()) or not dest.exists():raise ValueError("Broken or escaping documentation link: "+link)
    for p in root.rglob("*"):
        if p.is_symlink():raise ValueError("Symlink not permitted in portable package")
    return {"plugin":m["name"],"layout":"verified","documentation_links":"verified","native_dispatch_enabled":False}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("root",nargs="?",default=str(Path(__file__).resolve().parent));a=p.parse_args()
    try:print(json.dumps(verify(a.root),indent=2))
    except (OSError,ValueError,TypeError,KeyError) as e:print(str(e),file=sys.stderr);return 1
    return 0
if __name__=="__main__":raise SystemExit(main())
# TIMESTAMP END 2026-12-24T16:00:33-05:00 | REVISION R000097
