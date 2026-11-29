#!/usr/bin/env python3
"""Fail-closed local Turner stable publisher.

Dry-run is the default. Publication requires --apply plus a non-empty
--authorization reference. Authentication is delegated to the user's existing
local gh session; this script never reads or prints tokens.
"""
from __future__ import annotations
import argparse
import base64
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
    expected = {"schema_version", "app_id", "channel", "source_repo",
                "source_sha", "version", "revision"}
    if set(request) != expected:
        fail("Invalid Turner release request keys.")
    if request["schema_version"] != 1 or request["app_id"] != "turner" or request["channel"] != "stable":
        fail("Invalid Turner release request identity.")
    if request["source_repo"] != SOURCE_REPO or not isinstance(request["source_sha"], str) \
            or not SHA_RE.fullmatch(request["source_sha"]):
        fail("Invalid Turner source pin.")
    if not isinstance(request["version"], str) or not VERSION_RE.fullmatch(request["version"]):
        fail("Invalid Turner version.")
    revision = request["revision"]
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
    if not directory.is_dir() or directory.is_symlink():
        fail("Artifact directory must be a real directory.")
    manifest_path = directory / "turner-update.json"
    if manifest_path.is_symlink():
        fail("Manifest cannot be a symlink.")
    manifest_bytes = manifest_path.read_bytes()
    if not manifest_bytes or len(manifest_bytes) > 16384:
        fail("Invalid turner-update.json.")
    manifest = json.loads(manifest_bytes)
    if not isinstance(manifest, dict):
        fail("Invalid Turner update manifest.")
    tag, zip_name, checksum_name = validate_manifest(manifest, request)
    expected_names = sorted([zip_name, checksum_name, "turner-update.json"])
    entries = list(directory.iterdir())
    if sorted(p.name for p in entries) != expected_names or any(not p.is_file() or p.is_symlink() for p in entries):
        fail("Artifact directory must contain exactly three regular files.")
    zip_bytes = (directory / zip_name).read_bytes()
    checksum_bytes = (directory / checksum_name).read_bytes()
    if not zip_bytes or len(zip_bytes) > 256 * 1024 * 1024:
        fail("Invalid release ZIP.")
    if len(checksum_bytes) > 1024 or digest(zip_bytes) != manifest["sha256"]:
        fail("ZIP digest does not match manifest.")
    if checksum_bytes != f"{manifest['sha256']}  {zip_name}\n".encode():
        fail("Checksum file does not match manifest.")
    return {
        "tag": tag, "zip_name": zip_name, "checksum_name": checksum_name,
        "manifest": manifest, "manifest_bytes": manifest_bytes,
        "files": {
            zip_name: zip_bytes,
            checksum_name: checksum_bytes,
            "turner-update.json": manifest_bytes,
        },
        "paths": {
            zip_name: directory / zip_name,
            checksum_name: directory / checksum_name,
            "turner-update.json": manifest_path,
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


def validate_feed(feed: dict[str, Any] | None) -> None:
    if feed is None:
        return
    if feed.get("schema_version") != 1 or feed.get("app_id") != "turner" or feed.get("channel") != "stable":
        fail("Existing Turner feed is invalid.")
    revision = feed.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        fail("Existing Turner feed revision is invalid.")


def publication_relation(feed: dict[str, Any] | None, manifest: dict[str, Any]) -> str:
    validate_feed(feed)
    if feed is None:
        return "advance"
    old = int(feed["revision"])
    new = int(manifest["revision"])
    if new < old:
        fail("Turner revision cannot go backwards from the stable feed.")
    if new == old:
        if feed == manifest:
            return "current"
        fail("Stable feed has the same revision with different content.")
    return "advance"


class Gh:
    def __init__(self, repo: str = REPO):
        self.repo = repo

    def _run(self, *args: str, input_bytes: bytes | None = None) -> bytes:
        result = subprocess.run(["gh", *args], input=input_bytes,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode != 0:
            message = result.stderr.decode("utf-8", "replace").strip()
            fail(f"gh failed: {message or 'unknown error'}")
        return result.stdout

    def api_json(self, endpoint: str, method: str = "GET",
                 payload: dict[str, Any] | None = None) -> Any:
        args = ["api", endpoint, "--method", method]
        data = None
        if payload is not None:
            args += ["--input", "-"]
            data = json.dumps(payload, separators=(",", ":")).encode()
        out = self._run(*args, input_bytes=data)
        return json.loads(out) if out.strip() else None

    def main_sha(self) -> str:
        data = self.api_json(f"repos/{self.repo}/branches/main")
        sha = data["commit"]["sha"]
        if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            fail("Invalid main SHA from GitHub.")
        return sha

    def file_record(self, path: str, ref: str) -> tuple[str, bytes] | None:
        try:
            data = self.api_json(f"repos/{self.repo}/contents/{path}?ref={ref}")
        except PublishError as exc:
            if "404" in str(exc) or "Not Found" in str(exc):
                return None
            raise
        if data.get("type") != "file" or data.get("encoding") != "base64":
            fail(f"Cannot read repository file: {path}")
        sha = data.get("sha")
        if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            fail(f"Invalid blob lease for {path}.")
        try:
            raw = base64.b64decode(data["content"], validate=True)
        except Exception as exc:
            raise PublishError(f"Invalid base64 for {path}.") from exc
        return sha, raw

    def list_tags_and_releases(self) -> tuple[list[str], list[dict[str, Any]]]:
        tags = self.api_json(f"repos/{self.repo}/tags?per_page=100") or []
        releases = self.api_json(f"repos/{self.repo}/releases?per_page=100") or []
        names = [row["name"] for row in tags] + [row["tag_name"] for row in releases]
        return names, releases

    def tag_commit(self, tag: str) -> str:
        data = self.api_json(f"repos/{self.repo}/git/ref/tags/{tag}")
        obj = data.get("object", {})
        if obj.get("type") != "commit" or not SHA_RE.fullmatch(str(obj.get("sha", ""))):
            fail("Existing Turner tag is not a direct commit ref.")
        return obj["sha"]

    def create_tag(self, tag: str, sha: str) -> None:
        self.api_json(f"repos/{self.repo}/git/refs", "POST",
                      {"ref": f"refs/tags/{tag}", "sha": sha})

    def create_draft_release(self, tag: str, sha: str, request: dict[str, Any],
                             zip_name: str) -> dict[str, Any]:
        body = "\n\n".join([
            "Afinador para Mac Intel, macOS Big Sur 11.0 o posterior.",
            f"Descargá **{zip_name}**. El SHA-256 y el manifest acompañan al paquete verificado.",
            f"Fuente: https://github.com/{request['source_repo']}/commit/{request['source_sha']}",
            f"Solicitud de publicación: {sha}.",
        ])
        release = self.api_json(f"repos/{self.repo}/releases", "POST", {
            "tag_name": tag, "target_commitish": sha,
            "name": f"Turner {request['version']} · revisión {request['revision']}",
            "body": body, "draft": True, "prerelease": False, "make_latest": "false",
        })
        if not release.get("draft") or release.get("tag_name") != tag:
            fail("GitHub did not return the expected draft release.")
        return release

    def upload_release_files(self, tag: str, paths: dict[str, Path]) -> None:
        ordered = [str(paths[name]) for name in sorted(paths)]
        self._run("release", "upload", tag, *ordered, "--repo", self.repo)

    def release_assets(self, release_id: int) -> list[dict[str, Any]]:
        return self.api_json(f"repos/{self.repo}/releases/{release_id}/assets?per_page=100") or []

    def publish_release(self, release_id: int) -> dict[str, Any]:
        return self.api_json(f"repos/{self.repo}/releases/{release_id}", "PATCH",
                             {"draft": False, "prerelease": False, "make_latest": "false"})

    def create_feed_commit(self, parent_sha: str, manifest_bytes: bytes, tag: str) -> str:
        parent = self.api_json(f"repos/{self.repo}/git/commits/{parent_sha}")
        tree_sha = parent.get("tree", {}).get("sha")
        if not isinstance(tree_sha, str) or not SHA_RE.fullmatch(tree_sha):
            fail("Cannot resolve parent tree.")
        blob = self.api_json(f"repos/{self.repo}/git/blobs", "POST", {
            "content": base64.b64encode(manifest_bytes).decode(), "encoding": "base64"
        })
        tree = self.api_json(f"repos/{self.repo}/git/trees", "POST", {
            "base_tree": tree_sha,
            "tree": [{"path": FEED_PATH, "mode": "100644", "type": "blob", "sha": blob["sha"]}],
        })
        commit = self.api_json(f"repos/{self.repo}/git/commits", "POST", {
            "message": f"Update Turner stable feed to {tag}",
            "tree": tree["sha"], "parents": [parent_sha],
        })
        sha = commit.get("sha")
        if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
            fail("GitHub did not create the feed commit.")
        return sha

    def advance_main(self, commit_sha: str) -> None:
        self.api_json(f"repos/{self.repo}/git/refs/heads/main", "PATCH",
                      {"sha": commit_sha, "force": False})


def verify_release(gh: Any, release: dict[str, Any], files: dict[str, bytes]) -> None:
    if release.get("draft") or release.get("prerelease"):
        fail("Turner release is not stable.")
    assets = gh.release_assets(int(release["id"]))
    if len(assets) != len(files):
        fail("Release has an incomplete asset set.")
    for name, data in files.items():
        matches = [a for a in assets if a.get("name") == name]
        if len(matches) != 1 or matches[0].get("state") != "uploaded" \
                or matches[0].get("size") != len(data):
            fail(f"Release asset mismatch: {name}")
        remote_digest = matches[0].get("digest")
        if remote_digest != "sha256:" + digest(data):
            fail(f"GitHub did not verify SHA-256 for {name}.")


def remote_context(gh: Any, request: dict[str, Any], artifacts: dict[str, Any]) -> dict[str, Any]:
    main_sha = gh.main_sha()
    request_record = gh.file_record(REQUEST_PATH, main_sha)
    if request_record is None:
        fail("Pinned release request is missing from current main.")
    try:
        remote_request = json.loads(request_record[1])
    except Exception as exc:
        raise PublishError("Remote release request is invalid.") from exc
    if remote_request != request:
        fail("Local release request does not match current main.")
    feed_record = gh.file_record(FEED_PATH, main_sha)
    feed = None
    if feed_record is not None:
        try:
            feed = json.loads(feed_record[1])
        except Exception as exc:
            raise PublishError("Remote Turner feed is invalid JSON.") from exc
    relation = publication_relation(feed, artifacts["manifest"])
    tags, releases = gh.list_tags_and_releases()
    check_history(artifacts["tag"], request, tags)
    existing = [r for r in releases if r.get("tag_name") == artifacts["tag"]]
    if len(existing) > 1:
        fail("Duplicate Turner releases use the same tag.")
    return {
        "main_sha": main_sha,
        "feed_sha": None if feed_record is None else feed_record[0],
        "feed": feed,
        "relation": relation,
        "known_tags": tags,
        "existing_release": existing[0] if existing else None,
    }


def assert_lease(gh: Any, context: dict[str, Any]) -> None:
    if gh.main_sha() != context["main_sha"]:
        fail("Main changed during publication; feed was not advanced.")
    record = gh.file_record(FEED_PATH, context["main_sha"])
    actual = None if record is None else record[0]
    if actual != context["feed_sha"]:
        fail("Turner feed lease changed.")


def publish(directory: Path, request_path: Path, gh: Any) -> dict[str, Any]:
    request = load_json(request_path)
    validate_request(request)
    artifacts = validate_artifacts(directory, request)
    context = remote_context(gh, request, artifacts)
    release = context["existing_release"]

    if context["relation"] == "current":
        if release is None:
            fail("Stable feed points to a Turner revision without its release.")
        tag_sha = gh.tag_commit(artifacts["tag"])
        tagged_request = gh.file_record(REQUEST_PATH, tag_sha)
        if tagged_request is None:
            fail("Existing Turner release has no pinned request at its tag.")
        try:
            tagged_request_value = json.loads(tagged_request[1])
        except Exception as exc:
            raise PublishError("Tagged Turner request is invalid.") from exc
        if tagged_request_value != request:
            fail("Existing Turner release belongs to another request.")
        verify_release(gh, release, artifacts["files"])
        return {"status": "already-current", "tag": artifacts["tag"],
                "main_sha": context["main_sha"], "release_url": release.get("html_url")}

    assert_lease(gh, context)
    if release is not None:
        if gh.tag_commit(artifacts["tag"]) != context["main_sha"]:
            fail("Existing Turner release belongs to another request commit.")
        verify_release(gh, release, artifacts["files"])
    else:
        if artifacts["tag"] in context["known_tags"]:
            fail("Turner tag is reserved without one complete stable release.")
        gh.create_tag(artifacts["tag"], context["main_sha"])
        draft = gh.create_draft_release(artifacts["tag"], context["main_sha"],
                                        request, artifacts["zip_name"])
        gh.upload_release_files(artifacts["tag"], artifacts["paths"])
        # Verify while draft, allowing only the draft bit to differ.
        draft_assets = gh.release_assets(int(draft["id"]))
        if len(draft_assets) != len(artifacts["files"]):
            fail("Draft release has an incomplete asset set.")
        for name, data in artifacts["files"].items():
            matches = [a for a in draft_assets if a.get("name") == name]
            if len(matches) != 1 or matches[0].get("state") != "uploaded" \
                    or matches[0].get("size") != len(data) \
                    or matches[0].get("digest") != "sha256:" + digest(data):
                fail(f"Draft asset verification failed: {name}")
        release = gh.publish_release(int(draft["id"]))
        verify_release(gh, release, artifacts["files"])

    # A complete release may remain safely unadvertised if this lease fails.
    # A rerun with unchanged main/feed resumes only this feed step.
    assert_lease(gh, context)
    feed_commit = gh.create_feed_commit(context["main_sha"], artifacts["manifest_bytes"],
                                        artifacts["tag"])
    gh.advance_main(feed_commit)
    if gh.main_sha() != feed_commit:
        fail("GitHub did not advance main to the feed commit.")
    written = gh.file_record(FEED_PATH, feed_commit)
    if written is None or written[1] != artifacts["manifest_bytes"]:
        fail("Feed readback does not match the verified manifest.")
    return {"status": "published", "tag": artifacts["tag"],
            "release_url": release.get("html_url"), "feed_commit": feed_commit}


def inspect(directory: Path, request_path: Path, feed_path: Path,
            gh: Any | None = None) -> dict[str, Any]:
    request = load_json(request_path)
    validate_request(request)
    artifacts = validate_artifacts(directory, request)
    local_feed = load_json(feed_path) if feed_path.exists() else None
    relation = publication_relation(local_feed, artifacts["manifest"])
    result = {"request": request, "tag": artifacts["tag"],
              "files": sorted(artifacts["files"]), "local_relation": relation}
    if gh is not None:
        context = remote_context(gh, request, artifacts)
        result.update({
            "main_sha": context["main_sha"], "feed_blob_sha": context["feed_sha"],
            "remote_relation": context["relation"],
            "release_exists": context["existing_release"] is not None,
        })
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("artifact_directory", type=Path)
    parser.add_argument("--request", type=Path, default=Path(REQUEST_PATH))
    parser.add_argument("--feed", type=Path, default=Path(FEED_PATH))
    parser.add_argument("--check-remote", action="store_true",
                        help="Read GitHub state using the existing gh session.")
    parser.add_argument("--apply", action="store_true",
                        help="Publish only after all local build/package gates passed.")
    parser.add_argument("--authorization",
                        help="Explicit direction authorization reference required with --apply.")
    args = parser.parse_args()
    gh = Gh() if args.check_remote or args.apply else None
    if args.apply:
        if not args.authorization or not args.authorization.strip():
            fail("--apply requires --authorization.")
        result = publish(args.artifact_directory, args.request, gh)
    else:
        result = inspect(args.artifact_directory, args.request, args.feed, gh)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (PublishError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
