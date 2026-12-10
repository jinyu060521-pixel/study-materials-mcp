"""Optional authenticated remote endpoint with GitHub OAuth DCR for ChatGPT/remote clients."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import secrets
from urllib.parse import urlparse

from fastmcp import FastMCP
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.auth.oauth_proxy import OAuthProxy
from fastmcp.utilities.types import Image
import httpx
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from study_materials_mcp import server
from study_materials_mcp.config import load_config


class OwnerVerifier(TokenVerifier):
    """Verify upstream GitHub user token against a configured immutable numeric GitHub user ID."""

    def __init__(self, owner_github_id: int, scope: str = "read:user", transport=None):
        super().__init__(required_scopes=[scope])
        self.owner_github_id = owner_github_id
        self.scope = scope
        self.transport = transport

    async def verify_token(self, token: str) -> AccessToken | None:
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
        }
        try:
            async with httpx.AsyncClient(timeout=8, transport=self.transport) as client:
                response = await client.get("https://api.github.com/user", headers=headers)
                if response.status_code != 200:
                    return None
                profile = response.json()
        except (httpx.HTTPError, ValueError):
            return None
        if not isinstance(profile, dict) or profile.get("id") != self.owner_github_id:
            return None
        granted = {scope.strip() for scope in response.headers.get("X-OAuth-Scopes", "").split(",")}
        if self.scope not in granted:
            return None
        return AccessToken(
            token=token,
            client_id=str(self.owner_github_id),
            scopes=[self.scope],
            claims={"sub": str(self.owner_github_id)},
        )


def view_pdf_page(file: server.FileId, page: server.Positive = 1) -> Image:
    """Render an original numbered PDF page to verify scans, diagrams, and formulas."""
    return Image(data=server.view_pdf_page(file, page).data, format="jpeg")


def persistent_signing_key(path: Path) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
            stream.write(secrets.token_urlsafe(48).encode("ascii"))
    except FileExistsError:
        pass
    path.chmod(0o600)
    return path.read_bytes()


def build_app(
    client_id: str,
    client_secret: str,
    *,
    owner_github_id: int,
    public_url: str | None = None,
    verifier: TokenVerifier | None = None,
    storage=None,
):
    cfg = server.CONFIG
    resolved_url = (public_url or cfg.remote.public_url).rstrip("/")
    parsed = urlparse(resolved_url)
    public_host = parsed.netloc
    if not public_host:
        raise ValueError("public_url must include a scheme and hostname.")

    auth = OAuthProxy(
        upstream_authorization_endpoint="https://github.com/login/oauth/authorize",
        upstream_token_endpoint="https://github.com/login/oauth/access_token",
        upstream_client_id=client_id,
        upstream_client_secret=client_secret,
        base_url=resolved_url,
        token_verifier=(
            verifier
            if verifier is not None
            else OwnerVerifier(owner_github_id=owner_github_id, scope=cfg.remote.github_scope)
        ),
        client_storage=storage,
        jwt_signing_key=persistent_signing_key(cfg.remote.signing_key_path) if storage is None else None,
        allowed_client_redirect_uris=list(cfg.remote.allowed_redirect_uris),
        valid_scopes=[cfg.remote.github_scope],
        token_endpoint_auth_method="client_secret_post",
        forward_resource=False,
        fastmcp_access_token_expiry_seconds=3600,
        require_authorization_consent=True,
        enable_cimd=False,
    )
    remote = FastMCP(f"{cfg.server_name}-remote", auth=auth, instructions=server.INSTRUCTIONS)
    metadata = {"securitySchemes": [{"type": "oauth2", "scopes": [cfg.remote.github_scope]}]}
    for handler in (
        server.list_directory,
        server.list_files,
        server.search_files,
        server.search_content,
        server.read_pdf,
        view_pdf_page,
        server.read_pptx,
        server.read_markdown,
    ):
        remote.tool(handler, annotations=server.READ_ONLY, meta=metadata)
    return remote.http_app(
        path="/mcp",
        stateless_http=True,
        json_response=True,
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=[public_host])],
        host_origin_protection=True,
        allowed_hosts=[public_host],
        allowed_origins=[resolved_url, "https://chatgpt.com"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run remote GitHub-OAuth MCP endpoint behind Cloudflare Tunnel.")
    parser.add_argument("--config", type=Path, help="Path to config JSON.")
    args = parser.parse_args()
    if args.config:
        server.configure(load_config(args.config))

    owner_raw = os.environ.get("STUDY_MCP_OWNER_GITHUB_ID", "").strip()
    if not owner_raw.isdigit():
        raise SystemExit("STUDY_MCP_OWNER_GITHUB_ID (numeric GitHub user ID) is required.")
    github_id = os.environ.pop("STUDY_MCP_GITHUB_CLIENT_ID", "").strip()
    github_secret = os.environ.pop("STUDY_MCP_GITHUB_CLIENT_SECRET", "").strip()
    if not (github_id and github_secret):
        raise SystemExit("STUDY_MCP_GITHUB_CLIENT_ID and STUDY_MCP_GITHUB_CLIENT_SECRET are required.")

    app = build_app(github_id, github_secret, owner_github_id=int(owner_raw))
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=server.CONFIG.remote.port,
        access_log=False,
        proxy_headers=False,
        server_header=False,
        limit_concurrency=20,
    )


if __name__ == "__main__":
    main()
