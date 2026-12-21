#!/usr/bin/env python3
"""Install or remove the reviewed Poochon Skill in one existing Git project."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

FILES = ("SKILL.md", "room.py", "session.py", "display.py", "check.py", "obligations.py")

def no_links(path: Path) -> None:
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError(f"Symlink is not allowed: {part}")

def project_root(value: str) -> Path:
    project = Path(os.path.abspath(value))
    no_links(project)
    if not project.is_dir():
        raise ValueError("Project must be an existing directory")
    result = subprocess.run(["git", "-C", str(project), "rev-parse", "--show-toplevel"],
                            capture_output=True, text=True, check=False)
    if result.returncode or Path(result.stdout.strip()).resolve() != project.resolve():
        raise ValueError("Pass the root of an existing Git project")
    return project

def source_files() -> dict[str, bytes]:
    source = Path(__file__).resolve().parent / "poochon"
    no_links(source)
    files = {}
    for name in FILES:
        path = source / name
        no_links(path)
        if not path.is_file() or path.stat().st_size > 2_000_000:
            raise ValueError(f"Missing or oversized public entry: {name}")
        files[name] = path.read_bytes()
    return files

def matching(target: Path, files: dict[str, bytes]) -> bool:
    no_links(target)
    if not target.is_dir():
        return False
    entries = list(target.iterdir())
    return {p.name for p in entries} == set(files) and all(
        not p.is_symlink() and p.is_file() and p.read_bytes() == files[p.name] for p in entries)

def check_duplicate(target: Path) -> None:
    home = Path.home()
    for candidate in (home / ".agents/skills/poochon", home / ".codex/skills/poochon"):
        if candidate == target:
            continue
        no_links(candidate)
        if candidate.exists():
            raise ValueError(f"Another global poochon Skill exists: {candidate}")

def install(project: Path, *, user: bool = False, remove: bool = False) -> str:
    checkout = Path(__file__).resolve().parent
    if not user and (project == checkout or project in checkout.parents or checkout in project.parents):
        raise ValueError("Install into a separate project")
    files = source_files()
    target = project / ".agents" / "skills" / "poochon"
    for directory in (target.parent.parent, target.parent, target):
        no_links(directory)
        if (directory.exists() or directory.is_symlink()) and not directory.is_dir():
            raise ValueError(f"Installation path conflicts with a file: {directory}")
    if not remove:
        check_duplicate(target)
    if target.exists():
        if not matching(target, files):
            raise ValueError("Existing poochon Skill differs; refusing to change it")
        if not remove:
            return "Already installed; existing files preserved"
        for name in FILES:
            (target / name).unlink()
        target.rmdir()
        return f"Removed matching Skill at {target}; evidence and other files preserved"
    if remove:
        return "No matching project Skill to remove"
    created = []
    stage = None
    try:
        for directory in (target.parent.parent, target.parent):
            if not directory.exists():
                directory.mkdir(mode=0o700)
                created.append(directory)
        stage = Path(tempfile.mkdtemp(prefix=".poochon-stage-", dir=target.parent))
        for name, data in files.items():
            fd = os.open(stage / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                         getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "wb") as output:
                output.write(data)
        if target.exists() or target.is_symlink():
            raise ValueError("Installation path appeared during staging")
        os.rename(stage, target)
        stage = None
        return f"Installed {len(files)} public Skill files at {target}. Skill discovery still needs host confirmation."
    except Exception:
        if stage is not None:
            shutil.rmtree(stage)
        for directory in reversed(created):
            directory.rmdir()
        raise

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--user", action="store_true", help="Legacy user-wide installation")
    mode.add_argument("--project", help="Root of an existing Git project")
    parser.add_argument("--remove", action="store_true", help="Remove only an exact matching installation")
    args = parser.parse_args()
    try:
        project = Path.home() if args.user else project_root(args.project)
        print(install(project, user=args.user, remove=args.remove))
        if not args.remove:
            print("Project Skill files may appear as untracked Git files. No business code was changed. Check the Skill list in this project; if missing, refresh or restart Codex. Use $poochon after discovery.")
        return 0
    except (OSError, ValueError) as error:
        print(f"Install refused: {error}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
