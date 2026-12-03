# innatical app store

The apps listed in innatical Cloud's store.

- `store.json` lists every app, in the order they're shown.
- `apps/<id>/compose.yaml` is the Docker Compose file installed for that app.
- `image` in `store.json` is the app's Docker Hub image. Its versions come from Docker Hub: tags like `1.2.3` or `v1.2` are stable once they're a week old, and tags like `1.3.0-beta.1` or `2.0.0-rc.2` are beta. People get the newest stable version unless they pick another, and are offered updates as new ones appear.
- `apps/<id>/<icon>` is its icon, an SVG, PNG or WebP of up to 256 KB.

An `id` is lowercase letters, numbers and hyphens, and becomes the app's address, such as `memos.adam.innatical.cloud`.

In compose files:

- `{{version}}` is replaced with the version being installed. Use it as the tag of the app's image, and of any other images released alongside it.
- `{{port}}` is replaced with a free port on the server. Publish the app's web port on it.
- `{{secret:NAME}}` is replaced with a random value, the same for every use of `NAME` in that install.
- `{{timezone}}` is replaced with the person's time zone, such as `Europe/London`.

Apps that need to find devices on the home network, like smart home hubs, can set `"home_network": true` and `"web_port"` to the port their web page listens on. They may use `network_mode: host` and don't need `{{port}}`. They're always reachable from the person's home network.

## Settings

When people need to choose something, list it under `"settings"` and use `"{{setting:ID}}"` in `compose.yaml`. Always put it inside double quotes. The store asks for settings at install and lets people change them later, which restarts the app with the new values.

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
- `once`: the app only reads it when it first starts, such as a first admin password. It's asked for at install and shown as fixed afterwards.

Values are always text, on one line, up to 1000 characters. Don't rename a setting once people have installed the app, or their value is lost.

Use named volumes, not folders, so removing an app can keep its data. Pin any other images, such as databases, as `name:version@sha256:digest`; the server pins the app's own image to the digest listed for that version. An update keeps the app's port and secrets, so don't rename a `{{secret:NAME}}` once people have installed it.
