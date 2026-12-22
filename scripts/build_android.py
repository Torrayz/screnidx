#!/usr/bin/env python3
"""Build the NexusQuant Android APK (Tauri v2 / Rust) and report checksums.

Usage:
    python scripts/build_android.py                # build release APK (arm64)
    python scripts/build_android.py --debug        # build debug APK
    python scripts/build_android.py --sync-web     # also publish dist/ to /var/www/nexusquant
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GEN_ANDROID = ROOT / "src-tauri" / "gen" / "android"
DEFAULT_SDK = Path.home() / "Android" / "Sdk"
DEFAULT_NDK = DEFAULT_SDK / "ndk" / "27.0.12077973"
WEBROOT = Path("/var/www/nexusquant")


def log(message: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[{stamp}] {message}", flush=True)


def run(command: list[str], env: dict[str, str], cwd: Path | None = None) -> None:
    log("$ " + " ".join(command))
    subprocess.run(command, cwd=cwd or ROOT, env=env, check=True)


def android_env() -> dict[str, str]:
    env = os.environ.copy()
    cargo_bin = str(Path.home() / ".cargo" / "bin")
    env["PATH"] = f"{cargo_bin}:{env.get('PATH', '')}"
    sdk = Path(env.get("ANDROID_HOME") or env.get("ANDROID_SDK_ROOT") or DEFAULT_SDK)
    env.setdefault("ANDROID_HOME", str(sdk))
    env.setdefault("ANDROID_SDK_ROOT", str(sdk))
    env.setdefault("NDK_HOME", str(Path(env.get("NDK_HOME") or DEFAULT_NDK)))
    if "JAVA_HOME" not in env and Path("/usr/lib/jvm/java-17-openjdk-amd64").exists():
        env["JAVA_HOME"] = "/usr/lib/jvm/java-17-openjdk-amd64"
    return env


def build_web(env: dict[str, str]) -> None:
    log("Building web bundle (Vite) ...")
    run(["npm", "run", "build"], env)


def sync_webroot(env: dict[str, str]) -> None:
    dist = ROOT / "dist"
    if not dist.exists():
        raise SystemExit("dist/ belum ada — jalankan build web dulu")
    log(f"Syncing dist/ -> {WEBROOT} ...")
    subprocess.run(["sudo", "-n", "mkdir", "-p", str(WEBROOT)], check=True, env=env)
    subprocess.run(
        ["sudo", "-n", "rsync", "-a", "--delete", f"{dist}/", f"{WEBROOT}/"],
        check=True,
        env=env,
    )


def build_android(env: dict[str, str], debug: bool) -> list[Path]:
    command = ["npx", "tauri", "android", "build", "--apk", "--target", "aarch64"]
    if debug:
        command.append("--debug")
    log("Building Android APK (Tauri v2 + Rust, arm64-v8a) ...")
    run(command, env)
    apk_dir = GEN_ANDROID / "app" / "build" / "outputs" / "apk"
    apks = sorted(apk_dir.rglob("*.apk"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not apks:
        raise SystemExit(f"APK tidak ditemukan di {apk_dir}")
    return apks


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debug", action="store_true", help="build debug APK")
    parser.add_argument("--sync-web", action="store_true", help="publish dist/ to nginx webroot")
    parser.add_argument("--skip-web", action="store_true", help="skip the standalone Vite build")
    args = parser.parse_args()

    env = android_env()
    if not args.skip_web:
        build_web(env)
    apks = build_android(env, args.debug)

    out_dir = ROOT / "build" / "android"
    out_dir.mkdir(parents=True, exist_ok=True)
    for apk in apks[:4]:
        target = out_dir / apk.name
        shutil.copy2(apk, target)
        log(f"APK: {target} ({target.stat().st_size / (1024 * 1024):.1f} MB)")
        log(f"SHA256: {sha256(target)}")

    if args.sync_web:
        sync_webroot(env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
