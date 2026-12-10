#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$ROOT/bin"
swiftc -O "$ROOT/native/vision_ocr.swift" -o "$ROOT/bin/vision-ocr"
echo "Built $ROOT/bin/vision-ocr"
