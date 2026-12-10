# study-materials-mcp

Read-only, local-first **Model Context Protocol (MCP)** server for searching course folders and reading **PDF pages**, **PPTX slides**, and **Markdown lines** with exact physical citations, optional **macOS Vision OCR**, and optional **GitHub OAuth DCR** remote exposure behind Cloudflare Tunnel.

## Why This Exists

Generic filesystem MCP servers treat files as flat blobs. When studying from multi-page lecture slides, scanned exam papers, and Markdown course notes, you usually need three guarantees:

1. **Exact provenance**: cite `page` (1-based PDF physical page), `slide` (1-based PPTX slide), or `line` (1-based Markdown line), and inspect original rasterized pages (`view_pdf_page`) to verify formulas or diagrams.
2. **Scanned PDF support without cloud uploads**: run local macOS Apple Vision OCR (`zh-Hans` + `en-US`) on image-only pages via a tiny native Swift helper.
3. **Fail-closed security boundary**: traverse allowlisted directories with `os.open(..., O_NOFOLLOW | O_DIRECTORY)` per path component, reject symlinks/hardlinks/FIFOs (`st_nlink == 1`), enforce Bearer authentication / TLS on loopback HTTP, and lock optional remote access to a single immutable numeric GitHub user ID.

## Provided Tools (All Read-Only)

| Tool | Purpose |
| --- | --- |
| `list_directory` | Browse configured roots (`directory=""` lists root names) and immediate children |
| `list_files` | List allowlisted `.pdf`, `.pptx`, and `.md` files plus any `unavailable` branches |
| `search_files` | Filter filenames by normalized (`NFKC`, case-folded) substring |
| `search_content` | Search text across PDFs, PPTX tables/frames, and Markdown lines with pagination cursors |
| `read_pdf` | Read physical PDF pages with `ocr="off" \| "auto" \| "force"` and character offsets |
| `view_pdf_page` | Return an original PDF page rendered as JPEG for formula/diagram verification |
| `read_pptx` | Read text frames and grouped shapes/tables by 1-based slide index |
| `read_markdown` | Read Markdown lines verbatim without following Obsidian `[[links]]` |

## Quick Start

### 1. Try the Bundled Demo First (Zero Configuration)

The repository already ships with `config.example.json` pointing to synthetic lecture slides, scanned exam PDFs, PPTX decks, and Markdown notes under `examples/demo_materials/`.

Install dependencies (Python `>=3.11`) and immediately search `"Faraday"` across the bundled materials to see exact PDF `page`, PPTX `slide`, and Markdown `line` hits:

```bash
uv venv
uv pip install -e ".[remote,dev]"

.venv/bin/python scripts/quick_demo.py Faraday
```

All commands below invoke `.venv/bin/python` and `.venv/bin/pytest` directly (activating `.venv` first is optional).

*(macOS only, optional)* Compile the local Apple Vision OCR helper so scanned pages in `examples/demo_materials/course/exams/01_scanned_practice.pdf` become searchable too:

```bash
bash scripts/build_ocr.sh
```

### 2. Point to Your Own Course Folders & Notes

Copy `config.example.json` to `config.json` (gitignored) and customize your directories:

```json
{
  "server_name": "study-materials-mcp",
  "roots": {
    "course": "~/Courses/Physics",
    "notes": "~/Documents/ObsidianVault"
  },
  "default_roots": ["course", "notes"],
  "allowed_subdirs": {
    "course": ["", "lectures", "exams"]
  },
  "extensions": [".pdf", ".pptx", ".md"],
  "vision_ocr_bin": "./bin/vision-ocr"
}
```

- `roots`: Named root prefixes mapped to local directories (`~` and relative paths supported).
- `default_roots`: Roots searched when `directory=""`.
- `allowed_subdirs`: Optional allowlist of subdirectories per root. Roots omitted here allow recursive read-only browsing within that root.
- `selected_files`: Optional explicit file list per root when in default scope.

### 3. Run Locally (`stdio` or Loopback `https`)

**Stdio (Claude Desktop / Codex / MCP Inspector):**

```bash
.venv/bin/python -m study_materials_mcp.server stdio --config config.json
```

Example MCP client registration:

```json
{
  "mcpServers": {
    "study-materials": {
      "command": "/path/to/.venv/bin/python",
      "args": ["-m", "study_materials_mcp.server", "stdio", "--config", "/path/to/config.json"]
    }
  }
}
```

**Loopback HTTPS with Bearer Token:**

```bash
export STUDY_MCP_TOKEN="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
.venv/bin/python -m study_materials_mcp.server http \
  --config config.json --port 8765 --tls-cert cert.pem --tls-key key.pem
```

## Optional Remote Access (ChatGPT Connector + Cloudflare Tunnel + GitHub OAuth)

If you want to connect your local library from a remote web client such as ChatGPT:

1. Create a **GitHub OAuth App** with callback URL `https://<your-domain>/auth/callback`.
2. Optionally provision a dedicated single-hostname Cloudflare Tunnel:

   ```bash
   .venv/bin/python scripts/configure_cloudflare.py --hostname mcp.example.com --port 8766
   ```

3. Start the authenticated remote server bound only to `127.0.0.1`:

   ```bash
   export STUDY_MCP_PUBLIC_URL="https://mcp.example.com"
   export STUDY_MCP_OWNER_GITHUB_ID="12345678"
   export STUDY_MCP_GITHUB_CLIENT_ID="..."
   export STUDY_MCP_GITHUB_CLIENT_SECRET="..."
   .venv/bin/python -m study_materials_mcp.remote --config config.json
   ```

Every incoming request is verified by FastMCP's OAuth Proxy with PKCE (`S256`), `TrustedHostMiddleware`, and `OwnerVerifier`, which queries `https://api.github.com/user` and accepts only your configured immutable numeric `id`.

## Running Tests

```bash
bash scripts/build_ocr.sh   # optional on macOS to enable live Vision OCR test
.venv/bin/pytest -v
```

Tests verify allowlist enforcement, symlink/hardlink/FIFO/traversal rejection, `stdio` MCP tool calls, macOS Vision OCR on a synthetic rasterized PDF, loopback HTTPS certificate/Bearer/Host/Origin checks, and mock GitHub OAuth DCR + PKCE token exchange.

## License

[Apache-2.0](LICENSE)
