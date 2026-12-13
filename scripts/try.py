"""Install services from server.json in Docker the way a server would, and check their web page answers.

python3 scripts/try.py [id ...] [--keep]
"""

import json
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HUB = "https://hub.docker.com"
SETTLE = timedelta(days=7)
WAIT = 600
RANKS = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "rc": 2}


def numbers(text):
    return [int(n) for n in text.split(".")] if text else []


def parse_date(tag):
    pre = None
    word, _, rest = tag.partition("-")
    if rest and word.isalpha():
        if word.lower() not in RANKS:
            return None
        pre, tag = (RANKS[word.lower()], []), rest
    parts = tag.split("-")
    if len(parts) != 3 or [len(p) for p in parts] != [4, 2, 2] or not all(p.isdigit() for p in parts):
        return None
    return [int(p) for p in parts], pre


def commit(text):
    return (len(text) >= 7 and re.fullmatch(r"[0-9a-f]+", text) is not None
            and re.search(r"\d", text) is not None and re.search(r"[a-f]", text) is not None)


def parse_suffixed(tag, suffix):
    if not suffix:
        return parse(tag)
    core, found, revision = tag.partition(suffix)
    parsed = parse(core) if found else None
    if not parsed or parsed[1]:
        return None
    if revision.startswith(".") and revision[1:].isdigit():
        return parsed[0] + [int(revision[1:])], None
    return parsed if not revision else None


def parse(tag):
    """Keep in step with parse in the backend's src/store.rs."""
    dated = parse_date(tag)
    if dated:
        return dated
    tag = tag.removeprefix("v")
    release, dash, hashed = tag.rpartition("-")
    if dash and commit(hashed):
        tag = release
    core, dash, pre = tag.partition("-")
    pre = pre.lower() if dash else None
    parts = core.split(".")
    attached = None
    if pre is None:
        last = parts.pop()
        digits = re.match(r"\d*", last).group()
        suffix = last[len(digits):]
        if suffix:
            word = suffix.rstrip("0123456789")
            if word.lower() not in RANKS:
                return None
            try:
                attached = (RANKS[word.lower()], numbers(suffix[len(word):]))
            except ValueError:
                return None
        parts.append(digits)
    try:
        core = [int(p) for p in parts]
    except ValueError:
        return None
    if not 2 <= len(core) <= 4:
        return None
    if pre is not None:
        word = pre.rstrip("0123456789.-")
        rest = pre[len(word):].lstrip(".-")
        if word not in RANKS:
            return None
        try:
            return core, (RANKS[word], numbers(rest))
        except ValueError:
            return None
    return core, attached


def newest_stable(image, suffix=None):
    repository = image if "/" in image else f"library/{image}"
    url = f"{HUB}/v2/repositories/{repository}/tags?page_size=100&ordering=last_updated"
    tags = []
    for _ in range(10):
        with urllib.request.urlopen(url, timeout=20) as reply:
            page = json.load(reply)
        tags += page["results"]
        url = page.get("next")
        if not url:
            break
    settled = datetime.now(timezone.utc) - SETTLE
    found = []
    for tag in tags:
        parsed = parse_suffixed(tag["name"], suffix)
        pushed = tag.get("tag_last_pushed")
        if not parsed or parsed[1] or not pushed or not tag.get("digest"):
            continue
        if datetime.fromisoformat(pushed.replace("Z", "+00:00")) <= settled:
            found.append((parsed[0], tag["name"], tag["digest"]))
    if not found:
        return None
    precise = [f[0] for f in found]
    found = [f for f in found if not any(len(o) > len(f[0]) and o[:len(f[0])] == f[0] for o in precise)]
    return max(found, key=lambda f: (f[0], -len(f[1])))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fill(text, service, version, port):
    values = {s["id"]: s.get("default", "") for s in service.get("settings", [])}
    for setting in service.get("settings", []):
        if setting.get("required") and not values[setting["id"]]:
            values[setting["id"]] = {"email": "try@example.com", "url": "https://example.com",
                 "text": "try.example.com"}.get(setting.get("kind"), "try-" + secrets.token_hex(8))
    names = {}

    def secret(match):
        return names.setdefault(match.group(1), secrets.token_urlsafe(32))

    def setting(match):
        return values[match.group(1)].replace("\\", "\\\\").replace('"', '\\"').replace("$", "$$")

    text = re.sub(r"\{\{\s*secret:([A-Za-z0-9_-]+)\s*\}\}", secret, text)
    text = re.sub(r"\{\{setting:([^}]*)\}\}", setting, text)
    text = text.replace("{{domain}}", f"localhost:{port}")
    return text.replace("{{port}}", str(port)).replace("{{timezone}}", "Europe/London").replace(
        "{{version}}", version)


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(Stay)


def answers(port):
    try:
        with OPENER.open(f"http://127.0.0.1:{port}/", timeout=5) as reply:
            return reply.status
    except urllib.error.HTTPError as error:
        return error.code if error.code < 500 else None
    except Exception:
        return None


def compose(project, file, *args):
    return subprocess.run(["docker", "compose", "-p", project, "-f", file, *args],
                          capture_output=True, text=True)


def crashing(project, file):
    listed = compose(project, file, "ps", "-a", "--format", "json").stdout
    for line in listed.splitlines():
        service = json.loads(line)
        restarting = service.get("State") == "restarting"
        died = service.get("State") == "exited" and service.get("ExitCode") != 0
        if restarting or died:
            return service.get("Service")
    return None


def free_space():
    run = subprocess.run(["docker", "run", "--rm", "busybox:1.38.0", "df", "-k", "/"],
                         capture_output=True, text=True)
    fields = run.stdout.splitlines()[-1].split() if run.returncode == 0 else []
    return int(fields[3]) // (1024 * 1024) if len(fields) > 3 else None


def newest_release(repo):
    request = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases?per_page=100",
                                     headers={"User-Agent": "innatical-store-try"})
    with urllib.request.urlopen(request, timeout=20) as reply:
        releases = json.load(reply)
    settled = datetime.now(timezone.utc) - SETTLE
    found = []
    for release in releases:
        parsed = parse(release["tag_name"])
        published = release.get("published_at")
        if release.get("draft") or release.get("prerelease") or not parsed or parsed[1] or not published:
            continue
        if datetime.fromisoformat(published.replace("Z", "+00:00")) <= settled:
            found.append((parsed[0], release["tag_name"]))
    return max(found)[1] if found else None


def tcp_answers(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
            connection.settimeout(2)
            try:
                return None if connection.recv(1) == b"" else "TCP"
            except socket.timeout:
                return "TCP"
    except OSError:
        return None


def attempt(service, keep):
    service_id = service["id"]
    tag = newest_release(service["build"]) if service.get("build") else None
    if service.get("build"):
        if not tag:
            return "no stable release on GitHub"
        version = tag
    else:
        newest = newest_stable(service["image"], service.get("tag_suffix"))
        if not newest:
            return "no stable version on Docker Hub"
        _, tag, digest = newest
        version = f"{tag}@{digest}"
    if service.get("home_network"):
        return f"{tag}: skipped, home network services need a Linux host"
    port = free_port()
    template = (ROOT / "services" / service_id / "compose.yaml").read_text()
    text = fill(template, service, version, port)
    project = f"try-{service_id}"
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as file:
        file.write(text)
    open_ports = service.get("open_ports", [])
    probe = (lambda: tcp_answers(open_ports[0])) if open_ports and "{{port}}" not in template else (
        lambda: answers(port))
    images = re.findall(r"^\s*image:\s*['\"]?([^'\"\s]+)", text, re.M)
    new = [i for i in images if subprocess.run(
        ["docker", "image", "inspect", i], capture_output=True).returncode]
    try:
        up = compose(project, file.name, "up", "-d", "--quiet-pull", "--build")
        if up.returncode:
            return f"{tag}: didn't start: {up.stderr.strip()[-800:]}"
        started = time.monotonic()
        problem = f"no answer on its port after {WAIT}s"
        while time.monotonic() - started < WAIT:
            status = probe()
            if status:
                kind = status if status == "TCP" else f"HTTP {status}"
                return f"{tag}: ok, {kind} after {time.monotonic() - started:.0f}s" + (
                    f" on http://127.0.0.1:{port}" if keep else "")
            broken = crashing(project, file.name)
            if broken:
                problem = f"{broken} keeps crashing"
                break
            time.sleep(3)
        logs = compose(project, file.name, "logs", "--tail", "30").stdout
        return f"{tag}: {problem}\n{logs}"
    finally:
        if not keep:
            built = ["--rmi", "local"] if service.get("build") else []
            compose(project, file.name, "down", "-v", "--remove-orphans", *built)
            Path(file.name).unlink()
            if new:
                subprocess.run(["docker", "image", "rm", *new], capture_output=True)


def main():
    keep = "--keep" in sys.argv
    wanted = [a for a in sys.argv[1:] if not a.startswith("--")]
    services = json.loads((ROOT / "server.json").read_text())["services"]
    services = [s for s in services if not wanted or s["id"] in wanted]
    free = free_space()
    if free is not None and free < 5:
        print(f"Docker has {free} GB free; services need room to write, so free some first")
        return 1
    failed = 0
    for service in services:
        try:
            result = attempt(service, keep)
        except Exception as error:
            result = f"failed: {error}"
        ok = ": ok," in result or "skipped" in result
        failed += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {service['id']}: {result}", flush=True)
    return 1 if failed else 0


sys.exit(main())
