"""Mock OAuth DCR + PKCE + owner GitHub ID verification tests for remote endpoint."""
from __future__ import annotations

import asyncio
import base64
import hashlib
from pathlib import Path
import secrets
import time
from unittest.mock import patch

from fastmcp.server.auth.oauth_proxy.models import ClientCode
import httpx
from key_value.aio.stores.memory import MemoryStore

from study_materials_mcp import remote, server
from study_materials_mcp.config import StudyMcpConfig


REPO_ROOT = Path(__file__).resolve().parent.parent
OWNER_ID = 12345678
PUBLIC_URL = "https://mcp.example.com"
CALLBACK = "https://chatgpt.com/connector/oauth/local-verification"
GOOD_TOKEN = "fixture-owner"
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


def _mock_github(request: httpx.Request) -> httpx.Response:
    assert str(request.url) == "https://api.github.com/user"
    token = request.headers["Authorization"].removeprefix("Bearer ")
    if token == "fixture-revoked":
        return httpx.Response(401)
    user_id = OWNER_ID + int(token == "fixture-other-user")
    scope = "" if token == "fixture-no-scope" else "read:user"
    return httpx.Response(200, json={"id": user_id}, headers={"X-OAuth-Scopes": scope})


def test_remote_oauth_dcr_and_owner_gate():
    async def _run():
        cfg = StudyMcpConfig(
            server_name="study-materials-mcp",
            roots={
                "course": REPO_ROOT / "examples" / "demo_materials" / "course",
                "notes": REPO_ROOT / "examples" / "demo_materials" / "notes",
            },
            default_roots=("course", "notes"),
        )
        with patch.object(server, "CONFIG", cfg):
            verifier = remote.OwnerVerifier(
                owner_github_id=OWNER_ID,
                scope="read:user",
                transport=httpx.MockTransport(_mock_github),
            )
            assert await verifier.verify_token(GOOD_TOKEN)
            for rejected in ("fixture-other-user", "fixture-no-scope", "fixture-revoked"):
                assert await verifier.verify_token(rejected) is None

            app = remote.build_app(
                "fixture-client-id",
                "fixture-client-secret-for-tests",
                owner_github_id=OWNER_ID,
                public_url=PUBLIC_URL,
                verifier=verifier,
                storage=MemoryStore(),
            )
            auth = app.state.fastmcp_auth
            async with app.router.lifespan_context(app):
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app),
                    base_url=PUBLIC_URL,
                ) as client:
                    resource = await client.get("/.well-known/oauth-protected-resource/mcp")
                    discovery = await client.get("/.well-known/oauth-authorization-server")
                    assert resource.status_code == discovery.status_code == 200
                    assert resource.json()["resource"] == PUBLIC_URL + "/mcp"

                    req = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
                    assert (await client.post("/mcp", json=req, headers=MCP_HEADERS)).status_code == 401
                    assert (
                        await client.get(
                            "/.well-known/oauth-authorization-server",
                            headers={"Host": "evil.invalid"},
                        )
                    ).status_code in (400, 421)

                    reg_payload = {
                        "redirect_uris": [CALLBACK],
                        "token_endpoint_auth_method": "none",
                        "grant_types": ["authorization_code", "refresh_token"],
                        "response_types": ["code"],
                        "scope": "read:user",
                    }
                    reg = await client.post("/register", json=reg_payload)
                    assert reg.status_code == 201
                    client_id = reg.json()["client_id"]

                    bad_reg = await client.post(
                        "/register",
                        json={**reg_payload, "redirect_uris": ["https://evil.invalid/cb"]},
                    )
                    assert bad_reg.status_code >= 400

                    async def _mint(upstream_token: str) -> str:
                        verifier_text = secrets.token_urlsafe(32)
                        challenge = (
                            base64.urlsafe_b64encode(hashlib.sha256(verifier_text.encode()).digest())
                            .decode()
                            .rstrip("=")
                        )
                        code = secrets.token_urlsafe(24)
                        now = time.time()
                        await auth._code_store.put(
                            key=code,
                            value=ClientCode(
                                code=code,
                                client_id=client_id,
                                redirect_uri=CALLBACK,
                                code_challenge=challenge,
                                code_challenge_method="S256",
                                scopes=["read:user"],
                                idp_tokens={
                                    "access_token": upstream_token,
                                    "token_type": "Bearer",
                                    "expires_in": 300,
                                    "scope": "read:user",
                                },
                                expires_at=now + 30,
                                created_at=now,
                            ),
                        )
                        token_data = {
                            "grant_type": "authorization_code",
                            "code": code,
                            "client_id": client_id,
                            "redirect_uri": CALLBACK,
                            "resource": PUBLIC_URL + "/mcp",
                        }
                        refused = await client.post("/token", data={**token_data, "code_verifier": "x" * 43})
                        assert refused.status_code in (400, 401)
                        minted = await client.post("/token", data={**token_data, "code_verifier": verifier_text})
                        assert minted.status_code == 200
                        return minted.json()["access_token"]

                    good_headers = {**MCP_HEADERS, "Authorization": f"Bearer {await _mint(GOOD_TOKEN)}"}
                    other_headers = {**MCP_HEADERS, "Authorization": f"Bearer {await _mint('fixture-other-user')}"}
                    assert (await client.post("/mcp", json=req, headers=other_headers)).status_code == 401

                    listed = await client.post("/mcp", json=req, headers=good_headers)
                    assert listed.status_code == 200
                    assert len(listed.json()["result"]["tools"]) == 8

                    read = await client.post(
                        "/mcp",
                        headers=good_headers,
                        json={
                            "jsonrpc": "2.0",
                            "id": 2,
                            "method": "tools/call",
                            "params": {
                                "name": "read_pdf",
                                "arguments": {
                                    "file": "course/lectures/01_electromagnetism.pdf",
                                    "start_page": 1,
                                },
                            },
                        },
                    )
                    assert read.status_code == 200
                    assert "Faraday" in read.json()["result"]["structuredContent"]["items"][0]["text"]

    asyncio.run(_run())
