#!/usr/bin/env python3
"""Build the Claude Code plugin from one exact commit.

Copies the shared runtime unchanged, adds the files from listing/, runs the
runtime's own bundle check and the official validator. It never pushes, publishes or edits the source.
"""
import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path

sys.dont_write_bytecode = True

RUNTIME = ["LICENSE", "hosts/claude", "poochon",
           ":(exclude)poochon/README.md"]  # describes the Codex install; listing/ has the Claude Code text
HERE = Path(__file__).resolve().parent

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--repo", required=True, type=Path)
p.add_argument("--commit", required=True, help="full 40 character commit")
p.add_argument("--version", required=True, help="for example 1.0.0")
p.add_argument("--out", required=True, type=Path, help="new folder")
p.add_argument("--effective-date", help="privacy policy date, for example 2027-01-15")
p.add_argument("--prerelease", action="store_true", help="state the known issues in the README and mark the build as an unreleased candidate")
p.add_argument("--release-manifest", type=Path,
               help="poochon-release.json of the same runtime, for the public release")
p.add_argument("--draft", action="store_true", help="allow [[PLACEHOLDERS]]")
a = p.parse_args()
if not re.fullmatch("[0-9a-f]{40}", a.commit):
    sys.exit("Use the full commit ID.")
if a.effective_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.effective_date):
    sys.exit("Use a date such as 2027-01-15.")
if a.prerelease == bool(a.release_manifest) and not a.draft:
    sys.exit("Use either --prerelease or --release-manifest.")
if a.out.exists():
    sys.exit("The output folder already exists.")

raw = subprocess.run(["git", "-C", str(a.repo), "archive", a.commit, *RUNTIME],
                     check=True, capture_output=True).stdout
a.out.mkdir(parents=True)
with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
    tar.extractall(a.out, filter="data")
overlay = HERE / "listing"
for source in sorted(x for x in overlay.rglob("*") if x.is_file()):
    target = a.out / source.relative_to(overlay)
    if target.exists():
        sys.exit(f"{target.relative_to(a.out)} would replace a runtime file.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
if a.effective_date:
    policy = a.out / "PRIVACY.md"
    policy.write_text(policy.read_text("utf-8").replace("[[EFFECTIVE_DATE]]", a.effective_date), "utf-8")
if a.prerelease:
    readme = a.out / "README.md"
    readme.write_text(readme.read_text("utf-8").replace(
        "## Requirements", (HERE / "prerelease.md").read_text("utf-8") + "\n## Requirements", 1), "utf-8")
manifest = a.out / ".claude-plugin/plugin.json"
doc = json.loads(manifest.read_text("utf-8"))
doc["version"] = a.version
doc["metadata"] = {"sourceCommit": a.commit}
manifest.write_text(json.dumps(doc, indent=2) + "\n", "utf-8")
# Doctor compares this catalog and the candidate record with the installed files.
catalog = dict(name="poochon", owner=dict(name=doc["author"]["name"]), description="Poochon for Claude Code",
               plugins=[dict(name="poochon", source="./", description=doc["description"])])
(a.out / ".claude-plugin/marketplace.json").write_text(json.dumps(catalog, indent=2) + "\n", "utf-8")
sys.path.insert(0, str((a.out / "poochon").resolve()))
import room  # the exact runtime copied above
if hasattr(room, "claude_plugin_snapshot"):
    payload, plugin = room.claude_plugin_snapshot(a.out)
    if a.prerelease:
        (a.out / room.CLAUDE_CANDIDATE).write_text(json.dumps(dict(
            v=1, version=room.BUILD, tag=room.BUILD, channel="candidate", protocol=1,
            payload=payload, claudePlugin=plugin), indent=2) + "\n", "utf-8")
    elif a.release_manifest:
        release = json.loads(a.release_manifest.read_text("utf-8"))
        if release["version"] != room.BUILD or release["payload"] != payload:
            sys.exit("The release manifest does not describe this runtime.")
        # Doctor checks this copy offline. The published release stays as it is.
        (a.out / room.CLAUDE_BUNDLED).write_text(
            json.dumps(dict(release, claudePlugin=plugin), indent=2, sort_keys=True) + "\n", "utf-8")
    status = room.doctor_claude_plugin()["status"]
    print("Doctor will report:", status)
    if a.release_manifest and status != "BUNDLED_RELEASE":
        sys.exit("The runtime does not accept this release bundle.")

files = [x for x in a.out.rglob("*") if x.is_file()]
open_fields = sorted({m for x in files if x.suffix == ".md"
                      for m in re.findall(r"\[\[[A-Z_]+\]\]", x.read_text("utf-8"))})
if open_fields:
    print("Fill in before submission:", ", ".join(open_fields))
large = [str(x.relative_to(a.out)) for x in files if x.suffix != ".png" and x.stat().st_size > 256 * 1024]
if large:
    print("Over 256 KiB, will be held for a reviewer:", ", ".join(large))
check = subprocess.run(["claude", "plugin", "validate", str(a.out), "--profile", "directory", "--strict"])
sums = "".join(f"{hashlib.sha256(x.read_bytes()).hexdigest()}  {x.relative_to(a.out).as_posix()}\n" for x in sorted(files))
a.out.with_name(a.out.name + ".SHA256SUMS").write_text(sums, "utf-8")
print(f"{len(files)} files from {a.commit}, package sha256 {hashlib.sha256(sums.encode()).hexdigest()}")
sys.exit(1 if check.returncode or (open_fields and not a.draft) else 0)
