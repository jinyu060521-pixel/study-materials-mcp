"""Optional helper to provision a dedicated Cloudflare Tunnel for the MCP endpoint."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
from uuid import UUID


def find_cloudflared(explicit: Path | None) -> str:
    if explicit:
        return str(explicit)
    which = shutil.which("cloudflared")
    if not which:
        raise SystemExit("cloudflared binary not found in PATH; install it or pass --cloudflared.")
    return which


def tunnels(binary: str, name: str) -> list[dict]:
    output = subprocess.run(
        [binary, "tunnel", "list", "--name", name, "--output", "json"],
        capture_output=True, check=True, text=True,
    )
    matching = [item for item in (json.loads(output.stdout) or []) if item["name"] == name]
    if len(matching) > 1:
        raise RuntimeError(f"Multiple tunnels share name {name!r}.")
    return matching


def main() -> None:
    parser = argparse.ArgumentParser(description="Provision a single-hostname Cloudflare Tunnel.")
    parser.add_argument("--hostname", required=True, help="Public hostname, e.g. mcp.example.com")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--tunnel-name", default="study-materials-mcp")
    parser.add_argument("--state-dir", type=Path, default=Path(".runtime/cloudflared"))
    parser.add_argument("--cloudflared", type=Path)
    args = parser.parse_args()

    binary = find_cloudflared(args.cloudflared)
    state_dir = args.state_dir.resolve()
    state_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    credentials = state_dir / "credentials.json"
    config_file = state_dir / "config.json"

    matching = tunnels(binary, args.tunnel_name)
    if not matching:
        if credentials.exists():
            raise RuntimeError("Refusing to reuse dangling credentials without matching tunnel.")
        subprocess.run(
            [binary, "tunnel", "create", "--credentials-file", str(credentials), args.tunnel_name],
            check=True, stdout=subprocess.DEVNULL,
        )
        matching = tunnels(binary, args.tunnel_name)
    if len(matching) != 1 or not credentials.is_file():
        raise RuntimeError("Tunnel or credentials missing after creation.")

    tunnel_id = str(UUID(matching[0]["id"]))
    credentials.chmod(0o600)
    config = {
        "tunnel": tunnel_id,
        "credentials-file": str(credentials),
        "ingress": [
            {
                "hostname": args.hostname,
                "service": f"http://127.0.0.1:{args.port}",
                "originRequest": {"httpHostHeader": args.hostname},
            },
            {"service": "http_status:404"},
        ],
    }
    staged = config_file.with_suffix(".tmp")
    staged.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    staged.chmod(0o600)
    staged.replace(config_file)
    config_file.chmod(0o600)
    subprocess.run([binary, "tunnel", "--config", str(config_file), "ingress", "validate"], check=True)
    subprocess.run([binary, "tunnel", "route", "dns", tunnel_id, args.hostname], check=True)
    print(f"Configured {args.hostname} -> http://127.0.0.1:{args.port}")


if __name__ == "__main__":
    main()
