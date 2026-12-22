#!/usr/bin/env python3
"""Install, upgrade or remove the verified Poochon Skill."""
import argparse
from contextlib import suppress
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

FILES = ("SKILL.md", "ASSURANCE.md", "room.py", "session.py", "display.py", "check.py", "obligations.py")
VERSION = "r2.3-preview.3.3-p04.3"
RECEIPT = ".poochon-install.json"
MAX_FILE_BYTES = 2_000_000

# Five Skill files from the Preview 3.2 client archive, SHA-256
# d8606ed4137eacd967290677c9b1c9febc174859410e91cd1eb8eaa1079acf9a.
PREVIEW_32 = {
    "SKILL.md": "85a04aa02a2c5ebf6937452ae5e2b140b66d46a9d83aa4505d9e0aa04a73de41",
    "room.py": "3cfc3b9a1bc7b7dede6310f57982774eb6402ac319f89c9a4566b775a974a31d",
    "session.py": "6de452ccf031ad5be6382adf8b387d663b7de113b81410f02fcfae24d2b1a093",
    "display.py": "beb666b17cfe4ad5ec2d683682582f0854f9bb0c528aaf7131c448d39b45179e",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
}

# Exact integrated Preview 3.3 candidate 39ec7bb8, including its install receipt.
PREVIEW_33 = {
    "SKILL.md": "937a88174b542abe6c3f899d95244ad9f7b41e8f97295332684e1fd4f00178a2",
    "room.py": "ebaf0c2ac388a8ee70901851f4855ca82a7f1894d6b8f346b4ea04db12deb03c",
    "session.py": "fe966ef69a44458846312a5d61da9ea218a6b206e2b0edf5062ec2556962a4e4",
    "display.py": "81d04a4c7c51a53661f0b949f88ce784be47b9432706add24214958c1af93606",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
    "obligations.py": "091c214606746847481972f4c2b3a45dbc072c1a54e946647a2001faf3bbdf55",
    RECEIPT: "cdc8c150fced4f0c0b460fe1b1e2cb14ef867390d26e58bd794dfb1234d099b4",
}

# Exact P04.1 review kit 810e14d7, including its installation receipt.
PREVIEW_P04_1 = {
    "SKILL.md": "a3a592efca98ea690b5b9260bfebc12d5851554efdadf5ece37ff4cdf8d80ab8",
    "ASSURANCE.md": "83ec24e18cf869385882547499baca3142f77e298e4d42eef49ff310d9068f14",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
    "display.py": "bf1b0291d63bdfa1e4c52dd89263b198386f609e49b0dbf947295d2d3dedf2bb",
    "obligations.py": "ac37ec33a5ba4df2216554318e8ffccb258f974d8ca7fd389e2e2a0be15a9409",
    "room.py": "bd8bd3909bc888db7f73bc2f3c810d5705e6bab7f1c78ea68f39110a8ff90249",
    "session.py": "fa96c3137a894ae3a55a9b0671eefd8e10ebd090a0e9f5d720224be28e96fb52",
    RECEIPT: "57ffc05346a14bb69f2d2c33e1122eaeda5b468800b61d63313e9f050ee732ae",
}

# Exact P04.2 review kit 8c25c81b, including its installation receipt.
PREVIEW_P04_2 = {
    "SKILL.md": "a3a592efca98ea690b5b9260bfebc12d5851554efdadf5ece37ff4cdf8d80ab8",
    "ASSURANCE.md": "7eedea42c11e22ff2796e3273cb73dea576c053642bef4181cd60c4f2d99e415",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
    "display.py": "20f9d2ddee72ca45b27c3d03e9a5df5c9abb8913a60e3974da5e87ac9504cbfa",
    "obligations.py": "261e76890b66ea8a7e2c8fb55c76c764151a9a8de51e33d957ef62928fe2da4b",
    "room.py": "f88862da7547a7a3b970b98c72288a31e9e4407300089efb97d06e98fce93867",
    "session.py": "e2a0254c62e6f00ccdaaa99c9b2a43a4eb825dccf76ba29e90de152a834a8a85",
    RECEIPT: "ef4095f2c154bfbf4c46e919874a88878c1bfd9c58b2863463f2444ac5ce145d",
}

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
        if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"Missing or oversized public entry: {name}")
        files[name] = path.read_bytes()
    return files

def content_hashes(files: dict[str, bytes]) -> dict[str, str]:
    return {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}

def matching(target: Path, hashes: dict[str, str]) -> bool:
    no_links(target)
    if not target.is_dir():
        return False
    entries = list(target.iterdir())
    return {p.name for p in entries} == set(hashes) and all(
        not p.is_symlink() and p.is_file() and p.stat().st_size <= MAX_FILE_BYTES
        and hashlib.sha256(p.read_bytes()).hexdigest() == hashes[p.name] for p in entries)

def exchange_directories(stage: Path, target: Path) -> None:
    if sys.platform != "darwin":
        raise ValueError("Atomic upgrade requires a macOS filesystem that supports directory exchange")
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    rename_swap = 0x00000002
    if rename(os.fsencode(stage), os.fsencode(target), rename_swap) != 0:
        error = ctypes.get_errno()
        raise OSError(error, f"Atomic upgrade could not exchange the Skill directories: {os.strerror(error)}")

def check_duplicate(target: Path) -> None:
    home = Path.home()
    for candidate in (home / ".agents/skills/poochon", home / ".codex/skills/poochon"):
        if candidate == target:
            continue
        no_links(candidate)
        if candidate.exists():
            raise ValueError(f"Another global poochon Skill exists: {candidate}")

def write_staged_skill(stage: Path, files: dict[str, bytes]) -> None:
    for name, data in files.items():
        fd = os.open(stage / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                     getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "wb") as output:
            output.write(data)

def apply_installation(target: Path, files: dict[str, bytes], *, remove: bool, upgrade: bool) -> str:
    previous = None
    if not remove:
        check_duplicate(target)
    if target.exists():
        if matching(target, content_hashes(files)):
            if not remove:
                return "Already installed; existing files preserved"
            for name in files:
                (target / name).unlink()
            target.rmdir()
            return f"Removed matching Skill at {target}; evidence and other files preserved"
        if upgrade:
            previous = next(((label, hashes) for label, hashes in (
                ("Preview 3.2", PREVIEW_32), ("Preview 3.3 candidate", PREVIEW_33),
                ("Preview 3.3 P04.1 candidate", PREVIEW_P04_1), ("Preview 3.3 P04.2 candidate", PREVIEW_P04_2)
            ) if matching(target, hashes)), None)
        if previous is None:
            raise ValueError("Existing poochon Skill differs; refusing to change it")
    elif remove:
        return "No matching Skill to remove"
    elif upgrade:
        raise ValueError("No matching earlier Skill to upgrade; omit --upgrade for a fresh install")

    stage = Path(tempfile.mkdtemp(prefix=".poochon-stage-", dir=target.parent))
    preserve_stage = False
    try:
        write_staged_skill(stage, files)
        if previous is not None:
            label, hashes = previous
            if not matching(target, hashes):
                raise ValueError(f"Existing {label} Skill changed during staging")
            exchange_directories(stage, target)
            preserve_stage = True
            if not matching(stage, hashes):
                try:
                    exchange_directories(stage, target)
                except OSError as error:
                    raise ValueError(f"Concurrent change; original Skill preserved at {stage}") from error
                preserve_stage = False
                raise ValueError(f"Existing {label} Skill changed during upgrade and was restored")
            preserve_stage = False
            return f"Upgraded matching {label} Skill at {target}. Skill discovery still needs host confirmation."
        if target.exists() or target.is_symlink():
            raise ValueError("Installation path appeared during staging")
        os.rename(stage, target)
        return f"Installed {len(FILES)} public Skill files at {target}. Skill discovery still needs host confirmation."
    finally:
        if not preserve_stage and stage.is_dir():
            shutil.rmtree(stage)

def install(project: Path, *, user: bool = False, remove: bool = False, upgrade: bool = False) -> str:
    checkout = Path(__file__).resolve().parent
    if not user and (project == checkout or project in checkout.parents or checkout in project.parents):
        raise ValueError("Install into a separate project")
    files = source_files()
    receipt = {"v": 1, "version": VERSION, "files": content_hashes(files)}
    files[RECEIPT] = (json.dumps(receipt, sort_keys=True) + "\n").encode("utf-8")
    target = project / ".agents" / "skills" / "poochon"
    for directory in (target.parent.parent, target.parent, target):
        no_links(directory)
        if directory.exists() and not directory.is_dir():
            raise ValueError(f"Installation path conflicts with a file: {directory}")
    if (remove or upgrade) and not target.parent.is_dir():
        if remove:
            return "No matching Skill to remove"
        raise ValueError("No matching earlier Skill to upgrade; omit --upgrade for a fresh install")

    created = []
    try:
        for directory in (target.parent.parent, target.parent):
            try:
                directory.mkdir(mode=0o700)
            except FileExistsError:
                no_links(directory)
                if not directory.is_dir():
                    raise
            else:
                created.append(directory)
        fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            return apply_installation(target, files, remove=remove, upgrade=upgrade)
        finally:
            os.close(fd)
    except Exception:
        for directory in reversed(created):
            with suppress(OSError):
                directory.rmdir()
        raise

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--user", action="store_true", help="Install for the current user")
    mode.add_argument("--project", help="Root of an existing Git project")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--remove", action="store_true", help="Remove only an exact matching installation")
    operation.add_argument("--upgrade", action="store_true", help="Upgrade an exact Preview 3.2 or supported Preview 3.3 installation")
    args = parser.parse_args()
    try:
        project = Path.home() if args.user else project_root(args.project)
        print(install(project, user=args.user, remove=args.remove, upgrade=args.upgrade))
        if not args.remove:
            print("Project Skill files may appear as untracked Git files. Check the Skill list in Codex. If the Skill is missing, refresh or restart Codex. Select $poochon after discovery.")
        return 0
    except (OSError, ValueError) as error:
        print(f"Install refused: {error}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
