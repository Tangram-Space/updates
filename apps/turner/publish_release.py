#!/usr/bin/env python3
"""Local Turner stable publisher.

Dry-run is the default. Writes require both --apply and --authorization.
Authentication is delegated to the user's existing local `gh` session; this
script never reads or prints tokens.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

REPO = "Tangram-Space/updates"
SOURCE_REPO = "Chevosky/tuner-compact"
FEED_PATH = "feeds/turner/stable/release.json"
REQUEST_PATH = "apps/turner/release.json"
VERSION_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
TAG_RE = re.compile(r"^turner-v(\d+)\.(\d+)\.(\d+)-r(\d+)$")


class PublishError(RuntimeError):
    pass


def fail(message: str) -> None:
    raise PublishError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    if not data or len(data) > 65536:
        fail(f"Invalid metadata size: {path}")
    value = json.loads(data)
    if not isinstance(value, dict):
        fail(f"Expected object: {path}")
    return value


def validate_request(request: dict[str, Any]) -> None:
    keys = {"schema_version", "app_id", "channel", "source_repo", "source_sha", "version", "revision"}
    if set(request) != keys:
        fail("Invalid Turner release request keys.")
    if request.get("schema_version") != 1 or request.get("app_id") != "turner" or request.get("channel") != "stable":
        fail("Invalid Turner release request identity.")
    if request.get("source_repo") != SOURCE_REPO or not isinstance(request.get("source_sha"), str) or not SHA_RE.fullmatch(request["source_sha"]):
        fail("Invalid Turner source pin.")
    if not isinstance(request.get("version"), str) or not VERSION_RE.fullmatch(request["version"]):
        fail("Invalid Turner version.")
    revision = request.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or not 1 <= revision <= 999_999_999:
        fail("Invalid Turner revision.")


def validate_manifest(manifest: dict[str, Any], request: dict[str, Any]) -> tuple[str, str, str]:
    required = {
        "schema_version": 1, "app_id": "turner", "channel": "stable",
        "platform": "macos", "arch": "x86_64", "minimum_macos": "11.0",
        "bundle_id": "com.tuner.guitar.compact", "executable": "guitar-tuner-egui",
    }
    for key, expected in required.items():
        if manifest.get(key) != expected:
            fail(f"Invalid Turner manifest field: {key}")
    if manifest.get("version") != request["version"] or manifest.get("revision") != request["revision"]:
        fail("Manifest does not match pinned request.")
    tag = f"turner-v{request['version']}-r{request['revision']}"
    zip_name = f"Turner-v{request['version']}-r{request['revision']}-macos-x86_64.app.zip"
    checksum_name = zip_name + ".sha256"
    expected_url = f"https://github.com/{REPO}/releases/download/{tag}/{zip_name}"
    if manifest.get("tag") != tag or manifest.get("asset") != zip_name or manifest.get("url") != expected_url:
        fail("Manifest tag/asset/url mismatch.")
    if not isinstance(manifest.get("sha256"), str) or not DIGEST_RE.fullmatch(manifest["sha256"]):
        fail("Invalid manifest SHA-256.")
    return tag, zip_name, checksum_name


def validate_artifacts(directory: Path, request: dict[str, Any]) -> dict[str, Any]:
    manifest_path = directory / "turner-update.json"
    manifest_bytes = manifest_path.read_bytes()
    if not manifest_bytes or len(manifest_bytes) > 16384:
        fail("Invalid turner-update.json.")
    manifest = json.loads(manifest_bytes)
    if not isinstance(manifest, dict):
        fail("Invalid Turner update manifest.")
    tag, zip_name, checksum_name = validate_manifest(manifest, request)
    expected_names = sorted([zip_name, checksum_name, "turner-update.json"])
    actual_names = sorted(p.name for p in directory.iterdir())
    if actual_names != expected_names:
        fail("Artifact directory must contain exactly ZIP, checksum and manifest.")
    zip_bytes = (directory / zip_name).read_bytes()
    checksum_bytes = (directory / checksum_name).read_bytes()
    if not zip_bytes or len(zip_bytes) > 256 * 1024 * 1024:
        fail("Invalid release ZIP.")
    if digest(zip_bytes) != manifest["sha256"]:
        fail("ZIP digest does not match manifest.")
    expected_checksum = f"{manifest['sha256']}  {zip_name}\n".encode()
    if checksum_bytes != expected_checksum:
        fail("Checksum file does not match manifest.")
    return {
        "tag": tag, "zip_name": zip_name, "checksum_name": checksum_name,
        "manifest": manifest, "manifest_bytes": manifest_bytes,
        "files": {
            zip_name: zip_bytes,
            checksum_name: checksum_bytes,
            "turner-update.json": manifest_bytes,
        },
    }


def version_tuple(value: str) -> tuple[int, int, int]:
    if not VERSION_RE.fullmatch(value):
        fail(f"Invalid version: {value}")
    return tuple(int(x) for x in value.split("."))  # type: ignore[return-value]


def check_history(tag: str, request: dict[str, Any], known_tags: list[str]) -> None:
    current_version = version_tuple(request["version"])
    revision = request["revision"]
    for previous_tag in known_tags:
        if previous_tag == tag:
            continue
        match = TAG_RE.fullmatch(previous_tag)
        if not match:
            continue
        old_version = tuple(int(match.group(i)) for i in range(1, 4))
        old_revision = int(match.group(4))
        if old_revision >= revision:
            fail(f"Increase Turner revision above {previous_tag}.")
        if current_version < old_version:
            fail(f"Turner version cannot go backwards from {previous_tag}.")


def validate_feed(feed: dict[str, Any] | None, request: dict[str, Any]) -> None:
    if feed is None:
        return
    if feed.get("schema_version") != 1 or feed.get("app_id") != "turner" or feed.get("channel") != "stable":
        fail("Existing Turner feed is invalid.")
    revision = feed.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        fail("Existing Turner feed revision is invalid.")
    if request["revision"] <= revision:
        fail("New Turner revision must advance the stable feed.")


class Gh:
    def __init__(self, repo: str = REPO):
        self.repo = repo

    def _run(self, *args: str, input_bytes: bytes | None = None) -> bytes:
        cmd = ["gh", *args]
        result = subprocess.run(cmd, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", "replace").strip()
            fail(f"gh failed: {message or 'unknown error'}")
        return result.stdout

    def api_json(self, endpoint: str, method: str = "GET", fields: dict[str, str] | None = None) -> Any:
        args = ["api", endpoint, "--method", method]
        for key, value in (fields or {}).items():
            args += ["-f", f"{key}={value}"]
        out = self._run(*args)
        return json.loads(out) if out.strip() else None

    def api_bytes(self, endpoint: str) -> bytes:
        return self._run("api", endpoint, "-H", "Accept: application/vnd.github.raw+json")

    def main_sha(self) -> str:
        data = self.api_json(f"repos/{self.repo}/branches/main")
        sha = data["commit"]["sha"]
        if not SHA_RE.fullmatch(sha):
            fail("Invalid main SHA from GitHub.")
        return sha

    def file_sha(self, path: str, ref: str) -> str | None:
        try:
            data = self.api_json(f"repos/{self.repo}/contents/{path}?ref={ref}")
        except PublishError as exc:
            if "HTTP 404" in str(exc) or "Not Found" in str(exc):
                return None
            raise
        sha = data.get("sha")
        if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            fail(f"Cannot read blob lease for {path}.")
        return sha

    def list_tags_and_releases(self) -> tuple[list[str], list[dict[str, Any]]]:
        tags = self.api_json(f"repos/{self.repo}/tags?per_page=100") or []
        releases = self.api_json(f"repos/{self.repo}/releases?per_page=100") or []
        names = [row["name"] for row in tags] + [row["tag_name"] for row in releases]
        return names, releases

    def release_assets(self, release_id: int) -> list[dict[str, Any]]:
        return self.api_json(f"repos/{self.repo}/releases/{release_id}/assets?per_page=100") or []


def verify_existing_release(gh: Gh, release: dict[str, Any], files: dict[str, bytes]) -> None:
    if release.get("draft") or release.get("prerelease"):
        fail("Existing Turner release is draft/prerelease.")
    assets = gh.release_assets(int(release["id"]))
    if len(assets) != len(files):
        fail("Existing Turner release has incomplete assets.")
    for name, data in files.items():
        matches = [a for a in assets if a.get("name") == name]
        if len(matches) != 1 or matches[0].get("state") != "uploaded" or matches[0].get("size") != len(data):
            fail(f"Existing release asset mismatch: {name}")
        remote_digest = matches[0].get("digest")
        if remote_digest is not None and remote_digest != "sha256:" + digest(data):
            fail(f"Existing release digest mismatch: {name}")


def inspect(directory: Path, request_path: Path, feed_path: Path, gh: Gh | None = None) -> dict[str, Any]:
    request = load_json(request_path)
    validate_request(request)
    artifacts = validate_artifacts(directory, request)
    feed = load_json(feed_path) if feed_path.exists() else None
    validate_feed(feed, request)
    result = {
        "request": request,
        "tag": artifacts["tag"],
        "files": sorted(artifacts["files"]),
        "feed_revision": None if feed is None else feed["revision"],
        "would_publish": True,
    }
    if gh is not None:
        main_sha = gh.main_sha()
        feed_sha = gh.file_sha(FEED_PATH, main_sha)
        tags, releases = gh.list_tags_and_releases()
        check_history(artifacts["tag"], request, tags)
        existing = [r for r in releases if r.get("tag_name") == artifacts["tag"]]
        if existing:
            if len(existing) != 1:
                fail("Duplicate Turner release tag.")
            verify_existing_release(gh, existing[0], artifacts["files"])
            result["would_publish"] = False
            result["resume_feed_only"] = True
        result["main_sha"] = main_sha
        result["feed_blob_sha"] = feed_sha
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("artifact_directory", type=Path)
    parser.add_argument("--request", type=Path, default=Path(REQUEST_PATH))
    parser.add_argument("--feed", type=Path, default=Path(FEED_PATH))
    parser.add_argument("--check-remote", action="store_true", help="Read GitHub state using the existing gh session.")
    parser.add_argument("--apply", action="store_true", help="Reserved for an explicitly authorized publication.")
    parser.add_argument("--authorization", help="Direction authorization reference required with --apply.")
    args = parser.parse_args()
    if args.apply:
        if not args.authorization or not args.authorization.strip():
            fail("--apply requires --authorization.")
        fail("Publication write step is intentionally disabled until its simulated transaction suite is accepted.")
    result = inspect(args.artifact_directory, args.request, args.feed, Gh() if args.check_remote else None)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (PublishError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
