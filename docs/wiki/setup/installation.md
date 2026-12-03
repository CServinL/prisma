# Installation

Prismarium runs as a container on an always-on Linux host. Read [Requirements](requirements.md)
first: you need a host, access to an LLM backend, and patience for slow indexing.

To run Prismarium from source for development instead, see [Development setup](../../dev/setup.md).

## The image

`ghcr.io/prismarium/prismarium-server` is built on every push to `main`. Each build is tagged `latest`, with
the contents of the `VERSION` file, and with the commit SHA. The version tag is overwritten by
every push until `VERSION` changes, so for a reproducible deployment pin the commit-SHA tag.

The image runs `prismarium serve --host 0.0.0.0` and expects:

| What | Where |
|---|---|
| Ports | `8765` API, `8766` web UI (`/app`). `8767` (ChromaDB, loopback only) and `8768` (knowledge graph) are internal: do not publish them |
| Home and working directory | `/data` — mount persistent storage here |
| Config file | `/data/.config/prismarium/config.toml` (when `HOME=/data`) |
| Vault | `/data/prismarium-vault` by default |
| Secrets | environment variables named by the config's `*_env` options |

The vault, the search and graph indexes, and the offline write queue all live under `/data`;
without persistent storage there, everything is lost when the container is replaced.

## 1. Write the configuration

```bash
cp config.example.toml config.toml
```

Set the LLM backends in `config.toml` — see [LLM backends](llm-backends.md) and the
[configuration reference](../reference/configuration.md). Then choose how access is controlled;
read [Deployment models](deployment-models.md) before exposing the server to any network.

Create the password hash for password mode:

```bash
podman run --rm -it ghcr.io/prismarium/prismarium-server:<tag> prismarium auth hash-password
```

and put it in `config.toml`:

```toml
[server.auth]
mode = "password"
password_hash = "<hash>"
```

## 2. Run

This mirrors how the Kubernetes deployment runs the image. `docker run` takes the same options.

```bash
podman run -d --name prismarium --restart unless-stopped \
  -p 8765:8765 -p 8766:8766 \
  -e PRISMARIUM_CORS_EXTRA_ORIGINS="http://<host>:8766" \
  -e HOME=/data -w /data \
  -v prismarium-data:/data \
  -v "$PWD/config.toml":/data/.config/prismarium/config.toml:ro \
  -e OPENROUTER_API_KEY \
  ghcr.io/prismarium/prismarium-server:<tag>
```

Drop the `-e` line if you use only local backends. Pass any variable your `*_env` options name.

Publish the ports only on the interfaces that should reach Prismarium, for example
`-p 127.0.0.1:8765:8765`.

## 3. Check it

```bash
curl http://<host>:8765/health
podman exec prismarium prismarium status --verbose
```

`prismarium status` only understands Ollama in its LLM check, so a correct setup with another
backend reports a failure there; see [suspected bugs](../../dev/suspected-bugs.md).

A literature review (`POST /review`) writes its report to `outputs/` under the working directory, `/data/outputs`
in this setup. Prismarium does not create that directory, and a review fails at its last step if it is missing, so
create it first (`podman exec prismarium mkdir -p /data/outputs`).

Open `http://<host>:8766/app` in a browser. A newly created vault is empty. Indexing and research
streams run in the background and take a long time.

## Updating

Pull the new tag, remove the container, and run it again with the same volume and config. The
data in the volume is kept.

```bash
podman pull ghcr.io/prismarium/prismarium-server:<tag>
podman rm -f prismarium
# repeat the podman run command above
```

## Upgrading from the Prisma-named release

The product, the package and the paths were renamed from Prisma to Prismarium, and nothing falls back to the old
names. An installation made before the rename keeps working only after these moves:

| Old | New |
|---|---|
| `~/.config/prisma/` (config, prompts, `model_vram_profiles.json`) | `~/.config/prismarium/` |
| `~/prisma-vault` (the default vault) | `~/prismarium-vault`, or keep the old directory and set `vault_root` in the config |
| `PRISMA_*` environment variables | `PRISMARIUM_*` |
| `prisma` command | `prismarium` |
| image `ghcr.io/cservinl/prisma` | `ghcr.io/prismarium/prismarium-server` |

Move the configuration **and** the vault together, or point `vault_root` at the old vault. A new configuration with
the default vault opens an empty `~/prismarium-vault`, and the old notes stay where they were.

In a container, pulling the new image against an old volume gives the same empty start, because the paths inside the
volume are still the old ones. Stop and remove the container, rename inside the volume, then run it again with the new
image and the renamed variables (the volume can keep the name `prisma-data`):

```bash
podman stop prisma && podman rm prisma
podman run --rm -v prisma-data:/data --entrypoint sh ghcr.io/prismarium/prismarium-server:<tag> -c \
  'mv /data/.config/prisma /data/.config/prismarium; mv /data/prisma-vault /data/prismarium-vault'
```

Then repeat the run command from [step 2](#2-run) with `ghcr.io/prismarium/prismarium-server:<tag>` and any
`PRISMA_*` variable renamed. Alternatively keep `/data/prisma-vault` and set `vault_root = "/data/prisma-vault"` in the
config.

Two things are not migrated:

- Chat transcripts written in the old Markdown format, from before chats were stored as `.sess` files. Convert them
  with `prisma migrate-chats-to-sess --apply` on the old release **before** upgrading. The new release's command does
  not skip them: it reports success but merges each assistant reply into the user turn, because its reader matches the
  renamed markers.
- Browser settings stored under the old `prisma-settings` key are not read; set them again in the UI.

The desktop app has its own note: see its README.

## Kubernetes

The maintainer runs the image on Kubernetes with the chart `charts/prismarium-dev` in
[CServinL/charts](https://github.com/CServinL/charts). It is configured for that cluster and is
not a general-purpose chart.

## Clients

**Browser or PWA, any OS.** Open `http://<host>:8766/app`. On Android and iOS, use "Add to home
screen". Service workers, and so offline use, need HTTPS everywhere except `localhost`; see
[Deployment models](deployment-models.md).

**Desktop app, Linux.** The desktop app keeps a synced local copy of your vault. Set the server
hostname and the API and web ports (`8765`, `8766`) in its settings. Download the AppImage from
the releases of [prismarium-desktop](https://github.com/Prismarium/prismarium-desktop) when one is
published, or build it from source — see [Development setup](../../dev/setup.md).

## Zotero

Zotero is optional. See [Zotero](../using/zotero.md) for the API key and the configuration.
