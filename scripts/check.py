import json
import re
import urllib.request
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
ID = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
IMAGE = re.compile(r"^\s*image:\s*['\"]?([^'\"\s]+)", re.M)
LIMITS = {"name": 40, "tagline": 80, "category": 30}
ICONS = {".png", ".webp"}
PINNED = re.compile(r"^[a-z0-9._/-]+:[A-Za-z0-9._-]+@sha256:[0-9a-f]{64}$")
HUB_IMAGE = re.compile(r"^([a-z0-9._-]{1,128}/)?[a-z0-9._-]{1,128}$")
TAG = re.compile(
    r"^(v?\d+(\.\d+){1,3}((a|b|rc)\d+|-(alpha|beta|rc)[.-]?\d*(\.\d+)*|-[0-9a-f]{7,})?|((alpha|beta)-)?\d{4}-\d\d-\d\d)$",
    re.I,
)
SUFFIX = re.compile(r"^-[a-z]{1,19}$")


PROJECT = "check"
TOP = {"name", "services", "volumes", "networks"}
SERVICE = {
    "build", "cap_add", "cap_drop", "command", "cpus", "depends_on", "deploy", "dns", "entrypoint",
    "environment", "expose", "extra_hosts", "healthcheck", "hostname", "image", "init",
    "labels", "links", "logging", "mem_limit", "mem_reservation", "network_mode", "networks",
    "pids_limit", "platform", "ports", "privileged", "profiles", "pull_policy", "read_only",
    "restart", "security_opt", "shm_size", "stdin_open", "stop_grace_period", "stop_signal",
    "sysctls", "tmpfs", "tty", "ulimits", "user", "volumes", "working_dir",
}
DEFAULT_CAPS = {
    "AUDIT_WRITE", "CHOWN", "DAC_OVERRIDE", "FOWNER", "FSETID", "KILL", "MKNOD",
    "NET_BIND_SERVICE", "NET_RAW", "SETFCAP", "SETGID", "SETPCAP", "SETUID", "SYS_CHROOT",
}


def unknown(mapping, allowed, what):
    return [f"use {key} in {what}" for key in mapping
            if not key.startswith("x-") and key not in allowed]


def built(build, context):
    found = unknown(build, {"context", "dockerfile_inline", "args"}, "build")
    if build.get("context", "").rstrip("/") not in context:
        found.append("build from files on the server")
    dockerfile = build.get("dockerfile_inline")
    if not isinstance(dockerfile, str):
        return found + ["build without a dockerfile_inline"]
    for line in dockerfile.splitlines():
        words = line.split()
        instruction = words[0].upper() if words else ""
        if "--mount" in line:
            found.append("mount files while building")
        elif instruction in ("COPY", "ADD"):
            found.append("copy files from the server into an image")
        elif instruction == "FROM":
            image = next((w for w in words[1:] if not w.startswith("--")), "")
            if not PINNED.match(image):
                found.append(f"build from {image} without pinning it as name:version@sha256:digest")
    return found


def contained(config, home, context=()):
    """Keep in step with src/apps/contain.rs in the OS, which enforces the same rules."""
    found = unknown(config, TOP, "compose.yaml")
    if config.get("name") != PROJECT:
        found.append("rename the project")
    for kind in ("volume", "network"):
        for key, entry in (config.get(f"{kind}s") or {}).items():
            entry = entry or {}
            found += unknown(entry, {"name", "labels", "driver", "ipam"}, kind)
            if entry.get("name") != f"{PROJECT}_{key}":
                found.append(f"share the {kind} {key} with something else")
            if entry.get("driver") not in (None, "local", "bridge"):
                found.append(f"use the {entry['driver']} driver")
            if entry.get("ipam") not in (None, {}):
                found.append(f"set addresses for the {kind} {key}")
    services = config.get("services") or {}
    for name, service in services.items():
        service = service or {}
        found += unknown(service, SERVICE, f"service {name}")
        if service.get("privileged", False) is not False:
            found.append("run privileged")
        mode = service.get("network_mode")
        sibling = isinstance(mode, str) and mode.startswith("service:") and mode[8:] in services
        if mode == "host" and not home:
            found.append("use host networking unless home_network is true")
        elif mode not in (None, "host", "none", "bridge") and not sibling:
            found.append(f"use network_mode {mode}")
        for mount in service.get("volumes") or []:
            if mount.get("type") not in ("volume", "tmpfs"):
                found.append(f"mount a {mount.get('type')} from the server")
        for cap in service.get("cap_add") or []:
            cap = str(cap).upper().removeprefix("CAP_")
            if cap not in DEFAULT_CAPS:
                found.append(f"add the {cap} capability")
        if "build" in service:
            found += built(service["build"] or {}, context)
        deploy = service.get("deploy") or {}
        found += unknown(deploy, {"resources", "restart_policy", "replicas"}, "deploy")
        resources = deploy.get("resources") or {}
        found += unknown(resources, {"limits", "reservations"}, "resources")
        for limit in resources.values():
            found += unknown(limit or {}, {"cpus", "memory", "pids"}, "resources")
        for option in service.get("security_opt") or []:
            if option.replace("=", ":") not in ("no-new-privileges", "no-new-privileges:true"):
                found.append(f"set security_opt {option}")
        for key in service.get("sysctls") or {}:
            if not key.startswith("net."):
                found.append(f"set the sysctl {key}")
        driver = (service.get("logging") or {}).get("driver")
        if driver not in (None, "json-file", "local", "none"):
            found.append(f"send logs to {driver}")
    return found


def has_versions(image, suffix=None):
    repository = image if "/" in image else f"library/{image}"
    url = f"https://hub.docker.com/v2/repositories/{repository}/tags?page_size=100&ordering=last_updated"
    try:
        with urllib.request.urlopen(url, timeout=20) as reply:
            tags = json.load(reply)["results"]
    except Exception as error:
        return f"couldn't read its tags on Docker Hub: {error}"
    if suffix:
        pattern = re.compile(r"^v?\d+(\.\d+){1,3}" + re.escape(suffix) + r"(\.\d+)?$")
        if not any(pattern.match(tag["name"]) for tag in tags):
            return f"has no version tags like 1.2.3{suffix} on Docker Hub"
        return None
    if not any(TAG.match(tag["name"]) for tag in tags):
        return "has no version tags like 1.2.3 on Docker Hub"
    return None

problems = []
REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}$")


def has_releases(repo):
    request = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases?per_page=30",
                                     headers={"User-Agent": "innos-store-check"})
    try:
        with urllib.request.urlopen(request, timeout=20) as reply:
            releases = json.load(reply)
    except Exception as error:
        return f"couldn't read its releases on GitHub: {error}"
    if not any(TAG.match(r["tag_name"]) for r in releases if not r.get("draft")):
        return "has no releases like v1.2.3 on GitHub"
    return None


FLATPAK = re.compile(r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+){2,}$")


def on_flathub(flatpak):
    try:
        with urllib.request.urlopen(f"https://flathub.org/api/v2/summary/{flatpak}", timeout=20) as reply:
            return reply.status == 200
    except Exception:
        return False


def problem(where, text):
    problems.append(f"{where}: {text}")


SHAPES = {"svg", "g", "defs", "path", "circle", "ellipse", "rect", "polygon", "linearGradient", "radialGradient", "stop"}
KINDS = {"text", "email", "url", "password", "number", "switch", "choice"}
SETTING_ID = re.compile(r"^[A-Z0-9_]{1,64}$")
SETTING_USE = re.compile(r"\{\{setting:([^}]*)\}\}")


def inside_quotes(line, at):
    quotes, escaped = 0, False
    for char in line[:at]:
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == '"':
            quotes += 1
    return quotes % 2 == 1


def fits(setting, value):
    kind = setting.get("kind")
    if not isinstance(value, str) or len(value) > 1000 or any(ord(c) < 32 for c in value):
        return False
    if kind == "number":
        try:
            number = int(value)
        except ValueError:
            return False
        low, high = setting.get("min"), setting.get("max")
        return (low is None or number >= low) and (high is None or number <= high)
    if kind == "switch":
        return value in ("true", "false")
    if kind == "choice":
        return any(c.get("value") == value for c in setting.get("choices", []))
    if kind == "url":
        return value.startswith(("https://", "http://"))
    if kind == "email":
        return "@" in value
    return True


def check_settings(where, settings, text):
    if not isinstance(settings, list) or len(settings) > 20:
        problem(where, "settings must be a list of up to 20")
        return
    declared = set()
    for setting in settings:
        sid = setting.get("id", "")
        name = f"setting {sid or '?'}"
        if not SETTING_ID.match(sid):
            problem(where, f"{name}: id must be capital letters, numbers and underscores")
        if sid in declared:
            problem(where, f"{name}: listed twice")
        declared.add(sid)
        if not 0 < len(setting.get("name", "").strip()) <= 40:
            problem(where, f"{name}: name is needed, up to 40 characters")
        if len(setting.get("description", "")) > 300:
            problem(where, f"{name}: description is longer than 300 characters")
        kind = setting.get("kind")
        if kind not in KINDS:
            problem(where, f"{name}: kind must be one of {', '.join(sorted(KINDS))}")
        choices = setting.get("choices", [])
        if (kind == "choice") != bool(choices):
            problem(where, f"{name}: choices are needed for choice settings and only for them")
        for choice in choices:
            if not 0 < len(str(choice.get("label", "")).strip()) <= 40 or not 0 < len(str(choice.get("value", ""))) <= 100:
                problem(where, f"{name}: each choice needs a value and a label")
        if "default" in setting and not fits(setting, setting["default"]):
            problem(where, f"{name}: the default doesn't fit its kind")
        if f"{{{{setting:{sid}}}}}" not in text:
            problem(where, f"{name}: isn't used in compose.yaml")
    for line in text.splitlines():
        for use in SETTING_USE.finditer(line):
            if use.group(1) not in declared:
                problem(where, f"compose.yaml uses {use.group(1)}, which isn't in settings")
            if not inside_quotes(line, use.start()):
                problem(where, f"{use.group(1)} must be inside double quotes")


def check_compose(where, text, main, home, open_ports=(), build=None):
    if not home and not open_ports and "{{port}}" not in text:
        problem(where, "publish the web port on {{port}}")
    for port in open_ports:
        if f'"{port}:{port}"' not in text:
            problem(where, f'publish port {port} as "{port}:{port}"')
    if build:
        if "dockerfile_inline" not in text or text.count("{{version}}") != 1:
            problem(where, "pass {{version}} once to a dockerfile_inline build as an arg")
    elif f"{main}:{{{{version}}}}" not in text:
        problem(where, f"use {main}:{{{{version}}}} for the service's image")
    elif text.count("{{version}}") != text.count(f"{main}:{{{{version}}}}"):
        problem(where, f"use {{{{version}}}} only in {main}:{{{{version}}}}")
    for image in IMAGE.findall(text):
        if image == f"{main}:{{{{version}}}}":
            continue
        if not PINNED.match(image):
            problem(where, f"pin {image} as name:version@sha256:digest")
    filled = re.sub(r"\{\{\s*secret:[A-Za-z0-9_-]+\s*\}\}", "check", text)
    filled = SETTING_USE.sub("check", filled)
    filled = filled.replace("{{port}}", "8080").replace("{{timezone}}", "UTC")
    filled = filled.replace("{{domain}}", "app.example.com")
    filled = filled.replace("{{version}}", "1.0.0")
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as file:
        file.write(filled)
        file.flush()
        context = (str(Path(file.name).parent), str(Path(file.name).resolve().parent))
        run = subprocess.run(
            ["docker", "compose", "-p", PROJECT, "-f", file.name, "config",
             "--format", "json", "--no-env-resolution"],
            capture_output=True,
            text=True,
        )
        if run.returncode:
            problem(where, run.stderr.strip())
            return
        for reason in contained(json.loads(run.stdout), home, context):
            problem(where, f"can't {reason}")


def check_text(where, value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        problem(where, f"must be text of at most {limit} characters")


def check_art(where, folder):
    for name in ("tile.svg", "glyph.svg"):
        path = folder / name
        if not path.is_file():
            problem(where, f"{path.relative_to(ROOT)} is missing")
            continue
        if path.stat().st_size > 32 * 1024:
            problem(where, f"{name} is bigger than 32 KB")
        try:
            svg = ElementTree.parse(path).getroot()
        except ElementTree.ParseError as error:
            problem(where, f"{name} isn't an SVG: {error}")
            continue
        box = svg.get("viewBox", "").split()
        if len(box) != 4 or box[2] != box[3]:
            problem(where, f"{name} needs a square viewBox")
        for node in svg.iter():
            tag = node.tag.rsplit("}", 1)[-1]
            if tag not in SHAPES:
                problem(where, f"{name} can't use <{tag}>")
            for key, value in node.attrib.items():
                if key.rsplit("}", 1)[-1] == "href" or re.search(r"url\((?!#)", value):
                    problem(where, f"{name} can't load anything from outside it")


ARCHES = {"x86_64", "aarch64"}
REQUIRED = {"id", "name", "category", "tagline", "description", "developer", "website", "source"}
PACKAGE_PROGRAM = re.compile(r"/(usr|opt)(/(?!\.{1,2}(/|$))[^/\x00-\x1f\x7f]+)+")
APT = re.compile(r"https://[^\s]+ [\w.-]+ [\w.-]+", re.ASCII)
SERVICE_PROGRAM = re.compile(r"[\w+-][\w.+-]*(/[\w+-][\w.+-]*)*", re.ASCII)
RELEASE_LIMITS = {**LIMITS, "description": 2000, "developer": 80}


MIME = re.compile(r"x-scheme-handler/[a-z][a-z0-9+.-]*|(?!x-scheme-handler)[a-z0-9-]+/[a-z0-9][a-z0-9.+-]*")


def host(url):
    parts = urlsplit(url) if isinstance(url, str) else urlsplit("")
    return parts.hostname.removeprefix("www.") if parts.scheme == "https" and parts.hostname else None


def check_release(where, folder, app):
    source = app["source"]
    try:
        release = json.loads((folder / "release.json").read_text())
        files = release["files"]
        check_text(f"{where} version", release["version"], 40)
    except (OSError, ValueError, KeyError) as error:
        problem(where, f"run scripts/update.py: {error}")
        return
    if set(files) != set(source) - {"github", "apt"}:
        problem(where, "release.json has other computers than source. Run scripts/update.py")
    for arch, file in files.items():
        url, site = file.get("url", ""), host(app["website"])
        if "github" in source:
            theirs = url.startswith(f"https://github.com/{source['github']}/releases/download/")
        else:
            theirs = site and (host(url) == site or (host(url) or "").endswith(f".{site}"))
        if url.endswith(".deb") != ("program" in app):
            problem(where, f"{arch}: a .deb needs a program, and only a .deb can have one")
        if not theirs:
            problem(where, f"{arch} has to be downloaded from the developer")
        elif not re.fullmatch(r"[0-9a-f]{64}", file.get("sha256", "")) or not isinstance(file.get("size"), int):
            problem(where, f"{arch} needs a sha256 and a size")
        else:
            request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "innatical-apps"})
            try:
                with urllib.request.urlopen(request, timeout=20) as response:
                    if int(response.headers["Content-Length"]) != file["size"]:
                        problem(where, f"{url} isn't the size it was")
            except (OSError, TypeError, ValueError) as error:
                problem(where, f"{url} can't be downloaded: {error}")


def check_service(where, service):
    if not isinstance(service, dict):
        problem(where, "service must be an object")
        return
    program, args, powers = service.get("program"), service.get("args", []), service.get("powers")
    for key in sorted(set(service) - {"program", "args", "powers"}):
        problem(where, f"service can't use {key}")
    if not isinstance(program, str) or len(program) > 200 or not SERVICE_PROGRAM.fullmatch(program):
        problem(where, "service program must be a path inside the AppImage or package, like usr/bin/acmed")
    if not isinstance(args, list) or len(args) > 20 or not all(isinstance(a, str) and len(a) <= 200 and a.isprintable() for a in args):
        problem(where, "service args must be up to 20 short strings")
    if powers not in (["background"], ["background", "network"]):
        problem(where, 'service powers must be ["background"] or ["background", "network"]')


def check_download(app, taken):
    app_id = app.get("id", "")
    where = f"downloads/{app_id or '?'}"
    if not FLATPAK.match(app_id):
        problem(where, "id must look like com.acme.editor")
        return
    if app_id in taken:
        problem(where, "is listed twice")
    for key in sorted(set(app) - REQUIRED - {"license", "art", "screenshots", "window", "mime", "service", "program"}):
        problem(where, f"use {key}")
    if missing := sorted(REQUIRED - set(app)):
        problem(where, f"needs {', '.join(missing)}")
        return
    for field, limit in RELEASE_LIMITS.items():
        check_text(f"{where} {field}", app[field], limit)
    if not host(app["website"]):
        problem(where, "website must start with https://")
    source = app["source"]
    arches = set(source) - {"github", "apt"}
    if not arches or not arches <= ARCHES:
        problem(where, "source needs x86_64, aarch64 or both")
    if "github" in source and not REPO.match(source["github"]):
        problem(where, "github must be a repository like acme/editor")
    if "apt" in source and ("github" in source or not APT.fullmatch(source["apt"])):
        problem(where, "apt must be a repository like https://acme.com/apt stable main, without github")
    program = app.get("program")
    if program is not None and not (isinstance(program, str) and len(program) <= 200 and PACKAGE_PROGRAM.fullmatch(program)):
        problem(where, "program must be where the package puts it, like /usr/lib/acme/acme")
    folder = ROOT / "downloads" / app_id
    mime = app.get("mime", [])
    if not isinstance(mime, list) or not all(isinstance(m, str) and MIME.fullmatch(m) for m in mime):
        problem(where, "mime must be a list like text/markdown or x-scheme-handler/acme, in lowercase")
    screenshots = app.get("screenshots", [])
    if len(screenshots) > 4:
        problem(where, "has room for 4 screenshots")
    for name, limit in [("icon.png", 256 * 1024), *((s, 2 * 1024 * 1024) for s in screenshots)]:
        if "/" in name or Path(name).suffix not in ICONS or not (folder / name).is_file():
            problem(where, f"{name} must be a png or webp file in the app's folder")
        elif (folder / name).stat().st_size > limit:
            problem(where, f"{name} is bigger than {limit // 1024} KB")
    if app.get("art") is True:
        check_art(where, ROOT / "icons" / app_id)
    if "service" in app:
        check_service(where, app["service"])
    check_release(where, folder, app)


def check_listed(where, flatpak, flatpaks):
    if flatpak not in flatpaks:
        problem(where, f"{flatpak} isn't in linux")


def check_feature(where, feature, flatpaks):
    check_listed(where, feature.get("flatpak"), flatpaks)
    for field, limit in {"kicker": 30, "headline": 40, "blurb": 160}.items():
        check_text(f"{where} {field}", feature.get(field), limit)


def check_discover(discover, flatpaks, categories):
    if discover is None:
        return
    where = "linux_discover"
    if not isinstance(discover, dict):
        problem(where, "must be an object")
        return
    for key in sorted(set(discover) - {"feature", "categories", "spotlights", "collections", "start"}):
        problem(where, f"use {key}")
    feature = discover.get("feature")
    if feature is not None:
        check_feature(f"{where} feature", feature, flatpaks)
    for category, feature in discover.get("categories", {}).items():
        check_feature(f"{where} {category}", feature, flatpaks)
        if categories.get(feature.get("flatpak")) != category:
            problem(f"{where} {category}", "must feature an app from the category")
    spotlights = discover.get("spotlights", [])
    if len(spotlights) > 2:
        problem(where, "has room for 2 spotlights")
    for spotlight in spotlights:
        check_listed(f"{where} spotlight", spotlight.get("flatpak"), flatpaks)
        check_text(f"{where} spotlight kicker", spotlight.get("kicker"), 30)
    collections = discover.get("collections", [])
    if len(collections) > 4:
        problem(where, "has room for 4 collections")
    for collection in collections:
        title = collection.get("title")
        check_text(f"{where} collection title", title, 30)
        apps = collection.get("flatpaks", [])
        if not 2 <= len(apps) <= 12:
            problem(f"{where} {title}", "needs 2 to 12 apps")
        for flatpak in apps:
            check_listed(f"{where} {title}", flatpak, flatpaks)
    for flatpak in discover.get("start", []):
        check_listed(f"{where} start", flatpak, flatpaks)


def main():
    files = {}
    for name in ("server.json", "desktop.json"):
        try:
            files[name] = json.loads((ROOT / name).read_text())
        except (OSError, ValueError) as error:
            print(f"{name}: {error}")
            return 1
    server, desktop = files["server.json"], files["desktop.json"]
    seen = set()
    for service in server.get("services", []):
        service_id = service.get("id", "")
        where = f"services/{service_id or '?'}"
        if not ID.match(service_id) or service_id == "local":
            problem(where, "id must be lowercase letters, numbers and hyphens")
            continue
        if service_id in seen:
            problem(where, "listed twice")
        seen.add(service_id)
        for field, limit in LIMITS.items():
            value = str(service.get(field, "")).strip()
            if not value or len(value) > limit:
                problem(where, f"{field} is needed, up to {limit} characters")
        if not isinstance(service.get("embed", False), bool):
            problem(where, "embed must be true or false")
        screen = service.get("screen")
        if screen not in (None, "page", "windows"):
            problem(where, "screen must be page or windows")
        if screen == "page" and service.get("embed") is not True:
            problem(where, "screen services need embed")
        if screen == "windows" and service.get("embed", False) is not False:
            problem(where, "windows services open their own windows instead of a frame, so leave out embed")
        domain = service.get("domain")
        if domain not in (None, "required", "optional"):
            problem(where, "domain must be required or optional")
        if domain == "required" and service.get("home_network"):
            problem(where, "home network services can't need a domain")
        if len(service.get("description", "")) > 2000:
            problem(where, "description is longer than 2000 characters")
        website = service.get("website")
        if website and not website.startswith("https://"):
            problem(where, "website must start with https://")
        icon = service.get("icon", "")
        icon_path = ROOT / "services" / service_id / icon
        if "/" in icon or Path(icon).suffix not in ICONS:
            problem(where, "icon must be a png or webp file in the service's folder")
        elif not icon_path.is_file():
            problem(where, f"{icon} is missing")
        elif icon_path.stat().st_size > 256 * 1024:
            problem(where, f"{icon} is bigger than 256 KB")
        style = service.get("icon_style")
        if style is not None and style not in ("glyph", "full"):
            problem(where, "icon_style must be glyph or full")
        hue = service.get("hue")
        if hue is not None and not (isinstance(hue, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", hue)):
            problem(where, "hue must be a color like #f59e0b")
        compose = ROOT / "services" / service_id / "compose.yaml"
        if not compose.is_file():
            problem(where, "compose.yaml is missing")
        elif compose.stat().st_size > 64 * 1024:
            problem(where, "compose.yaml is bigger than 64 KB")
        else:
            home = service.get("home_network") is True
            if home and not isinstance(service.get("web_port"), int):
                problem(where, "home_network services need a web_port")
            text = compose.read_text()
            check_settings(where, service.get("settings", []), text)
            if "{{domain}}" in text and domain != "required":
                problem(where, "only services whose domain is required can use {{domain}}")
            open_ports = service.get("open_ports", [])
            if not (isinstance(open_ports, list) and len(open_ports) <= 10
                    and all(isinstance(p, int) and 0 < p < 65536 for p in open_ports)):
                problem(where, "open_ports must be a list of up to 10 port numbers")
                open_ports = []
            check_compose(f"{where}/compose.yaml", text, service.get("image", ""), home, open_ports,
                          service.get("build"))
        image = service.get("image", "")
        suffix = service.get("tag_suffix")
        if suffix is not None and not (isinstance(suffix, str) and SUFFIX.match(suffix)):
            problem(where, "tag_suffix must be - and lowercase letters, like -ce")
            suffix = None
        build = service.get("build")
        if build is not None:
            if image or not (isinstance(build, str) and REPO.match(build)):
                problem(where, "build must be a GitHub repository like owner/app, without an image")
            else:
                missing = has_releases(build)
                if missing:
                    problem(where, f"{build} {missing}")
        elif not HUB_IMAGE.match(image):
            problem(where, "image must be a Docker Hub name like owner/app")
        else:
            missing = has_versions(image, suffix)
            if missing:
                problem(where, f"{image} {missing}")
    flatpaks, drawn = set(), set()
    for pick in desktop.get("linux", []):
        flatpak = pick.get("flatpak", "")
        where = f"linux {flatpak or '?'}"
        if not FLATPAK.match(flatpak):
            problem(where, "flatpak must be a Flathub app ID like org.mozilla.firefox")
        elif flatpak in flatpaks:
            problem(where, "is listed twice")
        flatpaks.add(flatpak)
        for field, limit in LIMITS.items():
            value = pick.get(field)
            if field == "category" and not value:
                problem(where, "needs a category")
            if value is not None and (not isinstance(value, str) or len(value) > limit):
                problem(where, f"{field} must be at most {limit} characters")
        unknown_keys = set(pick) - {"flatpak", "category", "name", "tagline", "description", "art"}
        for key in sorted(unknown_keys):
            problem(where, f"use {key}")
        art = pick.get("art", False)
        if not isinstance(art, bool):
            problem(where, "art must be true or false")
        elif art and FLATPAK.match(flatpak):
            check_art(where, ROOT / "icons" / flatpak)
            drawn.add(flatpak)
        if FLATPAK.match(flatpak) and not on_flathub(flatpak):
            problem(where, "isn't on Flathub")
    downloads = desktop.get("downloads", [])
    for app in downloads:
        check_download(app, flatpaks)
        flatpaks.add(app.get("id"))
        if app.get("art") is True:
            drawn.add(app.get("id"))
    categories = {app.get("flatpak") or app.get("id"): app.get("category")
                  for app in desktop.get("linux", []) + downloads}
    for app, colors in desktop.get("backgrounds", {}).items():
        where = f"backgrounds {app}"
        if app not in flatpaks:
            problem(where, "isn't a listed app")
        elif app in drawn:
            problem(where, "isn't used, because its tile.svg has its own")
        if not (isinstance(colors, list) and len(colors) == 2
                and all(isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in colors)):
            problem(where, 'must be two colors, top and bottom, like ["#3b1d7a", "#1c0b45"]')
    check_discover(desktop.get("linux_discover"), flatpaks, categories)
    for folder in (ROOT / "services").iterdir():
        if folder.is_dir() and folder.name not in seen:
            problem(f"services/{folder.name}", "isn't listed in server.json")
    for folder in (ROOT / "downloads").iterdir():
        if folder.is_dir() and folder.name not in {app.get("id") for app in downloads}:
            problem(f"downloads/{folder.name}", "isn't listed in desktop.json")
    for folder in (ROOT / "icons").iterdir():
        if folder.is_dir() and folder.name not in drawn:
            problem(f"icons/{folder.name}", 'needs "art": true on its app in desktop.json')
    for line in problems:
        print(line)
    print(f"{len(seen)} services, {len(flatpaks)} Linux apps, {len(problems)} problems")
    return 1 if problems else 0


sys.exit(main())
