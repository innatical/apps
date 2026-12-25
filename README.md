# innaticalCloud store

The services and apps listed in innaticalCloud's store. Services run on innaticalOS servers, and apps run on computers with innaticalOS's desktop.

## Services

- `server.json` lists every service, in the order they're shown.
- `services/<id>/compose.yaml` is the Docker Compose file installed for that service.
- `image` in `server.json` is the service's Docker Hub image. Its versions come from Docker Hub: tags like `1.2.3` or `v1.2` are stable once they're a week old, and tags like `1.3.0-beta.1` or `2.0.0-rc.2` are beta. People get the newest stable version unless they pick another, and are offered updates as new ones appear.
  - A commit after the version, as in `1.42.2.10156-f737b826c`, is fine.
  - If every release tag ends in the same word, as in GitLab's `18.6.1-ce.0`, set `"tag_suffix": "-ce"`. Only tags with that ending are read, and a number after it counts as part of the version.
- Services with no image of their own are built on each server instead. Leave out `image`, set `"build"` to the GitHub repository whose releases are its versions, such as `"pocketbase/pocketbase"`, and give its Compose service a `build` with a `dockerfile_inline` and `{{version}}` as an arg. Releases are stable once they're a week old, and prereleases are beta. The Dockerfile can't use `COPY`, `ADD` or `--mount`, every `FROM` is pinned as `name:version@sha256:digest`, and it should check what it downloads against the release's checksums. Write `$` as `$$`, since Compose reads `$` itself.
- `services/<id>/<icon>` is its icon, a PNG or WebP of up to 256 KB, square and at least 256 by 256 pixels.
- `icon_style` says how the icon is drawn. With `"full"`, the default, it's the service's own artwork, which the desktop puts on a tile like an [app's icon](#icons). With `"glyph"`, it's just the service's symbol and the desktop draws it like the OS's own icons, so it fits in:
  - No background and no padding. The desktop draws its own tile and puts the glyph over the middle 66% of it. Any empty space around the symbol is trimmed off.
  - Only its transparency is used, never its colors: solid parts get the full tone and see-through parts a softer one, so draw a second tone at about 40% opacity.
  - It's colored with the person's accent color with the default icons, and with `hue`, a color like `#ff7139`, with the colorful ones. The store always shows the colorful one.

  [Simple Icons](https://simpleicons.org) has glyphs for many services.

An `id` is lowercase letters, numbers and hyphens, and becomes the service's address, such as `memos.adam.innatical.cloud`.

In compose files:

- `{{version}}` is replaced with the version being installed. Use it as the tag of the service's image, and of any other images released alongside it.
- `{{port}}` is replaced with a free port on the server. Publish the service's web port on it.
- `{{secret:NAME}}` is replaced with a random value, the same for every use of `NAME` in that install.
- `{{timezone}}` is replaced with the person's time zone, such as `Europe/London`.

Services that need to find devices on the home network, like smart home hubs, can set `"home_network": true` and `"web_port"` to the port their web page listens on. They may use `network_mode: host` and don't need `{{port}}`. They're always reachable from the person's home network.

Services that people outside the home use, or that send a lot of traffic, set `"domain"` so they're reached on a domain of the person's own through their cluster's entry, not through innaticalCloud:

- `"required"` is for services that only work on a public address, like a blog, a website or team chat. The store asks for a domain and an entry before installing. These services can use `{{domain}}`, which is replaced with the domain, such as `blog.example.com`.
- `"optional"` is for services that work at home but are better with a domain away from it, like media streaming or photo backup. The store offers to add one.

Services whose web page works inside a frame can set `"embed": true` to open in a window on the desktop instead of a new tab. innaticalOS lets the desktop frame them even if the service sends `X-Frame-Options` or `frame-ancestors`, so check that the service works in a frame first.

Services that stream a screen instead of serving their own page set `"screen"`. They only open from the person's home network, because video can't go through innaticalCloud, and innaticalOS signs people in before showing them, so the service shouldn't ask for a password of its own.

- `"screen": "page"` is for images like [LinuxServer's](https://docs.linuxserver.io/images/docker-firefox/) that show a whole desktop in a web page. It needs `"embed": true`, and the service should publish its plain HTTP port, such as 3000, on `{{port}}`.
- `"screen": "windows"` is for services built on `innatical/xpra`, whose windows open as separate windows on the desktop. Leave out `embed`, and publish the Xpra port, 14500, on `{{port}}`.

Browsers and Electron apps need `shm_size: 1gb`.

Services without a web page, such as relays that people's apps connect to directly, list the ports they need in `"open_ports"`, such as `[5223]`, and publish each on the same number, like `"5223:5223"`. They don't use `{{port}}`. The store tells people to forward those ports on their router.

### Settings

When people need to choose something, list it under `"settings"` and use `"{{setting:ID}}"` in `compose.yaml`. Always put it inside double quotes. The store asks for settings at install and lets people change them later, which restarts the service with the new values.

```json
"settings": [
  {
    "id": "SIGNUPS_ALLOWED",
    "name": "Let people create accounts",
    "description": "Turn this off once everyone who should have an account has one.",
    "kind": "switch",
    "default": "true"
  }
]
```

- `id`: capital letters, numbers and underscores.
- `kind`: `text`, `email`, `url`, `password`, `number` (with optional `min` and `max`), `switch` (`"true"` or `"false"`), or `choice` (with `choices`, each a `value` and `label`).
- `required`: people can't install without filling it in. Give a `default` instead when there's a sensible one.
- `once`: the service only reads it when it first starts, such as a first admin password. It's asked for at install and shown as fixed afterwards.

Values are always text, on one line, up to 1000 characters. Don't rename a setting once people have installed the service, or their value is lost.

Use named volumes, not folders, so removing a service can keep its data. Pin any other images, such as databases, as `name:version@sha256:digest`; the server pins the service's own image to the digest listed for that version. An update keeps the service's port and secrets, so don't rename a `{{secret:NAME}}` once people have installed it.

## Apps

`linux` in `desktop.json` lists Linux desktop apps for computers running innaticalOS's desktop. Each is a [Flathub](https://flathub.org) app, installed with Flatpak:

```json
{ "flatpak": "org.mozilla.firefox", "category": "Internet" }
```

Its name, tagline (Flathub's summary), description, icon and website come from Flathub. Set `name`, `tagline` or `description` to write our own instead. These are our picks; people can also search all of Flathub from the store.

### Straight from the developer

`downloads` in `desktop.json` lists apps that aren't on Flathub but whose developer publishes an AppImage or a Debian package. Computers download it from the developer, never from us, and only accept the exact file `release.json` describes. These apps always run confined, as [App permissions](https://github.com/innatical/os/blob/main/docs/development/permissions.md) describes.

```json
{
  "id": "com.acme.editor",
  "name": "Acme Editor",
  "category": "Work",
  "tagline": "Write anything",
  "description": "What it does, in a paragraph or two.",
  "developer": "Acme",
  "website": "https://acme.com",
  "source": { "github": "acme/editor", "x86_64": "Editor-*-x86_64.AppImage" }
}
```

- `id` is the developer's own ID for the app, usually its domain backwards. People's files and permissions belong to it, so it can never change.
- `source` says where new versions come from. With `github`, each computer type has the name of its file in the latest release, where `*` stands for anything. Without it, each has a link on the developer's own site that always leads to the newest file, whose name has the version in it. With `apt`, like `https://acme.com/apt stable main`, each has the name of its package in the developer's own repository.
- `program` is what starts the app, like `/usr/lib/acme/acme`. A `.deb` needs it, and an AppImage can't have it. The package's `.desktop` file runs it, often through a link in `/usr/bin`.
- `window` is what the app's windows call themselves, if that isn't the `id`. It's often `StartupWMClass` in the app's `.desktop` file.
- `mime` lists the kinds of files it opens, like `text/markdown`, and the links it opens, like `x-scheme-handler/acme` for `acme:` ones. Include the link it uses to finish signing in through the browser. It's usually in `MimeType` in the app's `.desktop` file. An app that can open web or mail links only gets them once the person makes it their default.
- `service` is a part of the app that has to run for everyone on the computer, even when the app is closed. See [Services in apps](#services-in-apps).
- `license`, `art` and `screenshots`, up to 4 images in the app's folder, are optional.

`downloads/<id>` has `icon.png`, and `release.json`, which `scripts/update.py` writes. That script runs every six hours and commits new versions, so don't edit `release.json` by hand.

Only the files a `.deb` has for `/usr` and `/opt` are used. Its install scripts never run, and neither is anything it depends on installed, so the app has to work with the libraries innaticalOS comes with. Use the AppImage if there's one too.

An app only belongs here if it works confined. It can't use X11, the camera, the microphone or the keyring, and it can only have a system service as described below.

### Services in apps

Some apps, like VPNs, come with a program that runs all the time. Nothing from the store can add one to the system, so the listing names it instead:

```json
"service": {
  "program": "usr/bin/acmed",
  "args": ["--socket", "/run/innos/service/acmed.sock"],
  "powers": ["background", "network"]
}
```

- `program` is where it is inside the AppImage or `.deb`, and `args` is what it's started with.
- `powers` has to include `background`, which lets it run when the app is closed. `network` also lets it make a network interface and change the computer's routes, DNS and firewall, so it's only for VPNs and firewalls. There are no other powers.

The service only runs once an administrator allows it, so the app has to open without it and say what's missing. Put its socket in `/run/innos/service`, which it shares with its app. [Services in apps](https://github.com/innatical/os/blob/main/docs/development/app-services.md) covers what it can reach, where it keeps its data and what happens when an update asks for more.

### Icons

Flathub's icons come in every shape, and the desktop puts each one on a tile. With the default icons it redraws the app's icon in the person's accent color by itself: an icon with a plain background loses it, and light and dark parts become two tones of the accent. Nothing needs to be drawn for that.

With the vivid icons, and always in the store, the icon keeps its colors and stands on a background. `backgrounds` in `desktop.json` has the background for each app, as two colors, top and bottom:

```json
"org.mozilla.firefox": ["#3b1d7a", "#1c0b45"]
```

Pick colors that suit the app and that all of its icon stands out from. Leave an app out if its icon is a square or a circle with a background of its own, like KiCad's, because that background then fills the tile. Apps without either get a tint of their icon's main color.

`icons/<flatpak>` has our own drawings of the icons that suit a full tile. Set `"art": true` on the app to use them. Both files are needed:

- `tile.svg` is the whole icon, drawn to the edges of a 64 by 64 square with the app's own background. The desktop cuts it to its tile shape and adds the shadow, so leave out rounded corners and borders, and keep the symbol within the middle 65% or so. The store always shows this one.
- `glyph.svg` is only the symbol, with no background or padding, following the same rules as a service's `"glyph"` icon. The desktop draws it in the person's accent color with the default icons, and uses `tile.svg` with the vivid ones.

Only draw an icon when the app's own one already has a background to fill the tile with. Artwork that stands by itself, like Firefox's fox or VLC's cone, stays as Flathub has it and gets a background instead. Keep to the app's own colors and shapes. Files are up to 32 KB, with a square `viewBox` and only shapes and gradients.

`linux_discover` in `desktop.json` lays out the store's Discover page, using apps from `linux` and `downloads`:

- `feature`: the big card, with a `kicker` (up to 30 characters), `headline` (40) and `blurb` (160). Its first Flathub screenshot is shown beside them.
- `categories`: the big card on each category's page, by category name, with the same fields. The app must be in that category. Without one, the category's first app is shown.
- `spotlights`: up to 2 small cards, each an app and a `kicker`.
- `collections`: up to 4, each a `title` and 2 to 12 `flatpaks`.
- `start`: apps for the "Start here" list below.

Keep the copy about the apps themselves. Don't compare them to, or name, other companies' products.
