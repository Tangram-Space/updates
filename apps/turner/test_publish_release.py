import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from publish_release import (
    PublishError, check_history, inspect, validate_feed, validate_request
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
    (artifacts / "turner-update.json").write_text(json.dumps(manifest))
    return request, feed, artifacts


class TurnerPublisherTests(unittest.TestCase):
    def test_valid_local_plan(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts = fixture(Path(td))
            result = inspect(artifacts, request, feed)
            self.assertEqual(result["tag"], "turner-v1.2.3-r9")
            self.assertEqual(result["feed_revision"], 8)
            self.assertTrue(result["would_publish"])

    def test_rejects_extra_asset(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts = fixture(Path(td))
            (artifacts / "extra.bin").write_bytes(b"x")
            with self.assertRaises(PublishError):
                inspect(artifacts, request, feed)

    def test_rejects_tampered_zip(self):
        with tempfile.TemporaryDirectory() as td:
            request, feed, artifacts = fixture(Path(td))
            zip_path = artifacts / "Turner-v1.2.3-r9-macos-x86_64.app.zip"
            zip_path.write_bytes(b"tampered")
            with self.assertRaises(PublishError):
                inspect(artifacts, request, feed)

    def test_rejects_non_advancing_feed(self):
        with self.assertRaises(PublishError):
            validate_feed({"schema_version":1,"app_id":"turner","channel":"stable","revision":9}, REQUEST)

    def test_rejects_revision_and_version_downgrade_history(self):
        with self.assertRaises(PublishError):
            check_history("turner-v1.2.3-r9", REQUEST, ["turner-v1.2.2-r10"])
        with self.assertRaises(PublishError):
            check_history("turner-v1.2.3-r9", REQUEST, ["turner-v2.0.0-r8"])

    def test_request_is_exact_and_pinned(self):
        validate_request(dict(REQUEST))
        broken = dict(REQUEST)
        broken["extra"] = True
        with self.assertRaises(PublishError):
            validate_request(broken)
        broken = dict(REQUEST)
        broken["source_sha"] = "main"
        with self.assertRaises(PublishError):
            validate_request(broken)


if __name__ == "__main__":
    unittest.main()
