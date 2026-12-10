"""Configuration loader for study-materials-mcp."""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import sys


REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_EXTENSIONS = frozenset({".pdf", ".pptx", ".md"})
DEFAULT_CHATGPT_REDIRECTS = (
    "https://chatgpt.com/connector/oauth/*",
    "https://chatgpt.com/connector_platform_oauth_redirect",
)


@dataclass(frozen=True)
class RemoteConfig:
    public_url: str = "https://mcp.example.com"
    port: int = 8766
    github_scope: str = "read:user"
    allowed_redirect_uris: tuple[str, ...] = DEFAULT_CHATGPT_REDIRECTS
    signing_key_path: Path = field(default_factory=lambda: REPO_ROOT / ".runtime" / "oauth-signing-key")


@dataclass(frozen=True)
class StudyMcpConfig:
    server_name: str
    roots: dict[str, Path]
    default_roots: tuple[str, ...]
    allowed_subdirs: dict[str, tuple[str, ...]] = field(default_factory=dict)
    selected_files: dict[str, tuple[str, ...]] = field(default_factory=dict)
    extensions: frozenset[str] = DEFAULT_EXTENSIONS
    vision_ocr_bin: Path | None = None
    remote: RemoteConfig = field(default_factory=RemoteConfig)


def _resolve_path(raw: str, base_dir: Path) -> Path:
    expanded = Path(raw).expanduser()
    if expanded.is_absolute():
        return expanded.resolve()
    return (base_dir / expanded).resolve()


def default_vision_ocr_path(base_dir: Path | None = None) -> Path | None:
    env_bin = os.environ.get("STUDY_MCP_VISION_OCR", "").strip()
    if env_bin:
        return Path(env_bin).expanduser().resolve()
    candidates = []
    if base_dir is not None:
        candidates.append((base_dir / "bin" / "vision-ocr").resolve())
    candidates.extend([
        (Path.cwd() / "bin" / "vision-ocr").resolve(),
        (REPO_ROOT / "bin" / "vision-ocr").resolve(),
    ])
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[-1] if sys.platform == "darwin" else None


def find_config_path(explicit: Path | str | None = None) -> Path | None:
    if explicit:
        return Path(explicit).expanduser().resolve()
    env_path = os.environ.get("STUDY_MCP_CONFIG", "").strip()
    if env_path:
        return Path(env_path).expanduser().resolve()
    for candidate in (Path.cwd() / "config.json", REPO_ROOT / "config.json"):
        if candidate.is_file():
            return candidate.resolve()
    return None


def default_config() -> StudyMcpConfig:
    demo_base = (REPO_ROOT / "examples" / "demo_materials").resolve()
    return StudyMcpConfig(
        server_name="study-materials-mcp",
        roots={
            "course": (demo_base / "course").resolve(),
            "notes": (demo_base / "notes").resolve(),
        },
        default_roots=("course", "notes"),
        allowed_subdirs={},
        selected_files={},
        extensions=DEFAULT_EXTENSIONS,
        vision_ocr_bin=default_vision_ocr_path(REPO_ROOT),
        remote=RemoteConfig(),
    )


def load_config(explicit: Path | str | None = None) -> StudyMcpConfig:
    path = find_config_path(explicit)
    if path is None:
        return default_config()
    raw = json.loads(path.read_text(encoding="utf-8"))
    base_dir = path.parent
    roots = {
        str(name): _resolve_path(str(target), base_dir)
        for name, target in (raw.get("roots") or {}).items()
    }
    default_roots = tuple(raw.get("default_roots") or roots.keys())
    allowed_subdirs = {
        str(name): tuple(str(sub).strip("/") for sub in subdirs)
        for name, subdirs in (raw.get("allowed_subdirs") or {}).items()
    }
    selected_files = {
        str(name): tuple(str(rel).lstrip("/") for rel in files)
        for name, files in (raw.get("selected_files") or {}).items()
    }
    raw_ext = raw.get("extensions")
    extensions = frozenset(ext.lower() for ext in raw_ext) if raw_ext else DEFAULT_EXTENSIONS
    raw_ocr = raw.get("vision_ocr_bin")
    vision_ocr_bin = (
        _resolve_path(os.environ["STUDY_MCP_VISION_OCR"], Path.cwd())
        if os.environ.get("STUDY_MCP_VISION_OCR", "").strip()
        else (_resolve_path(str(raw_ocr), base_dir) if raw_ocr else default_vision_ocr_path(base_dir))
    )
    remote_raw = raw.get("remote") or {}
    signing_raw = os.environ.get("STUDY_MCP_SIGNING_KEY_PATH") or remote_raw.get("signing_key_path")
    signing_key_path = (
        _resolve_path(str(signing_raw), base_dir)
        if signing_raw
        else (REPO_ROOT / ".runtime" / "oauth-signing-key").resolve()
    )
    remote = RemoteConfig(
        public_url=(os.environ.get("STUDY_MCP_PUBLIC_URL") or remote_raw.get("public_url") or "https://mcp.example.com").rstrip("/"),
        port=int(os.environ.get("STUDY_MCP_PORT") or remote_raw.get("port") or 8766),
        github_scope=str(remote_raw.get("github_scope") or "read:user"),
        allowed_redirect_uris=tuple(remote_raw.get("allowed_redirect_uris") or DEFAULT_CHATGPT_REDIRECTS),
        signing_key_path=signing_key_path,
    )
    return StudyMcpConfig(
        server_name=str(raw.get("server_name") or "study-materials-mcp"),
        roots=roots,
        default_roots=default_roots,
        allowed_subdirs=allowed_subdirs,
        selected_files=selected_files,
        extensions=extensions,
        vision_ocr_bin=vision_ocr_bin,
        remote=remote,
    )
