"""Read-only distribution check for a published, stable Poochon release.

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


def check_discovery(manifest, live):
    install = (SITE / "install/index.html").read_bytes()
    raw = (SITE / "agent.json").read_bytes()
    discovery = json.loads(raw)
    entry = discovery["distribution"]
    require(discovery["schemaVersion"] == 1 and entry["install"] == INSTALL
            and entry["releasePage"] == GITHUB + "/latest"
            and entry["releaseManifest"] == LATEST_MANIFEST, "Discovery entry points disagree.")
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


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--live", action="store_true", help="Also check the anonymous public site.")
    options = args.parse_args()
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
    meta = json.loads(remote["poochon-release.json"])
    require(meta["version"] == meta["tag"] == tag and meta["channel"] == "stable"
            and meta["kit"] == "poochon-kit.zip" and meta["protocol"] == 1, "Manifest mismatch.")
    check_installers(remote, meta)
    home = (SITE / "index.html").read_text()
    records = re.findall(r'<script type="application/ld\+json">(.*?)</script>', home, re.S)
    require(len(records) == 1, "Missing or ambiguous product metadata.")
    product = json.loads(records[0])
    require(product["softwareVersion"] == tag and product["downloadUrl"] ==
            assets["poochon-kit.zip"]["browser_download_url"], "Stale product metadata.")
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
            if name.endswith(".html"):
                for href in re.findall(r'href="([^"]*poochon-kit\.zip)"', text):
                    require(urljoin(WEB + name, href) in (WEB + folder + "/poochon-kit.zip",
                            assets["poochon-kit.zip"]["browser_download_url"]), f"Stale CTA in {name}")
                prompt = re.findall(r'<textarea [^>]*id="(?:agent-)?install-prompt"[^>]*>(.*?)</textarea>', text, re.S)
                require(len(prompt) == 1 and all(assets[key]["browser_download_url"] in prompt[0]
                                               for key in ("poochon-kit.zip", "SHA256SUMS")), name)
                prompts.update(prompt)
        if options.live:
            url = WEB + name.removesuffix("index.html")
            require(fetch(url) == data, f"Public drift at {url}")
    require(len(prompts) == 1 and next(iter(prompts)) in (ROOT / "INSTALL.md").read_text(),
            "Install instructions disagree.")
    check_discovery(remote["poochon-release.json"], options.live)
    print(json.dumps(dict(version=tag, kit=meta["sha256"], payload=len(meta["payload"]),
                          checkedFiles=len(remote), live=options.live,
                          scope="Distribution bytes and entry points only")))


if __name__ == "__main__":
    main()
