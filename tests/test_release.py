"""Offline release packaging, publication ordering and CI recovery tests."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release", ROOT / "scripts/ci/package_release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)
COMMIT = "a" * 40


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.image = self.root / "image_2026-11-26-churchpi.img.xz"
        self.image.write_bytes(b"synthetic image fixture")
        self.metadata = self.root / "2026-11-26-churchpi.os.json"
        self.metadata.write_text(json.dumps({
            "image_filename": self.image.name,
            "image_download_size": self.image.stat().st_size,
            "image_download_sha256": hashlib.sha256(self.image.read_bytes()).hexdigest(),
            "extract_size": 4096,
            "extract_sha256": "b" * 64,
            "kernel_version": "test",
            "debian_version": "13 (trixie)",
            "churchpi_layout": 1,
            "update_download_sha256": hashlib.sha256(b"synthetic update fixture").hexdigest(),
        }))
        (self.root / "churchpi-packages.tsv").write_text("openlp\t3.1.7+ds-1\n")
        (self.root / "churchpi-update.tar.xz").write_bytes(b"synthetic update fixture")
        self.output = self.root / "release"
        self.environment = patch.dict(os.environ, SOURCE_COMMIT=COMMIT)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def package(self, tag="v1.2.3"):
        release.package(tag, self.image, self.output)
        return tag

    def test_version_tags(self):
        for tag in ("v0.1.0", "v1.2.3", "v1.2.3-rc.1", "v2026.11.26"):
            self.assertEqual(release.validate_tag(tag), tag)
        for tag in ("1.2.3", "v1", "v1.2", "v1.2.3/../bad", "v1.2.3;echo bad", "v1.2.3\n"):
            with self.assertRaises(ValueError):
                release.validate_tag(tag)

    def test_package_and_verify(self):
        tag = self.package()
        self.assertEqual({p.name for p in self.output.iterdir()},
                         set(release.names(tag)) | {"SHA256SUMS"})
        info = json.loads((self.output / release.names(tag)[2]).read_text())
        self.assertEqual(info["source_commit"], COMMIT)
        self.assertEqual(info["version_tag"], tag)
        self.assertEqual(info["image_filename"], "churchpi-v1.2.3-arm64.img.xz")
        self.assertIn("PI_GEN_REVISION", info["sources"])
        self.assertIn(release.MANAGED_MARKER, (self.output / "RELEASE_NOTES.md").read_text())
        subprocess.run(["sha256sum", "--check", "SHA256SUMS"],
                       cwd=self.output, check=True, capture_output=True)

    def test_tampered_asset_rejected(self):
        tag = self.package()
        (self.output / release.names(tag)[1]).write_text("changed")
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            release.verify(tag, self.output)

    def test_bad_image_metadata_rejected(self):
        self.metadata.write_text(self.metadata.read_text().replace(
            hashlib.sha256(self.image.read_bytes()).hexdigest(), "0" * 64))
        with self.assertRaisesRegex(ValueError, "export metadata"):
            self.package()
        self.assertFalse(self.output.exists())

    def test_nonempty_output_preserved(self):
        self.output.mkdir()
        existing = self.output / "user-file"
        existing.write_text("preserve")
        with self.assertRaisesRegex(ValueError, "non-empty"):
            self.package()
        self.assertEqual(existing.read_text(), "preserve")

    def test_oversized_image_rejected_before_hashing(self):
        with self.image.open("r+b") as stream:
            stream.truncate(release.ASSET_LIMIT)
        with self.assertRaisesRegex(ValueError, "2 GiB"):
            self.package()

    def test_unexpected_asset_rejected(self):
        tag = self.package()
        (self.output / "unexpected").write_text("not a release asset")
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            release.verify(tag, self.output)

    def publish(self, *, tag="v1.2.3", state="missing", upload_fail=False, remote_commit=COMMIT):
        self.package(tag)
        binary = self.root / "bin"
        binary.mkdir()
        gh = binary / "gh"
        gh.write_text("""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["TEST_GH_LOG"], "a") as stream:
    stream.write(json.dumps(args) + "\\n")
if args[0] == "api":
    print(os.environ["TEST_REMOTE_COMMIT"])
elif args[:2] == ["release", "view"]:
    state = os.environ["TEST_GH_STATE"]
    if state == "missing": sys.exit(1)
    print({"managed": "true\\ttrue", "unrelated": "true\\tfalse",
           "published": "false\\ttrue"}[state])
elif args[:2] == ["release", "upload"] and os.environ["TEST_UPLOAD_FAIL"] == "1":
    sys.exit(1)
""")
        gh.chmod(0o755)
        log = self.root / "gh.jsonl"
        env = dict(os.environ, PATH=f"{binary}:{os.environ['PATH']}",
                   GH_TOKEN="dummy-offline-token", GH_REPO="example/churchpi",
                   TEST_GH_LOG=str(log), TEST_GH_STATE=state,
                   TEST_UPLOAD_FAIL=str(int(upload_fail)), TEST_REMOTE_COMMIT=remote_commit)
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/ci/publish-release.sh"), tag, str(self.output)],
            env=env, capture_output=True, text=True
        )
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return result, calls

    def test_publication_only_after_upload(self):
        result, calls = self.publish()
        self.assertEqual(result.returncode, 0, result.stderr)
        commands = [call[:2] for call in calls]
        self.assertLess(commands.index(["release", "create"]), commands.index(["release", "upload"]))
        self.assertLess(commands.index(["release", "upload"]), commands.index(["release", "edit"]))
        self.assertIn("--draft", next(call for call in calls if call[:2] == ["release", "create"]))
        self.assertIn("--draft=false", calls[-1])

    def test_upload_failure_does_not_publish(self):
        result, calls = self.publish(upload_fail=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(["release", "edit"], [call[:2] for call in calls])

    def test_remote_tag_change_rejected(self):
        result, calls = self.publish(remote_commit="c" * 40)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "api")

    def test_existing_published_release_preserved(self):
        result, calls = self.publish(state="published")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(["release", "upload"], [call[:2] for call in calls])

    def test_unrelated_draft_preserved(self):
        result, calls = self.publish(state="unrelated")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(["release", "upload"], [call[:2] for call in calls])

    def test_managed_draft_can_resume(self):
        result, calls = self.publish(state="managed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(["release", "create"], [call[:2] for call in calls])
        self.assertIn("--clobber", next(call for call in calls if call[:2] == ["release", "upload"]))

    def test_prerelease_not_marked_latest(self):
        result, calls = self.publish(tag="v1.2.3-rc.1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--prerelease", next(call for call in calls if call[:2] == ["release", "create"]))
        self.assertIn("--latest=false", calls[-1])


class RunnerTests(unittest.TestCase):
    def test_cleanup_refuses_nonhosted_runner(self):
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/ci/prepare-runner.sh")],
            env=dict(os.environ, GITHUB_ACTIONS="false", RUNNER_ENVIRONMENT="self-hosted",
                     RUNNER_OS="Linux"), capture_output=True, text=True
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("restricted", result.stderr)

    def build_fixture(self, kind):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts/ci").mkdir(parents=True)
            shutil.copy(ROOT / "scripts/ci/build-image.sh", root / "scripts/ci/build-image.sh")
            (root / "scripts/build.sh").write_text("""#!/usr/bin/env bash
echo attempt >> attempts
if [[ "${CONTINUE:-0}" == 1 ]]; then echo resumed; exit 0; fi
case "$TEST_BUILD_KIND" in
  success) exit 0 ;;
  loop) echo "mknod: invalid minor device number '/dev/loop0 (lost)'"; exit 1 ;;
  other) echo "unrelated build failure"; exit 2 ;;
esac
""")
            result = subprocess.run(
                ["bash", str(root / "scripts/ci/build-image.sh")],
                env=dict(os.environ, TEST_BUILD_KIND=kind, CONTINUE="0"),
                capture_output=True, text=True
            )
            attempts = len((root / "attempts").read_text().splitlines())
            return result, attempts

    def test_known_loop_error_retried_once(self):
        result, attempts = self.build_fixture("loop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(attempts, 2)

    def test_other_build_errors_not_retried(self):
        result, attempts = self.build_fixture("other")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(attempts, 1)

    def test_successful_build_not_repeated(self):
        result, attempts = self.build_fixture("success")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(attempts, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
