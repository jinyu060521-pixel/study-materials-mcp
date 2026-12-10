"""Integration tests for path isolation, stdio MCP tools, Vision OCR, and loopback HTTPS."""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from study_materials_mcp import server
from study_materials_mcp.config import StudyMcpConfig


REPO_ROOT = Path(__file__).resolve().parent.parent


async def _call(session: ClientSession, name: str, **args):
    result = await session.call_tool(name, args)
    assert not result.isError, (name, args, result.content[0].text)
    return result.structuredContent


def _self_signed_cert(directory: Path) -> tuple[Path, Path]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(private_key, hashes.SHA256())
    )
    cert = directory / "cert.pem"
    key = directory / "key.pem"
    cert.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert, key


def test_path_boundaries_and_allowlists():
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        course = root / "course"
        notes = root / "notes"
        outside = root / "outside"
        (course / "lectures").mkdir(parents=True)
        notes.mkdir()
        outside.mkdir()

        secret = outside / "secret.md"
        secret.write_text("outside", encoding="utf-8")
        (course / "regular.md").write_text("root note", encoding="utf-8")
        (course / "lectures" / "ch1.md").write_text("chapter 1", encoding="utf-8")
        (course / "symlink.md").symlink_to(secret)
        (course / "escape_dir").symlink_to(outside, target_is_directory=True)
        (course / "hardlink.md").hardlink_to(secret)
        os.mkfifo(course / "pipe.md")
        (course / ".hidden.md").write_text("hidden", encoding="utf-8")
        (notes / "public.md").write_text("allowed note", encoding="utf-8")

        cfg = StudyMcpConfig(
            server_name="test-mcp",
            roots={"course": course, "notes": notes},
            default_roots=("course", "notes"),
            allowed_subdirs={"course": ("", "lectures", "escape_dir")},
        )
        with patch.object(server, "CONFIG", cfg):
            assert server.read_bytes("course/regular.md") == b"root note"
            assert server.read_bytes("notes/public.md") == b"allowed note"
            files, unavailable = server.scoped_files("course")
            assert files == ["course/lectures/ch1.md", "course/regular.md"]
            assert unavailable == ["course/escape_dir"]

            for bad_id in (
                "/outside/secret.md",
                "course/../outside/secret.md",
                "course/%2e%2e/secret.md",
                "course/symlink.md",
                "course/escape_dir/secret.md",
                "course/hardlink.md",
                "course/pipe.md",
                "course/.hidden.md",
                "course/unlisted_dir/file.md",
                "unknown/public.md",
            ):
                try:
                    server.read_bytes(bad_id)
                except ValueError:
                    continue
                raise AssertionError(f"Expected denial for {bad_id}")


def test_stdio_tools_and_vision_ocr():
    async def _run():
        env = {
            **os.environ,
            "PYTHONPATH": str(REPO_ROOT / "src"),
            "STUDY_MCP_CONFIG": str(REPO_ROOT / "config.example.json"),
        }
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "study_materials_mcp.server", "stdio"],
            env=env,
        )
        async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert len(tools) == 8
            assert all(t.annotations.readOnlyHint for t in tools)

            roots = await _call(client, "list_directory", directory="")
            assert {item["path"] for item in roots["entries"]} == {"course", "notes"}

            files = await _call(client, "list_files")
            assert files["total"] == 4 and not files["unavailable"]

            pdf_hits = await _call(client, "search_content", query="Lenz's Law", limit=1)
            assert pdf_hits["hits"][0]["page"] == 1
            assert pdf_hits["hits"][0]["file"] == "course/lectures/01_electromagnetism.pdf"

            pdf_page = await _call(client, "read_pdf", file="course/lectures/01_electromagnetism.pdf", start_page=3)
            assert pdf_page["total_pages"] == 3
            assert "0.5 * L * I^2" in pdf_page["items"][0]["text"]

            slides = await _call(client, "read_pptx", file="course/summary_slides.pptx", start_slide=2)
            assert slides["total_slides"] == 2
            assert "Energy Density" in slides["items"][0]["text"]

            md = await _call(client, "read_markdown", file="notes/study_notes.md", start_line=1, count=5)
            assert md["items"][0]["line"] == 1 and len(md["items"]) == 5

            image_res = await client.call_tool(
                "view_pdf_page",
                {"file": "course/exams/01_scanned_practice.pdf", "page": 1},
            )
            assert not image_res.isError and image_res.content[0].mimeType == "image/jpeg"

            ocr_bin = REPO_ROOT / "bin" / "vision-ocr"
            if sys.platform == "darwin" and ocr_bin.is_file():
                scanned = await _call(
                    client,
                    "read_pdf",
                    file="course/exams/01_scanned_practice.pdf",
                    start_page=1,
                    ocr="auto",
                )
                assert scanned["items"][0]["method"] == "ocr"
                assert "Faraday" in scanned["items"][0]["text"]

            denied = await client.call_tool("read_markdown", {"file": "notes/../secret.md"})
            assert denied.isError

    asyncio.run(_run())


def test_loopback_http_security_and_mcp_call():
    async def _run():
        with tempfile.TemporaryDirectory() as tmp:
            cert, key = _self_signed_cert(Path(tmp))
            ssl_ctx = ssl.create_default_context(cafile=str(cert))
            token = secrets.token_urlsafe(32)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]

            url = f"https://127.0.0.1:{port}/mcp"
            env = {
                **os.environ,
                "PYTHONPATH": str(REPO_ROOT / "src"),
                "STUDY_MCP_CONFIG": str(REPO_ROOT / "config.example.json"),
                "STUDY_MCP_TOKEN": token,
            }
            proc = subprocess.Popen(
                [
                    sys.executable, "-m", "study_materials_mcp.server", "http",
                    "--port", str(port), "--tls-cert", str(cert), "--tls-key", str(key),
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                async with httpx.AsyncClient(trust_env=False, verify=ssl_ctx) as client:
                    for _ in range(80):
                        try:
                            missing = await client.get(url)
                            break
                        except httpx.ConnectError:
                            assert proc.poll() is None, "HTTP server exited prematurely"
                            await asyncio.sleep(0.05)
                    else:
                        raise AssertionError("HTTP server did not start in time")

                    assert missing.status_code == 401
                    assert (await client.get(url, headers={"Authorization": "Bearer wrong"})).status_code == 401
                    headers = {
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json, text/event-stream",
                    }
                    assert (await client.get(url, headers={**headers, "Origin": "https://evil.invalid"})).status_code == 403
                    assert (await client.get(url, headers={**headers, "Host": "evil.invalid"})).status_code == 421

                async with httpx.AsyncClient(headers=headers, trust_env=False, verify=ssl_ctx) as client:
                    async with streamable_http_client(url, http_client=client) as (reader, writer, _):
                        async with ClientSession(reader, writer) as session:
                            await session.initialize()
                            found = await _call(session, "search_files", query="electromagnetism")
                            assert found["total"] == 1
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()

    asyncio.run(_run())
