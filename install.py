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
import re
import shutil
import subprocess
import sys
import tempfile

FILES = ("SKILL.md", "ASSURANCE.md", "room.py", "session.py", "display.py", "check.py", "obligations.py")
VERSION = "r2.3-preview.3.3-p04.15"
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

# Earlier exact five-file Coverage Extension build, observed in a user installation.
COVERAGE_PREVIEW = {
    "SKILL.md": "eb764586e311833df95b54f763fc459256dd7b5eef30179b9313fcc6b5f7323f",
    "room.py": "0955e70f7110adac4482bc52c7d24b84f8ca18fe7f8a022e06b39846b033d6e5",
    "session.py": "945e4049476225b9848e9541e13824f6c118ed646d4276caa18ebfd909dc1ac0",
    "display.py": "f71cb1fee7fed4491c545c9d4bd47a1f6931620d5b796216a6bf77affe934967",
    "check.py": PREVIEW_32["check.py"],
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

PREVIEW_P04_3 = {
    **PREVIEW_P04_2,
    "display.py": "4ba7376cb5dc1160aa123dda1b8f1f59a247cf04e246df24199dcb5887e88a87",
    "room.py": "000e125fe1f7f1b7e52416fcf198cbf75b8c201dc4f58e6142e68e7ce9a01057",
    "session.py": "7bbb220305cf9dcf91fa684020adbb0f36bd16a97fade49eb81b285b7608a95f",
    RECEIPT: "af4cd029c6d48afaef6b4d8e2b97c59c9eadd6453bec9ab42041f023fe213d6b",
}

PREVIEW_P04_4 = {
    **PREVIEW_P04_3,
    "room.py": "f4f5e590976d94fd36d268b5e939d58832fcb5185004703a09176a2d3caabe6c",
    RECEIPT: "6616f3f714eb0a9d98e8192b09be2dc62cf5b7f585fb6d2e3e0ce9dca304941d",
}

PREVIEW_P04_5 = {
    **PREVIEW_P04_4,
    "SKILL.md": "cca109675dabba6c86d77729b2d238e4ac16f9fd1de26f6d1e41a13080f025e9",
    "ASSURANCE.md": "6bae02acbd600840cb66f6d7527a19960d780b09bfa22fa533298161127e210f",
    "room.py": "c5862faa00ec3289b876241f9ed8dc5dafbef27ec182fd6badb0d125e7747b5e",
    "session.py": "3b788111b8e33d975b5fd3d6980598902690b91502bffdbd614b0c4c59bb310e",
    "display.py": "237944595dd84775558a2c44c5febe2409e2e806f4544d31ac42a83e437b8cf4",
    RECEIPT: "45b3f4c9a38af58a1d605f9f21c2d633d9c35f9c86dd51467555851d9ba14f10",
}

# Exact P04.6 public payload from 67cd726, including its install receipt.
PREVIEW_P04_6 = {
    "SKILL.md": "f926da970fded801ca42930f5be639d9a595018de8ebc20b4a5aa8cee2ffaf22",
    "ASSURANCE.md": "2bff033847014bd4535db50260a4970617cd36c5f422ff799799ab411edd361d",
    "room.py": "b9c992ad7ee86ae6aceaf5327b1067001459a290310ab4c64beafd875358e43b",
    "session.py": "ba624d8f3d054612a4b37911baca5335e673e26c35bb5fd5fd732c6be55949de",
    "display.py": "6f4e36bfe94fb3a0744bfb9ea715b435a0a9597af2090b5d59b0d898aba466e8",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
    "obligations.py": "45909a6ecf07cbcd84e61ed4c7a842d9728ba6825a8d7a1a7e45c5cf54364e55",
    RECEIPT: "5323d3177c15c15091ab9b7d15b60adfea670102c90a28b5dcfce03394305baf",
}

# Exact previous stable release, including the receipt created by its installer.
PREVIEW_P04_7 = {
    "ASSURANCE.md": "91f000aa949809f67f4cef2b81a5cfea6daf7186ee2263612d5b6505391a28b8",
    "SKILL.md": "e0415a15f48875f4f360c197148ffa02b0a4f1722802635e22502c19132d16eb",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
    "display.py": "a24d6e326373af059334756fad13be84435d7905dbda930fb34ada67fad95f6e",
    "obligations.py": "3c60a857306c204fde60434d5cc6142c6f1a2f6acad4fddd72617f091d20e581",
    "room.py": "5de101562a2c5860bebe3f0740ec212103e6ada9df0ff286e38010fe93962b91",
    "session.py": "9f01537753b885f7128a368140c3e607e861dad050bda5a6fc68232ce72f2cd3",
    RECEIPT: "1ff8e377af3715754775e185664bdaf6ab393c2303bb795f388287de50ca4594",
}


PREVIEW_P04_8 = {
    "ASSURANCE.md": "1b494803f9cfb421cbfcad0489debb179cc384996f98e33ed7ce7cb6ddc07082",
    "SKILL.md": "096ed9aae7e98d8e44c965800a9ed9ec074b5024757f63c9215c3b0dacb57021",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
    "display.py": "72cbb1ac1dd0022dfe53f19b2d407c497a46e1ec68d378aacbeffa1714ae2a91",
    "obligations.py": "ba07afb413b36d261a1d820c97e3eb82ca573a70f74d55e6bce790736b946cfc",
    "room.py": "a606fb4b04f50a4d84ec98614d466a9d730968d95befc4cc0ca10e7cd575befc",
    "session.py": "1eac921a183e15ae0fde1f68317bd020d1fc526731964258f7ad4ca7c564a1f9",
    RECEIPT: "ba87cdcfc171c4116ad4b0ec4276fc1c49e02c810769c20cb8e67712763edf5d",
}


# P04.9 stable, including the original installation receipt.
PREVIEW_P04_9 = {
    "ASSURANCE.md": "cb8940d7fa8c9389a498d351c9a5419aba402262f32e563d5df650e64569c246",
    "SKILL.md": "365fdfc4c71bd6bc7467af5bc53b58789ee30ce16dc7d58abbdd2bbf9b51df9a",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
    "display.py": "3929d2d0e333c020be8f5fd0270489ae3b2dc41f8afb122e1bb2fd55a670726a",
    "obligations.py": "21020dc8790e5f9c33a9772ce2f294cb529175e473ce2969b1fae20f6b725076",
    "room.py": "40824bb2ba3a91aff2d8e8ce3233d5ce963379060786364ec547c0242620abf2",
    "session.py": "4cb2aaeb7b83db0cd463da1ded50c34d33893c49e64fb6a3356d2eb765782776",
    RECEIPT: "111d3095a2b75e5a05491053cfac2ac09243c64a52a13e7b634e9e58a452fb89",
}


# P04.10 stable with the exact installed receipt.
PREVIEW_P04_10 = {
    ".poochon-install.json": "2c0c4dd8da435080a805df8443372b3c381944615d73656ed7e5eea77748c8a6",
    "ASSURANCE.md": "1b3c31ab1c60bbee41653c9264df90cd0d74137ab844b8cc8087416396192194",
    "SKILL.md": "3529e533695d0939628a703e4bfa0dae8b7000675224fe838add89b304ad09d2",
    "check.py": "d1b63a397ab4b7cc95c4696b4f68045ce7e01dfe62961ef040ba757642e0300c",
    "display.py": "9539998298ad5b3beb79a965e5916b31a703b88d577739f219a06954b81961bb",
    "obligations.py": "4b5717515b2ca84539ee733d6b78598cebfddcf3fe2423bb678fe3db97d50961",
    "room.py": "09df9d57dd7ffb2a71d56c2133748c985360f7b93fa6eccc06f57cd38e965730",
    "session.py": "5700e02d05b65de017b40ae0e6eea94ecf9855d036e41af19f58df0dac2ccb2a"
}


# P04.11 stable with the exact installed receipt.
PREVIEW_P04_11 = {
    ".poochon-install.json": "dd946695ce0be80d229f1e7bc89fc3a0eb0f8fb4c95e6d8f89b3024d78b9e872",
    "ASSURANCE.md": "325f873af70c6aee4a3f124abf88f3aadcd2ea3c75d71451b3710a085d09a3a0",
    "SKILL.md": "a9385d4e295bb5e16fd1fd4d60e4edecdfdcfd2b22ad293e348a56ae7c72b8f6",
    "check.py": "40696eca800885df27e1b1ba027b9e15cc593e78e0e5e364f681a9edc43f5ab4",
    "display.py": "26441286d476fd92f3c45f2f242cb727b8dfa771e6061a01b8d8614a89e73ac2",
    "obligations.py": "cb92f9fc49ebd6fd8421f5eb6b63e4c3b6b05ff25b487149c0000e54a2a2f704",
    "room.py": "15a5e53f6728df4fe5d8a06760a8b2681e59587d3a536c271706f4e187ea8034",
    "session.py": "32dc45eed071b467de39cd6b30797aa5fadf9ab1b30021e014438e9322a208f2"
}


# The unpublished P04.12 candidate and its original receipt.
PREVIEW_P04_12 = {
    ".poochon-install.json": "68d2361a963b94cb02afb526737833e9c3020df96ad41717988d5fc1d6449161",
    "ASSURANCE.md": "82c476839d369fd101dd69fc51e8b2d22eda6a5ff4fde1b2a79aa3d20f85b86f",
    "SKILL.md": "207ffcdc2cec0d3ed0db689b8c5929afa49b5a5b928cff9d6ab51e100dc9f84d",
    "check.py": "40696eca800885df27e1b1ba027b9e15cc593e78e0e5e364f681a9edc43f5ab4",
    "display.py": "26441286d476fd92f3c45f2f242cb727b8dfa771e6061a01b8d8614a89e73ac2",
    "obligations.py": "54ae826e40fa03220fd56bd3a3fd85066296f204bd678261a29e12c678f941d1",
    "room.py": "1d92972e1345d2a6c00146ec5375f8ef70bab1118180d040b6b31d6d946a9589",
    "session.py": "fac19c21a6a2649c0899f1b9dae3e46a0734ae6fa15fc333ef83d4fb11e46ee2"
}


# P04.13 stable with the exact installed receipt.
PREVIEW_P04_13 = {
    ".poochon-install.json": "94b4ceecb30ddbfa694e2f7141f7105754ddd6fcc025696507e0e027e8dc4d4c",
    "ASSURANCE.md": "9a1715693d22d3ca07f105294b67e826c55373407292250d1eb5cefd77856823",
    "SKILL.md": "83de7003455370911e9b5e76e84d817e030996b644f1600be197f36a92dac9fb",
    "check.py": "40696eca800885df27e1b1ba027b9e15cc593e78e0e5e364f681a9edc43f5ab4",
    "display.py": "637b541d73a5384cf2f61cdd78b70539e21c43f3757ec3f25b53d6248c3e103d",
    "obligations.py": "37b35f5eef82cde2edc22fde9ac7643c9309fc02f12981fc51a2a79b767b2126",
    "room.py": "3e370006d7faea61b5ea7b1e1458fe073c40b4f1d36a29851e868dd6a512cad9",
    "session.py": "e4fe713bd46ef062709440760e1fe89eab590c6321a02c20fd96f307b3d347b3"
}


PREVIEW_P04_14 = {
    ".poochon-install.json": "9ea514945e27ad78555d28a3368af78dd79942f17363a32da2d412d723116933",
    "ASSURANCE.md": "5e9429814bd81b89debcefda1dcc4fb5567cfa40fbc0afac9f49ecd335a18e85",
    "SKILL.md": "ff77bfacca25da345aa3bd9a8d18368b024b639a1453256a638fea22beb758b2",
    "check.py": "40696eca800885df27e1b1ba027b9e15cc593e78e0e5e364f681a9edc43f5ab4",
    "display.py": "b756fe1f67e6877bb6c158d719bab081e6611bd2dcb861f5f8cdbca511f6f69f",
    "obligations.py": "b90800c5263923d113ff651180d78310dd769dc49784cc09e8147d984411c002",
    "room.py": "59a5cc649702ed89cc25771e8f0b4947e8729a5057b0e4a620f3b12bb3466aa2",
    "session.py": "3522d7a709ad992bfed8123b1c18956004e695edfe86a37c55df298ea1eac877"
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

def matching(target: Path, hashes: dict[str, str], *, preserve_python_cache: bool = False) -> bool:
    no_links(target)
    if not target.is_dir():
        return False
    entries = {p.name: p for p in target.iterdir()}
    if preserve_python_cache and "__pycache__" in entries:
        cache = entries.pop("__pycache__")
        if cache.is_symlink() or not cache.is_dir() or any(
            path.is_symlink() or not path.is_file()
            or not re.fullmatch(r"(?:check|display|room|session)\.cpython-\d+(?:\.opt-[12])?\.pyc", path.name)
            for path in cache.iterdir()
        ):
            return False
    return entries.keys() == hashes.keys() and all(
        not p.is_symlink() and p.is_file() and p.stat().st_size <= MAX_FILE_BYTES
        and hashlib.sha256(p.read_bytes()).hexdigest() == hashes[p.name] for p in entries.values())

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
    preserve_previous = False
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
                ("Preview 3.3 P04.1 candidate", PREVIEW_P04_1), ("Preview 3.3 P04.2 candidate", PREVIEW_P04_2),
                ("Preview 3.3 P04.3 candidate", PREVIEW_P04_3), ("Preview 3.3 P04.4 candidate", PREVIEW_P04_4),
                ("Preview 3.3 P04.5 candidate", PREVIEW_P04_5),
                ("Preview 3.3 P04.6 candidate", PREVIEW_P04_6),
                ("P04.7 stable", PREVIEW_P04_7),
                ("P04.8 stable", PREVIEW_P04_8),
                ("P04.9 stable", PREVIEW_P04_9), ("P04.10 stable", PREVIEW_P04_10),
                ("P04.11 stable", PREVIEW_P04_11),
                ("P04.12", PREVIEW_P04_12), ("P04.13 stable", PREVIEW_P04_13),
                ("P04.14 stable", PREVIEW_P04_14)
            ) if matching(target, hashes)), None)
            if previous is None and matching(target, COVERAGE_PREVIEW, preserve_python_cache=True):
                previous = "Coverage Extension preview f4060d7", COVERAGE_PREVIEW
                preserve_previous = True
        if previous is None:
            raise ValueError("Existing poochon Skill differs; refusing to change it")
    elif remove:
        return "No matching Skill to remove"
    elif upgrade:
        raise ValueError("No matching earlier Skill to upgrade; omit --upgrade for a fresh install")

    stage_parent = target.parent.parent if preserve_previous else target.parent
    stage_prefix = ".poochon-previous-" if preserve_previous else ".poochon-stage-"
    stage = Path(tempfile.mkdtemp(prefix=stage_prefix, dir=stage_parent))
    preserve_stage = False
    try:
        write_staged_skill(stage, files)
        if previous is not None:
            label, hashes = previous
            if not matching(target, hashes, preserve_python_cache=preserve_previous):
                raise ValueError(f"Existing {label} Skill changed during staging")
            exchange_directories(stage, target)
            preserve_stage = True
            if not matching(stage, hashes, preserve_python_cache=preserve_previous):
                try:
                    exchange_directories(stage, target)
                except OSError as error:
                    raise ValueError(f"Concurrent change; original Skill preserved at {stage}") from error
                preserve_stage = False
                raise ValueError(f"Existing {label} Skill changed during upgrade and was restored")
            preserve_stage = preserve_previous
            backup = f" Original installation preserved at {stage}." if preserve_previous else ""
            return (f"Upgraded matching {label} Skill at {target}.{backup} "
                    "Restart the coding host before using this Skill; existing running sessions remain pinned to their loaded client. "
                    "Skill discovery still needs host confirmation.")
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
