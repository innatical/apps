# Adding a service

1. Add a folder `services/<id>` with `compose.yaml` and an icon. See the README for the format.
2. Add the service to `server.json`.
3. Run `python3 scripts/check.py`. It needs Docker.
4. Run `python3 scripts/try.py <id>`. It installs the service in Docker the way a server would and checks that its web page answers. Add `--keep` to leave it running so you can try it.
5. Open a pull request. The same check runs on it, and someone reviews every change before it's merged.

A service should:

- Have a web page published on `{{port}}`, or set `open_ports` if it has none.
- Publish versions on Docker Hub with tags like `1.2.3`, and use `{{version}}` as the tag of its image. If it has no image, set `build` and build it from GitHub releases as the README describes.
- Pin any other images as `name:version@sha256:digest`, using releases that are at least a week old.
- Keep its data in named volumes, never folders from the server.
- Not use privileged mode, extra capabilities, devices, env files, configs or secrets, or host networking unless it sets `home_network`.

# Adding an app

Add the Flathub app to `linux` in `desktop.json`, run `python3 scripts/check.py`, and open a pull request. See the README for the format.

If it isn't on Flathub but its developer publishes an AppImage or a `.deb`, add it to `downloads` instead with an icon in `downloads/<id>`, and run `python3 scripts/update.py` first. Try it on a computer running innaticalOS before you open the pull request.

Give its icon a background in `backgrounds`, or if the icon has a solid background already, you can draw it a full tile in `icons/<flatpak>`. The README explains both.
