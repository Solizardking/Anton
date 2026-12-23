"""The archive to publish holds what we mean to publish. These run on a small made-up repository."""

import importlib.util
import io
import subprocess
import tarfile
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("release", ROOT / "scripts/release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def commit(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(root), *args], check=True)


GOOD = {"pyproject.toml": '[project]\nversion = "9.9"\n', "README.md": "hello\n", "fly.toml": "app = 'ours'\n", "DEPLOY.md": "ours\n"}


def test_same_commit_same_archive_without_our_own_settings(tmp_path):
    commit(tmp_path, GOOD)
    base, packed, manifest = release.build(tmp_path)
    assert packed == release.build(tmp_path)[1]
    names = tarfile.open(fileobj=io.BytesIO(packed)).getnames()
    assert names == [f"{base}/README.md", f"{base}/pyproject.toml"] == [f"{base}/{f['path']}" for f in manifest["files"]]
    (tmp_path / "README.md").write_text("changed")
    with pytest.raises(SystemExit, match="commit or remove"):
        release.build(tmp_path)


# In two halves, so that this file passes its own check.
@pytest.mark.parametrize("a, b", [("see ~", "/workspace/notes"), ("/Users", "/someone/x"), ("someone@", "gmail.com"), ("lpk_", "a1" * 12),
                                  ("run 12345678-0000-", "4000-8000-000000000000")])
def test_private_text_stops_it_and_is_not_repeated(tmp_path, a, b):
    text = a + b
    commit(tmp_path, {**GOOD, "notes.md": f"fine\n{text}\n"})
    with pytest.raises(SystemExit) as e:
        release.build(tmp_path)
    assert "notes.md:2" in str(e.value) and text not in str(e.value)


def test_this_repository_has_nothing_private_in_it():
    listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, text=True)
    if listed.returncode:
        pytest.skip("not a git checkout")
    names = [n for n in listed.stdout.split("\0") if n and n not in release.HOSTED and (ROOT / n).is_file()]
    assert [p for n in names for p in release.problems(n, (ROOT / n).read_bytes())] == []


def test_the_site_and_its_web_app_use_the_same_sign_in():
    path = ROOT / "fly.toml"
    if not path.exists():
        pytest.skip("only our own site has this file")
    fly = tomllib.loads(path.read_text())
    assert fly["build"]["args"]["DYNAMIC_ENVIRONMENT_ID"] == fly["env"]["DYNAMIC_ENVIRONMENT_ID"]
