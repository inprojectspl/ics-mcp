<div align="center">

<a href="https://github.com/inprojectspl/ics">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-lockup-white.svg">
    <img src="docs/images/logo-lockup.svg" alt="ICS" height="64">
  </picture>
</a>

## ics-mcp

### Connect your AI assistant to ICS, with your own permissions

An [MCP](https://modelcontextprotocol.io) server that lets Claude, Cursor and any other MCP
client read, write, version and share documents in
[ICS (Internal Content Sharing)](https://github.com/inprojectspl/ics), a self-hosted platform for
sharing team documents.

[![License: MIT](https://img.shields.io/badge/license-MIT-2563eb?style=flat-square)](./LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab?style=flat-square&logo=python&logoColor=white)](./pyproject.toml)
[![MCP 2025-11-25](https://img.shields.io/badge/MCP-2025--11--25-ff5500?style=flat-square)](https://modelcontextprotocol.io/specification/2025-11-25)
[![FastMCP 3](https://img.shields.io/badge/FastMCP-3.x-111827?style=flat-square)](https://gofastmcp.com)
[![75 tools](https://img.shields.io/badge/tools-75-059669?style=flat-square)](#tools)

[User guide](https://inprojectspl.github.io/ics-mcp/) ·
[Quick start](#quick-start) ·
[Configuration](#configuration) ·
[Tools](#tools) ·
[HTTP mode](#http-mode) ·
[ChatGPT](docs/guide/chatgpt.md) ·
[Security](#security-model) ·
[Development](#development)

</div>

<br>

> **You:** List my pinned notes in the Architecture project, show the latest diff of adr-007
> and share it with an SSO link that expires on Friday.
>
> **Assistant:** *calls `ics_assets_list`, `ics_asset_diff` and `ics_share_create_link`, then
> answers with the diff and the new link.*

## Highlights

- **Acts as you, never more.** Every tool call is a request to the ICS user-level API with the
  signed-in user's OAuth token. No shared service account and no administration tools; an
  administrator's token still carries that administrator's access.
- **75 tools with full MCP annotations** for discovery, reading, Markdown and HTML writes, PDF and
  Word documents, versions, sharing, the relation graph and task context.
- **Search by words and by meaning.** `ics_assets_search` is hybrid by default on an ICS with
  search by meaning: ask in your own words, see which search found each hit and the passage that
  matched, or ask for the word search alone when you need every document with a word.
- **Safe destructive operations.** Deletes and overwrites go through a confirmation gate:
  interactive elicitation, scripted `yolo` (only when the operator allows it) or `dry_run`.
- **Two transports.** `stdio` for a local assistant with sign-in through your browser, and
  Streamable HTTP for remote clients such as claude.ai connectors.
- **Token efficient.** Compact responses cut to a size budget, outlines before full reads,
  section reads by heading, and a single call that gathers the documents of a task.
- **Standards first.** OAuth 2.1 with PKCE S256, RFC 8707 resource indicators, RFC 9728
  protected resource metadata and RS256 JWTs verified against the ICS JWKS.

## Documentation

The [user guide](https://inprojectspl.github.io/ics-mcp/) explains, for people who use ICS through an assistant,
how to connect a client and sign in, what to ask for everyday tasks, how confirmations work and
how to fix common errors. This README is the reference for tools and configuration.

For ChatGPT, follow [Connect ChatGPT to ICS](docs/guide/chatgpt.md): it covers remote HTTP,
OAuth discovery, Google Workspace sign-in, permission checks and the current file-upload limits.

## Quick start

You need a running [ICS](https://github.com/inprojectspl/ics) with `ICS_MCP_RESOURCE_URI` set (ICS
then registers the public clients `ics-mcp-stdio` and `ics-mcp-http`) and
[uv](https://docs.astral.sh/uv/).

### 1. Add the server to your MCP client

Claude Desktop (`claude_desktop_config.json`), Claude Code (`.mcp.json` or `claude mcp add`)
and Cursor (`~/.cursor/mcp.json`) all accept this shape:

```jsonc
{
  "mcpServers": {
    "ics": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/inprojectspl/ics-mcp", "ics-mcp"],
      "env": {
        "ICS_BASE_URL": "https://ics.example.com",
        "ICS_MCP_RESOURCE_URI": "https://ics.example.com/mcp"
      }
    }
  }
}
```

Pin a tag or a commit for reproducible setups, for example
`git+https://github.com/inprojectspl/ics-mcp@<tag>`. Restart the client after editing its
configuration.

### 2. Ask your assistant about ICS

The first tool call opens your browser at the ICS sign-in and consent screen. After you approve,
the tokens are stored in the OS keyring and the call continues. That's it.

<details>
<summary><b>Other ways to install</b></summary>

<br>

**From a local checkout**

```bash
git clone https://github.com/inprojectspl/ics-mcp && cd ics-mcp
uv sync
uv run ics-mcp
```

In a client configuration use `"command": "uv"` with
`"args": ["--directory", "/path/to/ics-mcp", "run", "ics-mcp"]`.

**PyPI** is planned but not published yet.

</details>

## Configuration

Every setting is an environment variable, see [`ics_mcp/config.py`](./ics_mcp/config.py) and
[`.env.example`](./.env.example).

<details>
<summary><b>All variables</b></summary>

<br>

| Variable | Default | Meaning |
|---|---|---|
| `ICS_BASE_URL` | `http://ics.localhost` | Address the server uses to reach ICS. Can be an internal address in HTTP deployments; JWKS is fetched from here. |
| `ICS_MCP_RESOURCE_URI` | `http://ics.localhost/mcp` | Canonical URI of this MCP server. Must match `ICS_MCP_RESOURCE_URI` on the ICS side: tokens carry it as `aud` (RFC 8707). Required in HTTP mode. |
| `ICS_MCP_OAUTH_CLIENT_ID` | `ics-mcp-stdio` | Public PKCE client registered in ICS. |
| `ICS_MCP_OAUTH_ISSUER` | same as `ICS_BASE_URL` | Public ICS URL, the `iss` of its tokens. Set it when `ICS_BASE_URL` is internal. |
| `ICS_MCP_TRANSPORT` | `stdio` | `stdio` or `http`. |
| `ICS_MCP_HTTP_HOST` | `127.0.0.1` | HTTP bind address. |
| `ICS_MCP_HTTP_PORT` | `8765` | HTTP port. |
| `ICS_MCP_STATELESS` | `false` | Stateless HTTP for several replicas, see [HTTP mode](#http-mode). |
| `ICS_MCP_EXTRA_ORIGINS` | empty | Comma-separated browser origins allowed besides the server's own. |
| `ICS_MCP_KEYRING_SERVICE` | `ics-mcp` | Keyring service name. Use different names to keep several token profiles. |
| `ICS_MCP_TOKEN_FALLBACK_PATH` | platform data dir, `credentials.json` (`credentials-<service>.json` for another keyring service) | Token file used when no OS keyring is available. |
| `ICS_MCP_DEFAULT_CONFIRM` | `interactive` | Initial confirm mode: `interactive`, `yolo` or `dry_run` (`ask` is a legacy alias of `interactive`). |
| `ICS_MCP_ALLOW_YOLO` | `false` | Whether the model may switch its own session to `yolo`. |
| `ICS_MCP_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, ... |
| `ICS_MCP_MAX_UPLOAD_BYTES` | `104857600` (100 MiB) | Upload size cap, checked before files are read into memory. |
| `ICS_MCP_MAX_UPLOAD_FILES` | `500` | Maximum number of files in one upload. |
| `ICS_MCP_RESPONSE_MAX_CHARS` | `8000` | Response size budget for text payloads. |
| `ICS_MCP_HTTP_TIMEOUT_READ` | `30` | Read timeout for ICS requests, in seconds. |
| `ICS_MCP_HTTP_TIMEOUT_WRITE` | `300` | Write timeout for ICS requests (uploads), in seconds. |

</details>

## Signing in (stdio)

```mermaid
sequenceDiagram
  participant A as Assistant
  participant M as ics-mcp
  participant B as Browser
  participant I as ICS
  A->>M: first tool call
  M->>B: open /api/auth/oauth/authorize (PKCE, resource)
  B->>I: sign in and approve
  I->>M: redirect to 127.0.0.1 callback with a code
  M->>I: exchange the code for tokens
  M->>M: store tokens in the OS keyring
  M->>I: the original request, as you
  M-->>A: result
```

- The loopback callback binds to `127.0.0.1` on a random port and checks `Host` and `state`.
  The flow times out after 5 minutes.
- Access tokens are RS256 JWTs; refresh tokens rotate. On a `401` the server refreshes once and
  retries without the assistant noticing. Reusing a rotated refresh token revokes the whole
  token family in ICS.
- Tokens are stored in the macOS Keychain, Windows Credential Manager or libsecret under service
  `ics-mcp`, account `default`.
- **Headless environments** (no `$DISPLAY` or `$BROWSER`, and `CI` or `ICS_MCP_FORCE_HEADLESS`
  set): no browser opens and no loopback callback runs, so the tool returns `auth_required` with
  the `authorization_url` and the sign-in cannot finish there. Sign in on a machine with a
  browser, or run the server in [HTTP mode](#http-mode).
- **Signing out**: delete the keyring entry (see [Troubleshooting](#troubleshooting)). The
  refresh token on the ICS side expires on its own (30 days by default).

## HTTP mode

With `ICS_MCP_TRANSPORT=http` the server speaks Streamable HTTP on `/mcp`, for remote clients
such as claude.ai connectors:

```bash
ICS_MCP_TRANSPORT=http \
ICS_BASE_URL=http://backend:8000 \
ICS_MCP_OAUTH_ISSUER=https://ics.example.com \
ICS_MCP_RESOURCE_URI=https://mcp.ics.example.com/mcp \
ICS_MCP_HTTP_HOST=0.0.0.0 \
uvx --from git+https://github.com/inprojectspl/ics-mcp ics-mcp
```

- A request without a valid bearer token gets `401` with a `WWW-Authenticate` header pointing at
  the RFC 9728 metadata, which names ICS as the authorization server, so clients run the OAuth
  flow against ICS on their own.
- Tokens are verified against the ICS JWKS (signature, issuer, audience, expiry), and every call
  to ICS carries the caller's own token. The server keeps no shared token store.
- `content_path` arguments are refused, and a request whose `Origin` is neither the server's own
  nor in `ICS_MCP_EXTRA_ORIGINS` gets `403`.
- `GET /health` returns `{status, version, protocol_version}` without calling ICS.
- Sessions and their confirm mode live in process memory. For several replicas set
  `ICS_MCP_STATELESS=true`; the confirm mode then falls back to `ICS_MCP_DEFAULT_CONFIRM`.

Run it behind a TLS-terminating reverse proxy that does not buffer `text/event-stream`.
[`deploy/`](./deploy) has a Dockerfile, a compose snippet, an example Caddyfile and a
[deployment guide](./deploy/README.md).

For a custom ChatGPT connection, see the [ChatGPT guide](docs/guide/chatgpt.md). Before connecting,
check the public discovery routes without signing in or calling any tools:

```bash
uv run python scripts/check_remote.py \
  --mcp-url https://mcp.ics.example.com/mcp \
  --issuer https://ics.example.com
```

## Tools

75 tools. Every one declares all four MCP annotations (`readOnlyHint`, `destructiveHint`,
`idempotentHint`, `openWorldHint`) and returns structured content. Documents are addressed by
`slug_or_id` (a slug or a UUID), except `ics_asset_undelete` and `ics_asset_purge`, which work on
the trash and need the UUID from `ics_trash_list`.
`ics_help` returns longer guides to the assistant.

| Group | Tools |
|---|---|
| Session and help | `ics_help`, `ics_whoami`, `ics_session_set_mode`, `ics_session_status` |
| Discovery | `ics_assets_list`, `ics_assets_search`, `ics_asset_meta`, `ics_asset_list_files`, `ics_asset_outline`, `ics_projects_list`, `ics_shares_list` |
| Projects | `ics_project_create`, `ics_project_members` |
| Read | `ics_asset_read`, `ics_asset_ocr`, `ics_asset_read_rendered`, `ics_asset_versions`, `ics_asset_diff`, `ics_share_resolve`, `ics_publication_get` |
| Write Markdown | `ics_asset_create_md`, `ics_asset_create_collection`, `ics_asset_rename`, `ics_asset_update_content`, `ics_asset_add_file`, `ics_asset_create_empty_file`, `ics_asset_move_file`, `ics_asset_delete_file`, `ics_asset_pin`, `ics_asset_set_tags` |
| Archive and trash | `ics_asset_archive`, `ics_asset_delete`, `ics_trash_list`, `ics_asset_undelete`, `ics_asset_purge` |
| HTML bundles | `ics_asset_create_html`, `ics_asset_html_replace_bundle`, `ics_asset_html_security_review` |
| PDF and Word | `ics_asset_create_document`, `ics_asset_replace_document` |
| Metadata | `ics_doc_types`, `ics_asset_set_meta` |
| Relation graph | `ics_asset_relations`, `ics_relation_add`, `ics_relation_update`, `ics_relation_remove`, `ics_graph_neighbourhood`, `ics_asset_rescan_relations` |
| Tasks | `ics_task_context`, `ics_task_link`, `ics_task_unlink`, `ics_asset_external_refs`, `ics_project_links`, `ics_project_links_set` |
| Versions | `ics_asset_new_version`, `ics_asset_restore_version` |
| Sharing | `ics_share_create_link`, `ics_share_grant_user`, `ics_share_revoke` |
| Micro-applications | `ics_microapp_contract`, `ics_microapp_plan`, `ics_microapp_from_page`, `ics_microapp_apply`, `ics_microapp_status`, `ics_microapp_control`, `ics_microapp_logs`, `ics_microapp_access`, `ics_microapp_access_set`, `ics_sheets_inspect`, `ics_sheets_link`, `ics_sheets_unlink`, `ics_sheets_status`, `ics_sheets_preview`, `ics_sheets_apply` |

Tools that take file content accept inline content or `content_path`, a local path the server
reads from disk (stdio only), which keeps large files out of the model's context.

<details>
<summary><b>Full tool reference</b></summary>

<br>

**Session and help**

| Tool | Purpose |
|---|---|
| `ics_help(topic?)` | Guides: `overview`, `workflows`, `tools`, `tool-selection`, `confirm`, `auth`, `graph`, `task-context`, `micro-applications`. |
| `ics_whoami()` | The signed-in user, scope and client. |
| `ics_session_set_mode(mode)` | Confirm mode for this session: `interactive`, `yolo`, `dry_run`. |
| `ics_session_status()` | Current mode, server and protocol versions. |

**Discovery**

| Tool | Purpose |
|---|---|
| `ics_assets_list(kind?, project_id?, pinned?, shared_with_me?, owned?, tag?, doc_type?, freshness?, updated_since?, touched_since?, q?, limit?, cursor?)` | Paginated list with filters, 20 per page by default and cut to the response limit. Compact items carry the summary preview, document type, freshness, maintainer, successor and estimated tokens. `updated_since` means a content change, `touched_since` any change. The cheapest first step. |
| `ics_assets_search(q, kind?, project_id?, doc_type?, tag?, freshness?, limit?, offset?, detail?, match?, mode?)` | Search in Markdown content, PDF text and converted Word/ODF documents, hybrid by default (words and meaning together); `mode="keyword"` is the word search alone, for a complete listing of the documents that have a word. Word search: all words, accent-insensitive prefixes and quoted phrases; `match="any"` for broad matching in keyword mode (sent without `mode`, it selects keyword). Continue with `next_offset`, including size-limited pages. Compact hits like `ics_assets_list` with plain-text snippets (`line`, or `page` for PDF); `detail="full"` returns the ICS hit with id, score and highlights. `mode="hybrid"`, the default, adds a search by meaning (needs ICS with ADR-0036, an older ICS answers with the word search; its word search always requires every word, so `match` has no effect): hits found by meaning carry `passages` (the best excerpt with `path`, `lines`, `anchor`, `page`, `format` and `version`, as `ics_asset_read` takes them), every hit carries `found_by` (`words`, `meaning` or `both`: the search that returned it) and a passage its `distance` from the question, the page carries `semantic` (`ready`, `partial`, `off` or `error`), and the result is the best of both searches, not every match. |
| `ics_asset_set_semantic_index(slug_or_id, enabled, confirm?)` | Take one document out of the search by meaning (`enabled=false`: ICS deletes its passages and vectors and sends no more of its text to the embedding provider; it is still found by words) or back (`enabled=true`: indexed again). Owner of the document or of its project, or an administrator. Switching off is destructive and asks; switching on does not. |
| `ics_asset_meta(slug_or_id)` | Metadata only, with the full summary. |
| `ics_asset_list_files(slug_or_id, version?)` | Files of a collection or bundle, optionally of an older version; a micro-application's package (publishers only). |
| `ics_asset_outline(slug_or_id, wait?, edges?, max_level?, offset?)` | Structure (headings with `line`, `end_line` and `anchor`, files, wikilink graph) without content; outgoing relations with `edges=true`. |
| `ics_projects_list()` | Projects visible to the user. |
| `ics_project_create(name, description?)` | New project owned by the user. Not idempotent. |
| `ics_project_members(project)` | People of a project: email, name, role, member or invited. |
| `ics_shares_list(slug_or_id)` | Share links and user grants of a document. |

**Micro-applications** (ICS `ics.microapp/v1alpha1`, needs ICS with micro-applications enabled)

| Tool | Purpose |
|---|---|
| `ics_microapp_contract(section?, part?)` | The build standard: manifest JSON Schema, handler SDK types, browser SDK, a working template, limits, errors, management API; large sections come in parts under one `contract_hash`. |
| `ics_microapp_plan(files? \| package_dir?, asset_id?, project_id?)` | Checks a complete package and binds it to a digest without changing the running app; diagnostics name file, pointer and code. |
| `ics_microapp_from_page(page_path, title, document_markdown?, connect?, asset_id?)` | Plans a finished page (an `.html` file or a folder) as an app without data that everyone who opens it reads; `warnings` names requests to undeclared hosts (stdio). |
| `ics_microapp_apply(plan_id, digest, expected_generation, idempotency_key?, confirm?)` | Publishes exactly the planned package and returns a durable `operation_id`; the same key returns the same operation. Needs `app.publish`. |
| `ics_microapp_status(asset_id? \| operation_id?, q?, state?, offset?, limit?)` | Operation progress, app state (desired state, runtime, release, data) or the list; never wakes an app. |
| `ics_microapp_control(asset_id, action, expected_generation, idempotency_key?, confirm?)` | `enable`, `suspend`, `sleep`, `restart`; no data is deleted. Needs `app.control`. |
| `ics_microapp_logs(asset_id, cursor?, limit?)` | Redacted application, publication and control logs. |
| `ics_microapp_access(asset_id)` | The app's roles, every permission of the active release with its label and what it unlocks, who can open the app in which roles. Needs `app.access.manage`. |
| `ics_microapp_access_set(asset_id, roles?, permissions?, user_email? \| project_id?, can_open?, confirm?)` | Sets exactly these roles (and single permissions) for a person or project and lets the person open the app, in one idempotent call. |
| `ics_sheets_inspect(spreadsheet, tab?)` | Reads a Google spreadsheet with your connected Google account: every tab with its id and headers, groups of tabs with the same headers, and per column of one tab a proposed field name and type, fill rate, uniqueness, formulas and samples, to build an app around the file as it is. |
| `ics_sheets_link(slug_or_id, spreadsheet, mappings, account_mode?, paused?, auto_sync?, expected_revision?)` | Links an app to a spreadsheet file: one mapping per collection, each with one tab or several tabs of one kind of record, every field to its header and owner side; rows are matched by `key_field` or by content, the sheet needs no id column. |
| `ics_sheets_unlink(slug_or_id, confirm?)` | Removes the whole link; records and sheet stay, agreed values and sync history go. |
| `ics_sheets_status(slug_or_id, operation_id?, check?)` | The app's Google Sheets link, account mode, your Google account and recent syncs; `check=True` settles an `uncertain` sheet write by reading the cells back. |
| `ics_sheets_preview(slug_or_id)` | What one sync of the linked file would change, each change with its collection, tab and row: imports, exports, new rows, conflicts with their decision keys, skipped rows. |
| `ics_sheets_apply(slug_or_id, operation_id, decisions?, confirm?)` | Applies a preview of yours to the app and the sheet; after a 503 the same call resumes it. Needs `app.control`. |

**Read**

| Tool | Purpose |
|---|---|
| `ics_asset_read(slug_or_id, path?, anchor?, lines?, encoding?, format?, max_lines?, version?, cursor?)` | File content: a line range, one section by heading `anchor` (`ics://asset/<slug>#<anchor>` works too) or an older version. A PDF reads as Markdown with one `## Page N` section per page, a Word/ODF document as its converted Markdown, a micro-application as its own view with the records, then its data (`path='data/<collection>'` + `cursor` for more). |
| `ics_asset_ocr(slug_or_id, request?)` | OCR state of a scanned PDF (queued, running, done, failed); `request=True` queues OCR of the current version or retries it. |
| `ics_asset_read_rendered(slug_or_id, version?)` | Rendered HTML. Expensive; prefer `ics_asset_read`. |
| `ics_asset_versions(slug_or_id)` | Version history with authors. |
| `ics_publication_get(publication, project_id?)` | Read a committed publication receipt by its original caller-persisted identity and project scope. A missing receipt leaves the outcome unknown. |
| `ics_asset_diff(slug_or_id, v1, v2, path?)` | Diff between two versions. |
| `ics_share_resolve(share_link, password?, path?, lines?)` | Read a document from a share link or token. |

**Write: Markdown**

| Tool | Purpose |
|---|---|
| `ics_asset_create_md(title, content? \| content_path?, share_mode?, project_id?, tags?, doc_type?, summary?)` | New single Markdown document. |
| `ics_asset_create_collection(title, files, entry_path?, share_mode?, project_id?, tags?, doc_type?, summary?)` | New Markdown collection. Reports progress. |
| `ics_asset_rename(slug_or_id, title)` | Change the title; the slug stays. |
| `ics_asset_update_content(slug_or_id, content? \| content_path?, path?, confirm?)` | Replace a file's content as a new version. Destructive. |
| `ics_asset_add_file(slug_or_id, path, content? \| content_path?)` | Add a file to a collection. |
| `ics_asset_create_empty_file(slug_or_id, path, change_note?)` | Add an empty file to a collection. |
| `ics_asset_move_file(slug_or_id, from_path, to_path, confirm?)` | Move or rename a file in a collection. Destructive. |
| `ics_asset_delete_file(slug_or_id, path, confirm?)` | Delete a file from a collection. Destructive. |
| `ics_asset_pin(slug_or_id, pinned?)` | Pin, or with `pinned=false` unpin. |
| `ics_asset_set_tags(slug_or_id, tags)` | Replace the tag list. |

**Archive and trash** (ICS ADR-0029; owner or project owner)

| Tool | Purpose |
|---|---|
| `ics_asset_archive(slug_or_id, archived?)` | Into the archive: left out of lists and search (`archive=` in `ics_assets_list` and `ics_assets_search` shows it), still opens by link and share. `archived=false` brings it back. |
| `ics_asset_delete(slug_or_id, confirm?)` | Move a document to the trash. Destructive. |
| `ics_trash_list(project_id?, limit?, offset?)` | The trash: `id`, `deleted_at`, `deleted_by`, `purge_at`. |
| `ics_asset_undelete(asset_id)` | Back from the trash (UUID only). Links and per-person shares are not restored. |
| `ics_asset_purge(asset_id, confirm?)` | Delete from the trash for good. Destructive. |

**Write: HTML bundles**

| Tool | Purpose |
|---|---|
| `ics_asset_create_html(title, entry_path, files, share_mode?, project_id?, tags?, doc_type?, summary?)` | Upload a bundle; each file has `path` and one of `content_text`, `content_base64` or `content_path`. ICS scans it for security issues. The result has `image_warnings`: images without a description, with a generic one, or that no page uses (advisory, never an error). |
| `ics_asset_html_replace_bundle(slug_or_id, entry_path, files, confirm?)` | Replace the whole bundle as a new version. Destructive. The result has the same `image_warnings`. |
| `ics_asset_html_security_review(slug_or_id)` | Security scan status and findings. |

**Write: PDF and Word/ODF documents**

| Tool | Purpose |
|---|---|
| `ics_asset_create_document(file_path, title?, share_mode?, project_id?, tags?, doc_type?, summary?)` | Upload a local `.pdf` (becomes `pdf_doc`, text extracted, scanned pages through OCR) or `.docx`, `.odt`, `.doc` (becomes `office_doc`, converted to Markdown). ICS scans the file for scripts, launch actions, macros and remote templates. stdio only. |
| `ics_asset_replace_document(slug_or_id, file_path, confirm?)` | Upload a new file as the next version of a `pdf_doc` or `office_doc`. Destructive; history is kept. |

**Document metadata**

| Tool | Purpose |
|---|---|
| `ics_doc_types()` | Document types for `doc_type`: key, label, agent hint, default review interval. |
| `ics_asset_set_meta(slug_or_id, summary?, doc_type?, maintainer_email?, review_due_at?, language?, properties?, project_id?)` | Change metadata without a new version, or move the asset to a project; `""` clears a field. |

**Relation graph**

| Tool | Purpose |
|---|---|
| `ics_asset_relations(slug_or_id, types?, direction?, detail?)` | Relations as compact `[from, type, to, {id, ...}]` edges plus the other ends by slug. |
| `ics_relation_add(source, target, relation_type, target_path?, target_anchor?, note?, confirm?)` | Record a typed relation: `derived_from`, `supersedes`, `depends_on`, `part_of`, `references`, `relates_to`, `duplicates`, `contradicts`. Goes through the confirmation gate. |
| `ics_relation_update(relation_id, note?, refresh_target_version?)` | Change the note, or mark a changed target as checked. |
| `ics_relation_remove(relation_id, confirm?)` | Delete a relation. Destructive. |
| `ics_graph_neighbourhood(slug_or_id, depth?, types?, direction?, max_nodes?, detail?)` | Nodes and `[from, type, to]` edges around a document (depth up to 3), with metadata to decide where to go next; `skipped` counts edges of types left out. |
| `ics_asset_rescan_relations(slug_or_id)` | Extract links to ICS documents from the current content again and record them as `references` edges. Needs editor. |

**Tasks**

| Tool | Purpose |
|---|---|
| `ics_task_context(wp, project?, ancestors?, system?, scope?, depth?, budget_tokens?, include?)` | The documents of one task in one call: required, linked, inherited from ancestors, project key documents and graph neighbours, ordered and cut to `budget_tokens`. |
| `ics_task_link(slug_or_id, wp, role, system?, project?, required?, path?, pinned_version?, note?, label?)` | Link a document to an OpenProject work package or a Project Standard node as `context`, `deliverable` or `reference`. |
| `ics_task_unlink(ref_id, confirm?)` | Delete a task link. Destructive. |
| `ics_asset_external_refs(slug_or_id)` | Tasks a document is linked to. |
| `ics_project_links(project_slug)` | External projects mapped to an ICS project, and its key documents. |
| `ics_project_links_set(project_slug, set_external?, key_documents?, confirm?)` | Replace them (owner). Destructive; `[]` clears a list and needs `confirm=true` even in `yolo`. |

**Versions**

| Tool | Purpose |
|---|---|
| `ics_asset_new_version(slug_or_id, files, entry_path?, change_note?, confirm?)` | New version replacing the whole file set. Destructive. |
| `ics_asset_restore_version(slug_or_id, version, confirm?)` | Make an older version current again. Destructive; history is kept. |

**Sharing**

| Tool | Purpose |
|---|---|
| `ics_share_create_link(slug_or_id, mode, password?, allowed_emails?, expires_at?, max_views?, app_roles?, app_permissions?, confirm?)` | Create a link: `org_sso`, `password`, `public` or `magic_email`. `public` needs confirmation. A micro-application link names the app roles it gives. |
| `ics_share_grant_user(slug_or_id, email, role)` | Grant a user `editor` or `viewer` access. For a micro-application this only opens it; give app roles with `ics_microapp_access_set`. |
| `ics_share_revoke(share_id? \| slug_or_id + user_id, confirm?)` | Disable a share link or revoke a user grant permanently. Destructive. |

</details>

## Confirmations and destructive operations

Operations that delete or replace content, add or remove relations, unlink tasks, replace
project links, create a `public` share link or create a document with `share_mode="public"` go
through a confirmation gate. The session mode
decides what happens:

| Mode | Behaviour |
|---|---|
| `interactive` (default) | The client asks the user through MCP elicitation. A client without elicitation gets `confirm_required`, with a hint to pass `confirm=true` after asking the user. |
| `yolo` | No questions, for scripted or scheduled agents. The model can switch to `yolo` only when the operator set `ICS_MCP_ALLOW_YOLO=true` or `ICS_MCP_DEFAULT_CONFIRM=yolo`, so an injected instruction cannot turn confirmations off. |
| `dry_run` | Destructive tools return a preview of what they would do and send nothing to ICS. |

The per-call `confirm` argument always wins: `confirm=true` runs without asking,
`confirm=false` refuses in every mode, and an omitted `confirm` follows the session mode.

## Resources and prompts

| Resource | Content |
|---|---|
| `ics://index` | The first page of the user's documents. |
| `ics://asset/{slug}` | Metadata plus content (single Markdown) or outline (collection, bundle). |
| `ics://asset/{slug}/outline` | The outline only. |
| `ics://asset/{slug}/file/{path}` | One file of a collection as text. |
| `ics://asset/{slug}@v{version}` | An earlier version: its content or its file list. |
| `ics://asset/{slug}@v{version}/file/{path}` | One file of an earlier version as text. |
| `ics://project/{slug}` | Project metadata and its documents. |

| Prompt | Workflow |
|---|---|
| `share_with_team(asset_slug, mode, password_hint?)` | Create a share link and suggest how to send it. |
| `summarize_collection(slug, max_files?)` | Outline, pick files, read them, summarize. |
| `migrate_to_collection(source_slug, new_title, first_filename)` | Turn a single Markdown document into a collection. |

## Rate limits and retries

### Publication receipts

`ics_asset_create_html` accepts `payload.publication`; the whole-version tools
`ics_asset_new_version`, `ics_asset_html_replace_bundle` and
`ics_asset_replace_document` accept `publication` alongside a required
`expected_version`. The identity is supplied and persisted by the caller:

```json
{"id":"publication-42","order_id":"delivery-17","role":"acceptance-report"}
```

These fields match the ICS backend's publication contract. The MCP server never
generates a key. Initial Markdown/collection/document creation, per-file writes
and restore do not support publication identities.

A keyed mutation is confirmed only after reading its matching durable backend
receipt. The tool adds `publication_receipt` and returns the receipt's `version`,
including for HTML creation whose original backend response has no version.
That version may be older than the asset's current version. Calls without
`publication` keep their existing request and response shape.

After a timeout or gateway error the error retains its code and includes
`data.outcome: "unknown"`, the original `publication` and `project_id`.
Read `ics_publication_get` with exactly those values and the same principal.
Missing receipts are inconclusive; do not mint a new key or blindly repeat the
write. An explicit replay of the same semantic payload is a caller decision,
never an automatic POST retry after a transport/gateway failure. The existing
429 policy below remains unchanged. Changed payloads under the same identity return
`publication_conflict`; stale new writes return `version_conflict`.

This needs an ICS backend implementing publication receipts. An older backend that ignores
`publication` may still apply a write: a `201` without a matching receipt returns
`publication_unconfirmed` with outcome `unknown` and the known POST result.
Deleting an asset consumes its publication key; read/replay refusal does not
authorize recreating it with a fresh key.

Run the real HTTP contract smoke with an existing backend checkout and its
installed test environment:

```bash
bash scripts/test-publication-backend.sh /path/to/ics
```

It creates its own PostgreSQL/Redis containers, loopback backend, synthetic OAuth
principal and temporary storage. It exercises HTML creation/replay, historical
HTML replacement, Markdown/PDF replacement and receipt lookup after a discarded
real POST acknowledgement. Only its own containers and anonymous volumes are
removed. Ordinary `scripts/test.sh` tests remain hermetic; office multipart
forwarding is also covered there.

### HTTP retry policy

ics-mcp assumes no limits of its own and reacts to what ICS answers:

- `429` is retried up to 3 times, waiting as long as `Retry-After` says (at most 30 s per
  wait, 1 s without the header), for every method, since ICS did not process the request. When
  the retries run out the tool returns `rate_limited`.
- `502`, `503` and `504` are retried with growing delays only for `GET`, `HEAD` and `OPTIONS`.
  Writes that fail this way go back to the assistant at once, because ICS may have applied them.

For bulk work, page through `ics_assets_list` with `cursor` and filter there, and replace many
files in one `ics_asset_new_version` call instead of many `ics_asset_update_content` calls.

## Security model

- **Scope of access**: exactly what the signed-in user can do in ICS (own documents, documents
  shared with them, their projects), and nothing more. Tokens are never returned to the
  assistant; `ics_whoami` shows only the client, scope and audience.
- **Audience binding (RFC 8707)**: tokens are issued for this server's resource URI; in HTTP
  mode tokens with another `aud` are rejected.
- **No token passthrough**: tokens go only to ICS, which is both the authorization and the
  resource server.
- **Token storage**: the OS keyring first. The fallback file is created with mode `0600` and
  obfuscated with Fernet using a key derived from the host and user ID, which protects against
  accidental reading, not against code running as the same user.
- **HTTP transport**: `Origin` validation as the MCP spec requires, and `content_path` disabled.
- **Logs**: always on stderr (stdout carries the stdio protocol) and never with tokens; a test
  enforces it.

Please report vulnerabilities privately as described in [SECURITY.md](./SECURITY.md).

## Troubleshooting

<details>
<summary><b><code>auth_required</code> although you signed in (stdio)</b></summary>

<br>

The refresh failed or the tokens were revoked. Delete the keyring entry and call a tool again:

```bash
# macOS
security delete-generic-password -s ics-mcp -a default
# Linux (libsecret)
secret-tool clear service ics-mcp username default
# Windows
cmdkey /delete:ics-mcp
```

</details>

<details>
<summary><b><code>401</code> in HTTP mode</b></summary>

<br>

Check that `ICS_MCP_RESOURCE_URI` is identical on the ICS and the MCP side, that
`ICS_MCP_OAUTH_ISSUER` matches the `iss` of ICS tokens, and that the client supports dynamic
client registration (or use a client pre-registered in ICS).

</details>

<details>
<summary><b><code>403</code> from the loopback callback, or ICS unreachable</b></summary>

<br>

A `403` means the request did not come from `127.0.0.1` or had a wrong `state`, usually because
a proxy or VPN intercepts loopback traffic; exclude `127.0.0.1` from it. If ICS is unreachable,
check `ICS_BASE_URL` (with the scheme), that ICS is up, and firewalls or DNS.

</details>

<details>
<summary><b>Debugging and manual testing</b></summary>

<br>

Run with `ICS_MCP_LOG_LEVEL=DEBUG` and read the server's stderr (in Claude Desktop: Settings,
Developer, Open MCP Logs). The MCP Inspector lists the tools and lets you call them:

```bash
npx @modelcontextprotocol/inspector \
  -e ICS_BASE_URL=https://ics.example.com \
  -e ICS_MCP_RESOURCE_URI=https://ics.example.com/mcp \
  uvx --from git+https://github.com/inprojectspl/ics-mcp ics-mcp
```

</details>

## Development

```bash
git clone https://github.com/inprojectspl/ics-mcp && cd ics-mcp
uv sync --extra dev
uv run ruff check . && uv run ruff format --check .
uv run mypy --strict ics_mcp
uv run pytest --cov=ics_mcp --cov-fail-under=85
```

The tests mock ICS with `respx` and use an in-memory keyring, so they need neither a running
ICS nor network access. See [CONTRIBUTING.md](./CONTRIBUTING.md) for the workflow and
conventions, [CHANGELOG.md](./CHANGELOG.md) for releases and [AGENTS.md](./AGENTS.md) for notes
aimed at AI coding agents.

## License

ics-mcp is released under the [MIT License](./LICENSE). The inProjects.ai name and logo are not
covered by it, see [NOTICE](./NOTICE).

<br>

<div align="center">
  <sub>Built by</sub>
  <br>
  <a href="https://inprojects.ai">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/images/inprojects-logo-white.svg">
      <img src="docs/images/inprojects-logo.svg" alt="inProjects.ai" height="36">
    </picture>
  </a>
</div>
