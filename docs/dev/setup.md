# Development setup

For contributors. To run Prismarium as a user, see [Installation](../wiki/setup/installation.md).
Contribution rules are in [CONTRIBUTING.md](../../CONTRIBUTING.md).

## Server

Requires Python 3.12 or newer and Node.js (for the UI, which is never built on a deployment).

```bash
git clone https://github.com/Prismarium/prismarium-server.git
cd prismarium-server
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cd ui && npm install && npm run build && cd ..   # builds ui/build, served at /app

mkdir -p ~/.config/prismarium
cp config.example.toml ~/.config/prismarium/config.toml
prismarium serve
```

The web UI is at `http://127.0.0.1:8766/app` and the API at `http://127.0.0.1:8765`.
`ui/build/` is not in git: until you build it once, `/app` is not mounted. After that, `prismarium
serve` rebuilds it whenever a file under `ui/src/` changes.

`prismarium status` checks the configuration, Zotero and dependencies.

## Tests

```bash
pytest
```

Tests live in `tests/` and `tests-sets/`. Some are marked `online`, `web_api` or `zotero_api`
and need network access or credentials; select with `-m`.

## Desktop app

The desktop app is a Tauri v2 shell written in Rust; it has no JavaScript of its own, because the
UI is the one built above. Install the [Tauri v2 prerequisites](https://tauri.app/start/prerequisites/)
and the CLI, then run it with the server already running:

```bash
cargo install tauri-cli --version "^2" --locked

# in the prismarium-desktop checkout
cargo tauri dev
```

The first Rust build takes around ten minutes. The server it connects to comes from
`~/.config/prismarium-desktop/settings.json` (`hostname`, `tls`, `api_port`, `web_port`).

Running the server and the desktop app on the same machine is for testing only: the desktop app
keeps its own synced copy of the vault, so you end up with two.
