"""Read-only distribution check for a staged or published Poochon release.

Run from a checkout of the release source or a website-only successor.
No installer, downloaded code or app data is executed or submitted.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
REPO = "jinhui54/Poochon"
GITHUB = f"https://github.com/{REPO}/releases"
WEB = "https://poochon.lynxworks.ai/"
INSTALL = WEB + "install/"
DISCOVERY = WEB + "agent.json"
LATEST_MANIFEST = GITHUB + "/latest/download/poochon-release.json"
FILES = {"poochon-kit.zip", "poochon-install.py", "poochon-preview.zip",
         "poochon-release.json", "SHA256SUMS"}


def require(ok, message):
    if not ok:
        raise SystemExit(f"Distribution incomplete. {message}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_displayed_hashes(text, meta):
    """Check each visible label against the verified manifest, including missing or duplicate rows."""
    shown = re.findall(r'<p>([^<]+) SHA-256</p>\s*<code(?: [^>]*)?>([^<]+)</code>', text)
    expected = {"Complete kit": meta["sha256"], "Installer": meta["installerSha256"],
                "Archive": meta["archiveSha256"]}
    require(len(shown) == len(expected) and dict(shown) == expected,
            "The download page shows outdated or ambiguous file checksums.")


def fetch(url):
    return subprocess.check_output([
        "curl", "-q", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
        "--max-redirs", "3", "--max-time", "40", "--max-filesize", "4000000", url])


def check_installers(files, manifest):
    for name, key in (("poochon-kit.zip", "sha256"), ("poochon-install.py", "installerSha256"),
                      ("poochon-preview.zip", "archiveSha256")):
        require(sha(files[name]) == manifest[key], name)
    sums = files["SHA256SUMS"].decode().splitlines()
    require(len(sums) == 4 and set(sums) == {
        f"{sha(data)}  {name}" for name, data in files.items() if name != "SHA256SUMS"
    }, "Checksum inventory changed.")
    with zipfile.ZipFile(io.BytesIO(files["poochon-kit.zip"])) as kit:
        want = {"poochon-kit/" + name: files[name]
                for name in ("poochon-install.py", "poochon-preview.zip")}
        want["poochon-kit/START-HERE.html"] = (ROOT / "distribution" / "preview-3.3" / "START-HERE.html").read_bytes()
        require(sorted(kit.namelist()) == sorted(want), "Unexpected kit files.")
        for name, data in want.items():
            require(kit.read(name) == data, name)
    with zipfile.ZipFile(io.BytesIO(files["poochon-preview.zip"])) as archive:
        wanted = {"poochon/" + key for key in manifest["payload"]} | {"install.py", "LICENSE"}
        require(sorted(archive.namelist()) == sorted(wanted), "Unexpected client files.")
        for name in wanted:
            path = (ROOT / name).resolve()
            require(path.is_relative_to(ROOT) and path.is_file(), "Invalid source path.")
            data = archive.read(name)
            require(data == path.read_bytes(), f"Source mismatch in {name}")
            if name.startswith("poochon/"):
                require(sha(data) == manifest["payload"][name.split("/")[1]], name)


def check_discovery(manifest, live, *, offline=False):
    install = (SITE / "install/index.html").read_bytes()
    raw = (SITE / "agent.json").read_bytes()
    discovery = json.loads(raw)
    entry = discovery["distribution"]
    require(discovery["schemaVersion"] == 1 and entry["install"] == INSTALL
            and entry["releasePage"] == GITHUB + "/latest"
            and entry["releaseManifest"] == LATEST_MANIFEST, "Discovery entry points disagree.")
    if not offline:
        require(fetch(LATEST_MANIFEST) == manifest, "Rolling manifest differs from the exact release.")
    require(f'rel="canonical" href="{INSTALL}"'.encode() in install
            and b'href="../access.html#install"' in install
            and f'href="{LATEST_MANIFEST}"'.encode() in install, "Stable installation links disagree.")
    home = (SITE / "index.html").read_text()
    for button in ("head-access", "button button-primary"):
        require(f'<a class="{button}" href="./install/">' in home,
                "Primary installation buttons must use the stable entry.")
    for page in ("install/index.html", "index.html"):
        require('type="application/json" href="/agent.json"' in (SITE / page).read_text(),
                f"Discovery description is not linked from {page}.")
    for path in (ROOT / "README.md", ROOT / "INSTALL.md", SITE / "llms.txt", SITE / "sitemap.xml"):
        require(INSTALL in path.read_text(), f"Stable install URL is missing from {path.name}.")
    require(DISCOVERY in (SITE / "llms.txt").read_text(), "Discovery URL is missing from llms.txt.")
    if live:
        # The normal page check above covers the stable URL and matching prompt.
        require(fetch(DISCOVERY) == raw, "Public drift at discovery URL.")


def check_public_files(base):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT).decode().splitlines()

    files = git("ls-files")
    require(files == (ROOT / "public-assets.txt").read_text().splitlines(), "Review the public inventory.")
    # Reject local records and private material even when accidentally added to the inventory.
    forbidden = re.compile(r"(^|/)(?:\.env(?:\.|$)|\.poochon/|\.codex/|private(?:[-_.]|/)|credentials(?:\.|/))"
                           r"|\.private\.|\.(?:pem|key|p12|jsonl)$", re.I)
    sensitive = re.compile(rb"/(?:Users|home)/[a-z0-9_.-]+/|-----BEGIN [A-Z ]*PRIVATE KEY-----"
                           rb"|mission-[0-9a-f]{24}\b|(?:gh[pousr]_|sk-)[a-z0-9_-]{25,}", re.I)
    for name in files:
        path = ROOT / name
        require(not forbidden.search(name) and not path.is_symlink() and path.is_file()
                and path.resolve() == path, "Unexpected private or non-regular file.")
        if not name.endswith((".zip", ".png")):
            data = path.read_bytes()
            if name.startswith("tests/"):
                # Synthetic redaction examples used by the public regression suite.
                for marker in (b"/home/" + b"synthetic/", b"/Users/" + b"person/", b"mission-" + b"0123456789abcdef01234567"):
                    data = data.replace(marker, b"")
            require(not sensitive.search(data), "Review sensitive material in " + name)
    if base:
        require(re.fullmatch("[0-9a-f]{40}", base), "Use the full base commit ID.")
        previous = git("ls-tree", "-r", "--name-only", base, "--", "site")
        for name in previous:
            if (name.startswith(("site/preview-", "site/poochon-"))
                    and name.rsplit("/", 1)[-1] in FILES):
                require(name in files and (ROOT / name).read_bytes() ==
                        subprocess.check_output(["git", "show", base + ":" + name], cwd=ROOT),
                        "Previously published download changed: " + name)


def check_hosts(tag):
    for name, key in (("install.py", "VERSION"), ("poochon/room.py", "BUILD")):
        require(f'{key} = "{tag}"' in (ROOT / name).read_text(), "Client and release versions disagree.")
    skill = (ROOT / "poochon/SKILL.md").read_text()
    require(skill.startswith("---\nname: poochon\ndescription: ") and
            all(term in skill for term in ("$poochon", "/poochon:poochon", "ASSURANCE.md", "room.py")),
            "Check Skill discovery and reviewer guidance.")
    distribution = json.loads((SITE / "agent.json").read_bytes())["distribution"]
    require(distribution["skillPath"] == "poochon/SKILL.md", "Incorrect Skill location.")
    entry = distribution["claudeCode"]
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_bytes())
    require(market["name"] == "poochon" and len(market["plugins"]) == 1, "Check marketplace identity.")
    plugin = market["plugins"][0]
    source = plugin["source"]
    repo = f"https://github.com/{REPO}"
    require(plugin["name"] == "poochon" and source["source"] == "url" and source["url"] == repo + ".git"
            and source["ref"] == "claude-plugin" and re.fullmatch("[0-9a-f]{40}", source["sha"])
            and entry["pinnedCommit"] == source["sha"] and entry["remoteQI"] is False
            and entry["marketplace"] == repo + "/blob/main/.claude-plugin/marketplace.json"
            and entry["privacy"] == repo + "/blob/" + source["sha"] + "/PRIVACY.md",
            "Claude plugin distribution disagrees with the site.")
    page = (SITE / "claude-code.html").read_text()
    records = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    version = entry["version"]
    require(len(records) == 1 and json.loads(records[0])["softwareVersion"] == version
            and f"Free Alpha {version}</p>" in page and f"confirm Poochon {version}." in page
            and all(f'href="{entry[key]}"' in page for key in ("privacy", "marketplace"))
            and entry["install"] == WEB + "claude-code.html#install" and 'id="install"' in page
            and entry["installCommand"] == f"claude plugin install poochon --marketplace {REPO}"
            and f'<code>{entry["installCommand"]}</code>' in page
            and 'href="./claude-code.html#install"' in (SITE / "index.html").read_text(),
            "Claude installation links disagree.")


def published():
    latest = json.loads(fetch(f"https://api.github.com/repos/{REPO}/releases/latest"))
    tag = latest["tag_name"]
    require(latest["draft"] is False and latest["prerelease"] is False and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", tag), "No stable release.")
    assets = {a["name"]: a for a in latest["assets"]}
    require(set(assets) == FILES and len(latest["assets"]) == len(FILES), "Release inventory.")
    remote = {}
    for name in sorted(FILES):
        url = f"{GITHUB}/download/{tag}/{name}"
        require(assets[name]["browser_download_url"] == url, "Release origin.")
        remote[name] = fetch(url)
        require(assets[name]["digest"] == "sha256:" + sha(remote[name]), name)
    return tag, {key: asset["browser_download_url"] for key, asset in assets.items()}, remote


def main():
    args = argparse.ArgumentParser(description=__doc__)
    mode = args.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Also check the anonymous public site.")
    mode.add_argument("--offline", action="store_true", help="Check staged public files without network access.")
    args.add_argument("--base", help="Compare historical downloads with this full Git commit.")
    options = args.parse_args()
    if options.offline:
        check_public_files(options.base)
        folders = set(re.findall(r'href="\./([a-z0-9.-]+)/poochon-kit\.zip"', (SITE / "index.html").read_text()))
        require(len(folders) == 1 and not folders.intersection({".", ".."}), "Check the staged kit link.")
        location = SITE / folders.pop()
        remote = {name: (location / name).read_bytes() for name in FILES}
        tag = json.loads(remote["poochon-release.json"])["tag"]
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", tag), "Invalid staged tag.")
        urls = {name: f"{GITHUB}/download/{tag}/{name}" for name in FILES}
    else:
        require(not options.base, "--base requires --offline.")
        tag, urls, remote = published()
    check_hosts(tag)
    meta = json.loads(remote["poochon-release.json"])
    require(meta["version"] == meta["tag"] == tag and meta["channel"] == "stable"
            and meta["kit"] == "poochon-kit.zip" and meta["protocol"] == 1, "Manifest mismatch.")
    require(set(meta["payload"]) == {"ASSURANCE.md", "SKILL.md", "check.py", "display.py",
                                    "obligations.py", "room.py", "session.py"}, "Unexpected Skill inventory.")
    check_installers(remote, meta)
    home = (SITE / "index.html").read_text()
    records = re.findall(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)
    require(len(records) == 1, "Missing or ambiguous product metadata.")
    product = json.loads(records[0])
    require(product["softwareVersion"] == tag and product["downloadUrl"] ==
            urls["poochon-kit.zip"], "Stale product metadata.")
    links = re.findall(r'href="(\./[a-z0-9.-]+/poochon-kit\.zip)"', home)
    require(links and len(set(links)) == 1, "Ambiguous default download.")
    folder = links[0].split("/")[1]
    require(folder not in (".", ".."), "Invalid download directory.")
    archive = "preview-3.2/index.html"
    old = (SITE / archive).read_text()
    require("Preview 3.2 is the current public kit" not in old and "../#install" in old,
            "The previous release must point to the stable installation.")
    if options.live:
        require(fetch(WEB + archive.removesuffix("index.html")) == old.encode(), "Stale archive.")
    pages = ["index.html", "access.html", "install/index.html", "llms.txt", "sitemap.xml", folder + "/index.html"]
    prompts = set()
    for name in pages + [folder + "/" + n for n in sorted(FILES)]:
        data = (SITE / name).read_bytes()
        if name not in pages:
            require(data == remote[name.split("/")[-1]], f"Not the published asset at {name}")
        elif name == "sitemap.xml":
            require((WEB + folder + "/").encode() in data, "Install guide missing from sitemap.")
        else:
            text = data.decode()
            require(tag in text, f"Stale version in {name}")
            if name in ("index.html", "access.html", "install/index.html", "llms.txt"):
                require(folder + "/poochon-kit.zip" in text, f"Missing download in {name}")
            if name == "access.html":
                check_displayed_hashes(text, meta)
                version = 'const codexVersion = "%s";' % tag.rsplit("-", 1)[-1].upper()
                require(version in (SITE / "feedback.js").read_text(), "Stale version in feedback.js")
            if name.endswith(".html"):
                for href in re.findall(r'href="([^"]*poochon-kit\.zip)"', text):
                    require(urljoin(WEB + name, href) in (WEB + folder + "/poochon-kit.zip",
                            urls["poochon-kit.zip"]), f"Stale CTA in {name}")
                prompt = re.findall(r'<textarea [^>]*id="(?:agent-)?install-prompt"[^>]*>(.*?)</textarea>', text, re.S)
                require(len(prompt) == 1 and all(urls[key] in prompt[0]
                                               for key in ("poochon-kit.zip", "SHA256SUMS")), name)
                prompts.update(prompt)
        if options.live:
            url = WEB + name.removesuffix("index.html")
            require(fetch(url) == data, f"Public drift at {url}")
    require(len(prompts) == 1 and next(iter(prompts)) in (ROOT / "INSTALL.md").read_text(),
            "Install instructions disagree.")
    check_discovery(remote["poochon-release.json"], options.live, offline=options.offline)
    print(json.dumps(dict(version=tag, kit=meta["sha256"], payload=len(meta["payload"]),
                          checkedFiles=len(remote), live=options.live, offline=options.offline,
                          scope="Distribution bytes and entry points only")))


if __name__ == "__main__":
    main()
