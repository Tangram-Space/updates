import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from publish_release import (
    FEED_PATH, REQUEST_PATH, PublishError, check_history, inspect,
    publication_relation, publish, validate_request,
)


REQUEST = {
    "schema_version": 1, "app_id": "turner", "channel": "stable",
    "source_repo": "Chevosky/tuner-compact",
    "source_sha": "a" * 40, "version": "1.2.3", "revision": 9,
}


def fixture(root: Path):
    request = root / "request.json"
    feed = root / "feed.json"
    artifacts = root / "artifacts"
    artifacts.mkdir()
    request.write_text(json.dumps(REQUEST))
    feed.write_text(json.dumps({
        "schema_version": 1, "app_id": "turner", "channel": "stable",
        "version": "1.2.2", "revision": 8
    }))
    tag = "turner-v1.2.3-r9"
    zip_name = "Turner-v1.2.3-r9-macos-x86_64.app.zip"
    data = b"verified-turner-zip"
    sha = hashlib.sha256(data).hexdigest()
    manifest = {
        "schema_version": 1, "app_id": "turner", "channel": "stable",
        "version": "1.2.3", "revision": 9, "tag": tag,
        "platform": "macos", "arch": "x86_64", "minimum_macos": "11.0",
        "bundle_id": "com.tuner.guitar.compact", "executable": "guitar-tuner-egui",
        "asset": zip_name,
        "url": f"https://github.com/Tangram-Space/updates/releases/download/{tag}/{zip_name}",
        "sha256": sha,
    }
    (artifacts / zip_name).write_bytes(data)
    (artifacts / (zip_name + ".sha256")).write_text(f"{sha}  {zip_name}\n")
    (artifacts / "turner-update.json").write_text(json.dumps(manifest, separators=(",", ":")))
    return request, feed, artifacts, manifest


class FakeGh:
    def __init__(self, request, old_feed):
        self.initial_main = "b" * 40
        self.main = self.initial_main
        self.request_bytes = json.dumps(request).encode()
        self.feed_bytes = None if old_feed is None else json.dumps(old_feed).encode()
        self.feed_sha = None if old_feed is None else "d" * 40
        self.tags = {}
        self.releases = []
        self.assets = {}
        self.pending_feed = None
        self.calls = []

    def main_sha(self):
        return self.main

    def file_record(self, path, ref):
        if path == REQUEST_PATH:
            return ("e" * 40, self.request_bytes)
        if path != FEED_PATH:
            raise AssertionError(path)
        if ref == self.initial_main:
            return None if self.feed_bytes is None else (self.feed_sha, self.feed_bytes)
        if ref == self.main and self.pending_feed is not None:
            return ("f" * 40, self.pending_feed)
        return None

    def list_tags_and_releases(self):
        names = list(self.tags) + [r["tag_name"] for r in self.releases]
        return names, list(self.releases)

    def tag_commit(self, tag):
        return self.tags[tag]

    def create_tag(self, tag, sha):
        self.calls.append(("tag", tag))
        if tag in self.tags:
            raise PublishError("tag exists")
        self.tags[tag] = sha

    def create_draft_release(self, tag, sha, request, zip_name):
        self.calls.append(("draft", tag))
        release = {"id": 1, "tag_name": tag, "draft": True, "prerelease": False,
                   "html_url": "https://example.invalid/draft"}
        self.releases.append(release)
        return release

    def upload_release_files(self, tag, paths):
        self.calls.append(("upload", tag))
        self.assets[1] = [
            {"name": name, "state": "uploaded", "size": path.stat().st_size,
             "digest": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}
            for name, path in paths.items()
        ]

    def release_assets(self, release_id):
        return list(self.assets.get(release_id, []))

    def publish_release(self, release_id):
        self.calls.append(("publish", release_id))
        release = next(r for r in self.releases if r["id"] == release_id)
        release.update(draft=False, prerelease=False,
                       html_url="https://github.com/Tangram-Space/updates/releases/tag/" + release["tag_name"])
        return dict(release)

    def create_feed_commit(self, parent_sha, manifest_bytes, tag):
        self.calls.append(("feed-commit", tag))
        if parent_sha != self.initial_main:
            raise AssertionError("wrong parent")
        self.pending_feed = manifest_bytes
        return "c" * 40

    def advance_main(self, commit_sha):
        self.calls.append(("advance", commit_sha))
        self.main = commit_sha

    def install_complete_release(self, manifest, artifacts):
        tag = manifest["tag"]
        self.tags[tag] = self.initial_main
        release = {"id": 7, "tag_name": tag, "draft": False, "prerelease": False,
                   "html_url": "https://example.invalid/stable"}
        self.releases = [release]
        self.assets[7] = [
            {"name": name, "state": "uploaded", "size": path.stat().st_size,
             "digest": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()}
            for name, path in {
                p.name: p for p in artifacts.iterdir()
            }.items()
        ]


class RaceGh(FakeGh):
    def __init__(self, request, old_feed):
        super().__init__(request, old_feed)
        self.reads = 0

    def main_sha(self):
        self.reads += 1
        if self.reads >= 2:
            return "9" * 40
        return super().main_sha()


class TurnerPublisherTests(unittest.TestCase):
    def test_valid_local_plan(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts, _ = fixture(Path(td))
            result = inspect(artifacts, request, feed)
            self.assertEqual(result["tag"], "turner-v1.2.3-r9")
            self.assertEqual(result["local_relation"], "advance")

    def test_rejects_extra_or_tampered_asset(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts, _ = fixture(Path(td))
            (artifacts / "extra.bin").write_bytes(b"x")
            with self.assertRaises(PublishError):
                inspect(artifacts, request, feed)
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts, _ = fixture(Path(td))
            (artifacts / "Turner-v1.2.3-r9-macos-x86_64.app.zip").write_bytes(b"tampered")
            with self.assertRaises(PublishError):
                inspect(artifacts, request, feed)

    def test_feed_equal_is_idempotent_but_conflicting_equal_revision_fails(self):
        with tempfile.TemporaryDirectory() as td:
            _, _, _, manifest = fixture(Path(td))
            self.assertEqual(publication_relation(dict(manifest), manifest), "current")
            conflict = dict(manifest); conflict["sha256"] = "0" * 64
            with self.assertRaises(PublishError):
                publication_relation(conflict, manifest)

    def test_history_blocks_revision_or_version_downgrade(self):
        with self.assertRaises(PublishError):
            check_history("turner-v1.2.3-r9", REQUEST, ["turner-v1.2.2-r10"])
        with self.assertRaises(PublishError):
            check_history("turner-v1.2.3-r9", REQUEST, ["turner-v2.0.0-r8"])

    def test_request_is_exact_and_pinned(self):
        validate_request(dict(REQUEST))
        broken = dict(REQUEST); broken["extra"] = True
        with self.assertRaises(PublishError):
            validate_request(broken)
        broken = dict(REQUEST); broken["source_sha"] = "main"
        with self.assertRaises(PublishError):
            validate_request(broken)

    def test_new_release_is_verified_before_feed_advance(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts, manifest = fixture(Path(td))
            old_feed = json.loads(feed.read_text())
            gh = FakeGh(REQUEST, old_feed)
            result = publish(artifacts, request, gh)
            self.assertEqual(result["status"], "published")
            self.assertEqual(gh.main, "c" * 40)
            self.assertEqual(json.loads(gh.pending_feed), manifest)
            self.assertLess(gh.calls.index(("publish", 1)),
                            gh.calls.index(("feed-commit", manifest["tag"])))

    def test_complete_existing_release_resumes_feed_without_upload(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts, manifest = fixture(Path(td))
            gh = FakeGh(REQUEST, json.loads(feed.read_text()))
            gh.install_complete_release(manifest, artifacts)
            result = publish(artifacts, request, gh)
            self.assertEqual(result["status"], "published")
            self.assertFalse(any(call[0] in {"draft", "upload", "publish"} for call in gh.calls))
            self.assertEqual(gh.main, "c" * 40)

    def test_already_current_requires_complete_release_and_does_not_write(self):
        with tempfile.TemporaryDirectory() as td:
            request, _, artifacts, manifest = fixture(Path(td))
            gh = FakeGh(REQUEST, manifest)
            gh.feed_bytes = json.dumps(manifest, separators=(",", ":")).encode()
            gh.install_complete_release(manifest, artifacts)
            result = publish(artifacts, request, gh)
            self.assertEqual(result["status"], "already-current")
            self.assertEqual(gh.calls, [])

    def test_current_release_remains_idempotent_after_main_advances(self):
        with tempfile.TemporaryDirectory() as td:
            request, _, artifacts, manifest = fixture(Path(td))
            gh = FakeGh(REQUEST, manifest)
            gh.feed_bytes = json.dumps(manifest, separators=(",", ":")).encode()
            gh.install_complete_release(manifest, artifacts)
            tag_sha = gh.initial_main
            gh.main = "8" * 40
            gh.initial_main = gh.main
            gh.tags[manifest["tag"]] = tag_sha
            result = publish(artifacts, request, gh)
            self.assertEqual(result["status"], "already-current")
            self.assertEqual(gh.calls, [])

    def test_main_race_fails_before_tag_or_release(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts, _ = fixture(Path(td))
            gh = RaceGh(REQUEST, json.loads(feed.read_text()))
            with self.assertRaises(PublishError):
                publish(artifacts, request, gh)
            self.assertEqual(gh.tags, {})
            self.assertEqual(gh.releases, [])

    def test_remote_request_must_match_current_main(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts, _ = fixture(Path(td))
            gh = FakeGh({**REQUEST, "revision": 10}, json.loads(feed.read_text()))
            with self.assertRaises(PublishError):
                publish(artifacts, request, gh)


if __name__ == "__main__":
    unittest.main()
