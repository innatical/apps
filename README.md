# innatical store

The services and apps listed in innatical Cloud's store. Services run on innatical OS servers, and apps run on computers with innatical OS's desktop.

## Services

- `server.json` lists every service, in the order they're shown.
- `services/<id>/compose.yaml` is the Docker Compose file installed for that service.
- `image` in `server.json` is the service's Docker Hub image. Its versions come from Docker Hub: tags like `1.2.3` or `v1.2` are stable once they're a week old, and tags like `1.3.0-beta.1` or `2.0.0-rc.2` are beta. People get the newest stable version unless they pick another, and are offered updates as new ones appear.
  - A commit after the version, as in `1.42.2.10156-f737b826c`, is fine.
  - If every release tag ends in the same word, as in GitLab's `18.6.1-ce.0`, set `"tag_suffix": "-ce"`. Only tags with that ending are read, and a number after it counts as part of the version.
- Services with no image of their own are built on each server instead. Leave out `image`, set `"build"` to the GitHub repository whose releases are its versions, such as `"pocketbase/pocketbase"`, and give its Compose service a `build` with a `dockerfile_inline` and `{{version}}` as an arg. Releases are stable once they're a week old, and prereleases are beta. The Dockerfile can't use `COPY`, `ADD` or `--mount`, every `FROM` is pinned as `name:version@sha256:digest`, and it should check what it downloads against the release's checksums. Write `$` as `$$`, since Compose reads `$` itself.
- `services/<id>/<icon>` is its icon, a PNG or WebP of up to 256 KB, square and at least 256 by 256 pixels.
- `icon_style` says how the icon is drawn. With `"full"`, the default, it's the service's own artwork on a plain tile. With `"glyph"`, it's just the service's symbol and the desktop draws it like the OS's own icons, so it fits in:
  - No background and no padding. The desktop draws its own tile and puts the glyph over the middle 60% of it, so let the symbol reach the edges.
  - Only its transparency is used, never its colours: solid parts get the full tone and see-through parts a softer one, so draw a second tone at about 40% opacity.
  - It's coloured with the person's accent colour with the default icons, and with `hue`, a colour like `#ff7139`, with the colourful ones.

  [Simple Icons](https://simpleicons.org) has glyphs for many services.

An `id` is lowercase letters, numbers and hyphens, and becomes the service's address, such as `memos.adam.innatical.cloud`.

In compose files:

- `{{version}}` is replaced with the version being installed. Use it as the tag of the service's image, and of any other images released alongside it.
- `{{port}}` is replaced with a free port on the server. Publish the service's web port on it.
- `{{secret:NAME}}` is replaced with a random value, the same for every use of `NAME` in that install.
- `{{timezone}}` is replaced with the person's time zone, such as `Europe/London`.

Services that need to find devices on the home network, like smart home hubs, can set `"home_network": true` and `"web_port"` to the port their web page listens on. They may use `network_mode: host` and don't need `{{port}}`. They're always reachable from the person's home network.

Services that people outside the home use, or that send a lot of traffic, set `"domain"` so they're reached on a domain of the person's own through their cluster's entry, not through innatical Cloud:

- `"required"` is for services that only work on a public address, like a blog, a website or team chat. The store asks for a domain and an entry before installing. These services can use `{{domain}}`, which is replaced with the domain, such as `blog.example.com`.
- `"optional"` is for services that work at home but are better with a domain away from it, like media streaming or photo backup. The store offers to add one.

Services whose web page works inside a frame can set `"embed": true` to open in a window on the desktop instead of a new tab. innatical OS lets the desktop frame them even if the service sends `X-Frame-Options` or `frame-ancestors`, so check that the service works in a frame first.

Services that stream a screen instead of serving their own page set `"screen"`. They only open from the person's home network, because video can't go through innatical Cloud, and innatical OS signs people in before showing them, so the service shouldn't ask for a password of its own.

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

`linux` in `desktop.json` lists Linux desktop apps for computers running innatical OS's desktop. Each is a [Flathub](https://flathub.org) app, installed with Flatpak:

```json
{ "flatpak": "org.mozilla.firefox", "category": "Internet" }
```

Its name, tagline (Flathub's summary), description, icon and website come from Flathub. Set `name`, `tagline` or `description` to write our own instead. These are our picks; people can also search all of Flathub from the store.

`linux_discover` in `desktop.json` lays out the store's Discover page, using apps from `linux`:

- `feature`: the big card, with a `kicker` (up to 30 characters), `headline` (40) and `blurb` (160). Its first Flathub screenshot is shown beside them.
- `spotlights`: up to 2 small cards, each an app and a `kicker`.
- `collections`: up to 4, each a `title` and 2 to 12 `flatpaks`.
- `start`: apps for the "Start here" list below.

Keep the copy about the apps themselves. Don't compare them to, or name, other companies' products.
