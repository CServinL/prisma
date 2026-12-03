# Zotero

Zotero stays your reference library. Prismarium adds papers to it, searches it, and can import items
into the vault. Zotero is optional: without it Prismarium runs, but streams have nowhere to save
papers.

Prismarium talks to Zotero only through its **Web API** (`api.zotero.org`), for reads and writes.
There is no integration with the Zotero desktop application.

## Set up

1. Create an API key with read and write access at <https://www.zotero.org/settings/keys/new>.
2. Find your numeric user ID at <https://www.zotero.org/settings/keys>.
3. Put them in the config. Prefer environment variables, which keep the key out of the file:

```toml
[sources.zotero]
enabled = true                         # not consulted by the server; the credentials decide
api_key_env = "ZOTERO_API_KEY"         # takes priority over api_key
library_id_env = "ZOTERO_LIBRARY_ID"   # takes priority over library_id
library_type = "user"                  # "user" | "group"
```

To write them in the file instead, use `api_key = "…"` and `library_id = "…"`.

Prismarium uses Zotero whenever both an API key and a library ID resolve. `enabled` does not switch it on or
off for streams, search or import: `prismarium status` prints it, and the review's auto-save, which cannot
currently be enabled, is the only other reader. If you name an environment variable that is
not set, the server starts anyway, logs a warning, and treats Zotero as not configured.

Check the connection with `prismarium status` or `GET /zotero/status`, which reports whether the
configured library is reachable with these credentials.

## What Prismarium does with it

- **Research streams** create one collection per stream and add relevant papers to it. Papers
  are saved without tags. See [Research Streams](streams.md).
- **Chat** can search your library with its `zotero_search` tool.
- **Import** (`POST /zotero/import/{key}`) turns a library item into a Source in the vault.
- **Duplicate cleanup** finds duplicates across the library and deletes the extra copies; see
  [Features](features.md#duplicate-detection).

The API also exposes `GET /zotero/status`, `GET /zotero/collections`, `GET /zotero/stats` and
`GET /zotero/items`.

## When Zotero is unreachable

Writes need a reachable Zotero library. Prismarium does not currently queue writes made while it is
unreachable and retry them later. `POST /zotero/sync-pending` replays a local queue file
(`pending_writes.json` in the server's `data/` directory), but nothing fills that queue today.
See [suspected bugs](../../dev/suspected-bugs.md).
