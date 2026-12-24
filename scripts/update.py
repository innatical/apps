import gzip
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from fnmatch import fnmatchcase
from functools import cmp_to_key
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = {"User-Agent": "innatical-apps"}
VERSION = re.compile(r"\d+(?:\.\d+)+")
LARGEST = 4 << 30
TOKEN = os.environ.get("GITHUB_TOKEN")
DEBIAN = {"x86_64": "amd64", "aarch64": "arm64"}


def open_url(url, method="GET"):
    request = urllib.request.Request(url, headers=AGENT, method=method)
    if TOKEN and url.startswith("https://api.github.com/"):
        request.add_unredirected_header("Authorization", f"Bearer {TOKEN}")
    response = urllib.request.urlopen(request, timeout=60)
    if not response.url.startswith("https://"):
        raise ValueError(f"{url} led to {response.url}")
    return response


def measure(url):
    digest, size = hashlib.sha256(), 0
    with open_url(url) as response:
        while data := response.read(1 << 20):
            size += len(data)
            if size > LARGEST:
                raise ValueError(f"{url} is bigger than 4 GB")
            digest.update(data)
    return {"url": url, "sha256": digest.hexdigest(), "size": size}


def from_github(source, known):
    with open_url(f"https://api.github.com/repos/{source['github']}/releases/latest") as response:
        release = json.load(response)
    files = {}
    for arch in sorted(set(source) - {"github"}):
        found = [a for a in release["assets"] if fnmatchcase(a["name"], source[arch])]
        if len(found) != 1:
            raise ValueError(f"{len(found)} files in {release['tag_name']} match {source[arch]}")
        url, digest = found[0]["browser_download_url"], found[0].get("digest") or ""
        if digest.startswith("sha256:"):
            files[arch] = {"url": url, "sha256": digest.removeprefix("sha256:"), "size": found[0]["size"]}
        else:
            files[arch] = known.get(url) or measure(url)
    return files, release["tag_name"]


def from_site(source, known):
    files = {}
    for arch, latest in sorted(source.items()):
        with open_url(latest, "HEAD") as response:
            url = response.url.partition("?")[0]
        files[arch] = known.get(url) or measure(url)
    names = {VERSION.search(f["url"].rsplit("/", 1)[-1]) for f in files.values()}
    versions = {name and name.group() for name in names}
    if len(versions) != 1 or None in versions:
        raise ValueError(f"can't tell the version from {', '.join(f['url'] for f in files.values())}")
    return files, versions.pop()


def compare(a, b):
    """Orders versions like Debian does."""
    def parts(version):
        epoch, colon, rest = version.partition(":")
        upstream, _, revision = (rest if colon else version).rpartition("-")
        return int(epoch) if colon else 0, upstream or revision, revision if upstream else ""

    def rank(text):
        order = [0 if c == "~" else ord(c) + (1 if c.isalpha() else 256) for c in text]
        return order + [1]

    first, second = parts(a), parts(b)
    if first[0] != second[0]:
        return first[0] - second[0]
    for x, y in zip(first[1:], second[1:]):
        x, y = re.findall(r"(\D*)(\d*)", x), re.findall(r"(\D*)(\d*)", y)
        for i in range(max(len(x), len(y))):
            (s, m), (t, n) = (x[i] if i < len(x) else ("", "")), (y[i] if i < len(y) else ("", ""))
            key, other = (rank(s), int(m or 0)), (rank(t), int(n or 0))
            if key != other:
                return 1 if key > other else -1
    return 0


def packages(base, suite, component, arch):
    index = f"{base}/dists/{suite}/{component}/binary-{DEBIAN[arch]}/Packages"
    try:
        with open_url(f"{index}.gz") as response:
            text = gzip.decompress(response.read())
    except urllib.error.HTTPError:
        with open_url(index) as response:
            text = response.read()
    for block in text.decode().split("\n\n"):
        yield dict(re.findall(r"^([A-Za-z0-9-]+): (.*)$", block, re.M))


def from_apt(source, known):
    base, suite, component = source["apt"].split()
    base = base.rstrip("/")
    found = {}
    for arch in sorted(set(source) - {"apt"}):
        found[arch] = {p["Version"]: p for p in packages(base, suite, component, arch) if p.get("Package") == source[arch]}
    shared = set.intersection(*(set(versions) for versions in found.values()))
    if not shared:
        raise ValueError(f"no version of it in {base} is for every computer listed")
    newest = max(shared, key=cmp_to_key(compare))
    files = {}
    for arch, versions in found.items():
        package = versions[newest]
        files[arch] = {"url": f"{base}/{package['Filename'].removeprefix('./')}", "sha256": package["SHA256"], "size": int(package["Size"])}
    return files, newest.partition(":")[2] or newest


def update(app):
    path = ROOT / "downloads" / app["id"] / "release.json"
    before = json.loads(path.read_text()) if path.is_file() else {"files": {}}
    known = {file["url"]: file for file in before["files"].values()}
    source = app["source"]
    find = from_github if "github" in source else from_apt if "apt" in source else from_site
    files, version = find(source, known)
    number = VERSION.search(version)
    release = {"version": number.group() if number else version, "files": files}
    if release == before:
        return
    path.write_text(json.dumps(release, indent=2) + "\n")
    print(f"{app['name']} {before.get('version', 'new')} -> {release['version']}")


def main():
    failed = False
    for app in json.loads((ROOT / "desktop.json").read_text()).get("downloads", []):
        try:
            update(app)
        except (OSError, ValueError, KeyError) as error:
            print(f"{app.get('id')}: {error}", file=sys.stderr)
            failed = True
    return failed


sys.exit(main())
