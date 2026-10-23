"""D-02/D-03: the release-freeze library over fixture git repositories (``wsi_ai.release``).

Every fixture repository is a tmp git repo built with argv-only ``git init/add/commit``; nothing reads the real
tree, so these tests run before ``experiments/configs/release_v1.yaml`` exists (created by 18-21).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from wsi_ai import release as rel

AI_ROOT = Path(__file__).resolve().parents[1]

HEX_A = "a" * 64
HEX_B = "b" * 64
HEX_C = "c" * 64
PATTERNS = ["frozen/**", "cfg/*.yaml"]


def _git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
        cwd=root,
        check=True,
        capture_output=True,
        env=_git_env(),
    )


def make_repo(root: Path, files: dict[str, bytes | str], *, order: list[str] | None = None) -> Path:
    """A tmp git repository holding *files*, created in *order* (default: dict order) and committed."""
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q")
    for name in order or list(files):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        data = files[name]
        target.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    _git(root, "add", "--", *(order or list(files)))
    _git(root, "commit", "-q", "-m", "fixture")
    return root


BASE_FILES: dict[str, bytes | str] = {
    "frozen/a.txt": "alpha\n",
    "frozen/sub/b.txt": "beta\n",
    "cfg/one.yaml": "k: 1\n",
    "outside/c.txt": "not frozen\n",
}


def make_release(tree: rel.FrozenTree, patterns: list[str] | None = None, **overrides: object) -> rel.Release:
    values: dict[str, object] = {
        "schema_version": rel.RELEASE_SCHEMA,
        "release": "1.0.0",
        "deployed_model_id": "model_deployed_v1",
        "baseline_model_id": "model_baseline_v1",
        "model_weights_sha256": {"model_deployed_v1": HEX_A, "model_baseline_v1": HEX_B},
        "inference_pipeline_version": "1.1.0",
        "llm": {"tag": "qwen2.5:7b-instruct-q4_K_M", "digest": f"sha256:{HEX_C}"},
        "embedder": {"tag": "bge-m3:567m", "digest": f"sha256:{HEX_A}"},
        "index_id": "idx_0123456789abcdef",
        "kg_version": "kg-1",
        "rcfg_id": "rcfg_0123456789abcdef",
        "gcfg_id": "gcfg_0123456789abcdef",
        "cohort": {"gdc_release": "46.0", "label_csv_sha256": HEX_A, "selection_sha256": HEX_B},
        "test_access_count": 1,
        "frozen_tree": rel.FrozenTreeRecord(
            algorithm=rel.FROZEN_TREE_ALGORITHM,
            sha256=tree.sha256,
            patterns=tuple(patterns or PATTERNS),
            files=tree.files,
        ),
        "demo": {},
    }
    values.update(overrides)
    return rel.Release(**values)  # type: ignore[arg-type]


def frozen_release(repo: Path) -> rel.Release:
    return make_release(rel.compute_frozen_tree(repo, PATTERNS))


# ----------------------------------------------------------------------------- frozen tree
def test_frozen_tree_is_order_independent_and_path_sensitive(tmp_path: Path) -> None:
    names = list(BASE_FILES)
    forward = make_repo(tmp_path / "fwd", BASE_FILES, order=names)
    backward = make_repo(tmp_path / "bwd", BASE_FILES, order=list(reversed(names)))
    tree_f = rel.compute_frozen_tree(forward, PATTERNS)
    tree_b = rel.compute_frozen_tree(backward, PATTERNS)
    assert tree_f.sha256 == tree_b.sha256
    assert [p for p, _ in tree_f.files] == ["cfg/one.yaml", "frozen/a.txt", "frozen/sub/b.txt"]

    # the lister order never matters either
    shuffled = rel.compute_frozen_tree(forward, PATTERNS, lister=lambda root: list(reversed(rel.git_ls_files(root))))
    assert shuffled.sha256 == tree_f.sha256

    # same bytes under a renamed path change the hash
    renamed = dict(BASE_FILES)
    renamed["frozen/renamed.txt"] = renamed.pop("frozen/a.txt")
    moved = make_repo(tmp_path / "moved", renamed)
    assert rel.compute_frozen_tree(moved, PATTERNS).sha256 != tree_f.sha256


def test_frozen_tree_line_format_is_the_d03_format(tmp_path: Path) -> None:
    import hashlib

    repo = make_repo(tmp_path / "r", {"frozen/a.txt": "alpha\n"})
    tree = rel.compute_frozen_tree(repo, PATTERNS)
    file_sha = hashlib.sha256(b"alpha\n").hexdigest()
    assert tree.files == (("frozen/a.txt", file_sha),)
    assert tree.sha256 == hashlib.sha256(f"frozen/a.txt\x00{file_sha}\n".encode()).hexdigest()


def test_frozen_tree_ignores_untracked_and_ignored_files(tmp_path: Path) -> None:
    files = dict(BASE_FILES)
    files[".gitignore"] = "frozen/ignored.txt\n"
    repo = make_repo(tmp_path / "r", files)
    before = rel.compute_frozen_tree(repo, PATTERNS)

    (repo / "frozen" / "untracked.txt").write_text("stray\n")
    (repo / "frozen" / "ignored.txt").write_text("ignored\n")
    (repo / "frozen" / "__pycache__").mkdir()
    (repo / "frozen" / "__pycache__" / "m.pyc").write_bytes(b"\x00\x01")
    assert rel.compute_frozen_tree(repo, PATTERNS) == before

    (repo / "frozen" / "a.txt").write_text("edited\n")
    assert rel.compute_frozen_tree(repo, PATTERNS).sha256 != before.sha256


def test_frozen_tree_clone_hashes_like_the_main_checkout(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(repo), str(clone)], check=True, capture_output=True, env=_git_env())
    assert rel.compute_frozen_tree(clone, PATTERNS) == rel.compute_frozen_tree(repo, PATTERNS)


def test_frozen_tree_requires_a_git_work_tree(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "frozen").mkdir()
    (plain / "frozen" / "a.txt").write_text("x\n")
    with pytest.raises(rel.ReleaseError, match="git work tree"):
        rel.compute_frozen_tree(plain, PATTERNS)


def test_frozen_tree_names_a_tracked_file_missing_from_the_working_tree(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    (repo / "frozen" / "a.txt").unlink()
    with pytest.raises(rel.ReleaseError, match="frozen/a.txt"):
        rel.compute_frozen_tree(repo, PATTERNS)


def test_frozen_tree_skips_symlinks(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", {"frozen/a.txt": "alpha\n"})
    (repo / "frozen" / "link.txt").symlink_to("a.txt")
    _git(repo, "add", "--", "frozen/link.txt")
    tree = rel.compute_frozen_tree(repo, PATTERNS)
    assert [p for p, _ in tree.files] == ["frozen/a.txt"]


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("knowledge/**", "knowledge/a.yaml", True),
        ("knowledge/**", "knowledge/x/y/z.md", True),
        ("knowledge/**", "knowledgeX/a.yaml", False),
        ("cfg/*.yaml", "cfg/one.yaml", True),
        ("cfg/*.yaml", "cfg/sub/one.yaml", False),
        ("a/**/b.py", "a/b.py", True),
        ("a/**/b.py", "a/x/y/b.py", True),
        ("a/**/b.py", "a/x/c.py", False),
        ("**/m.py", "m.py", True),
        ("**/m.py", "x/y/m.py", True),
        ("src/f?o.py", "src/foo.py", True),
        ("src/f?o.py", "src/fo/o.py", False),
        ("src/[ab].py", "src/a.py", True),
        ("src/[!ab].py", "src/a.py", False),
        ("src/x.py", "src/x.pyc", False),
    ],
)
def test_pattern_semantics(pattern: str, path: str, expected: bool) -> None:
    assert (rel.compile_pattern(pattern).fullmatch(path) is not None) is expected


@pytest.mark.parametrize("pattern", ["", "/abs/x", "~/x", "a/../b", "a//b", "./a", "a\\b"])
def test_bad_patterns_are_rejected(pattern: str) -> None:
    with pytest.raises(rel.ReleaseError):
        rel.compile_pattern(pattern)


# ----------------------------------------------------------------------------- check_release
def test_check_release_passes_on_an_unchanged_tree(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    assert rel.check_release(repo, frozen_release(repo)) == []


def test_check_release_reports_changed_file(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    (repo / "frozen" / "sub" / "b.txt").write_text("beta edited\n")
    issues = rel.check_release(repo, release)
    assert len(issues) == 1
    assert "frozen/sub/b.txt" in issues[0]
    assert "changed" in issues[0]


def test_check_release_reports_added_and_removed_files(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    (repo / "frozen" / "new.txt").write_text("new\n")
    _git(repo, "add", "--", "frozen/new.txt")
    _git(repo, "rm", "-q", "--", "cfg/one.yaml")
    issues = rel.check_release(repo, release)
    assert "frozen tree: added frozen/new.txt" in issues
    assert "frozen tree: removed cfg/one.yaml" in issues
    assert len(issues) == 2


def test_check_release_ignores_an_untracked_file_under_a_pattern(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    (repo / "frozen" / "stray.txt").write_text("stray\n")
    assert rel.check_release(repo, release) == []


# ----------------------------------------------------------------------------- load / dump
def test_release_round_trips_through_dump_and_load(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    target = tmp_path / "out" / "release_v1.yaml"
    rel.dump_release(target, release)
    assert rel.load_release(target) == release
    assert [p.name for p in target.parent.iterdir()] == ["release_v1.yaml"]
    top_level = [line.split(":")[0] for line in target.read_text().splitlines() if line and not line[0].isspace() and line[0] != "-"]
    assert top_level == list(rel.RELEASE_KEYS)


def _dumped(tmp_path: Path) -> tuple[Path, dict]:
    import yaml

    repo = make_repo(tmp_path / "r", BASE_FILES)
    target = tmp_path / "release_v1.yaml"
    rel.dump_release(target, frozen_release(repo))
    return target, yaml.safe_load(target.read_text())


def _write(path: Path, data: dict) -> Path:
    import yaml

    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return path


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(schema_version="release/0"),
        lambda d: d.update(index_id="idx_XYZ"),
        lambda d: d.update(rcfg_id="gcfg_0123456789abcdef"),
        lambda d: d.update(gcfg_id="gcfg_short"),
        lambda d: d["model_weights_sha256"].update(model_deployed_v1="abc"),
        lambda d: d["llm"].update(digest="sha256:abc"),
        lambda d: d["cohort"].update(label_csv_sha256="G" * 64),
        lambda d: d.update(test_access_count=True),
        lambda d: d.update(surprise="x"),
        lambda d: d.pop("kg_version"),
        lambda d: d["frozen_tree"].update(algorithm="sha256-tree/2"),
        lambda d: d["frozen_tree"].update(patterns=["/etc/passwd"]),
        lambda d: d["demo"].update(slides=[{"slide_id": "sld_0123456789abcdef", "role": "LUAD"}]),
        lambda d: d.update(release="/home/someone/release"),
        lambda d: d["frozen_tree"]["files"].append({"path": "C:\\win\\x", "sha256": HEX_A}),
    ],
)
def test_load_release_rejects_malformed_manifests(tmp_path: Path, mutate) -> None:
    target, data = _dumped(tmp_path)
    mutate(data)
    with pytest.raises(rel.ReleaseError) as excinfo:
        rel.load_release(_write(tmp_path / "bad.yaml", data))
    assert str(tmp_path) not in str(excinfo.value)


def test_load_release_rejects_missing_and_non_yaml_files(tmp_path: Path) -> None:
    with pytest.raises(rel.ReleaseError):
        rel.load_release(tmp_path / "absent.yaml")
    junk = tmp_path / "junk.yaml"
    junk.write_text("a: [unclosed\n")
    with pytest.raises(rel.ReleaseError):
        rel.load_release(junk)
    listy = tmp_path / "list.yaml"
    listy.write_text("- 1\n- 2\n")
    with pytest.raises(rel.ReleaseError):
        rel.load_release(listy)


# ----------------------------------------------------------------------------- import hygiene
def test_release_module_imports_no_torch() -> None:
    code = (
        "import json, sys\n"
        "import wsi_ai.release\n"
        "std = set(sys.stdlib_module_names)\n"
        "tops = {m.split('.')[0] for m in sys.modules}\n"
        "extra = sorted(t for t in tops if t not in std and t not in {'wsi_ai', 'yaml', 'cython_runtime', 'sitecustomize'} and not t.startswith('_'))\n"
        "print(json.dumps(extra))\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False)
    assert proc.returncode == 0, proc.stderr
    extra = json.loads(proc.stdout.strip().splitlines()[-1])
    for heavy in ("torch", "timm", "qdrant_client", "transformers", "numpy", "h5py", "openslide", "httpx"):
        assert heavy not in extra
    assert extra == []


# ----------------------------------------------------------------------------- CLI
def test_cli_check_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release_path = tmp_path / "release_v1.yaml"
    rel.dump_release(release_path, frozen_release(repo))
    base = ["check", "--release", str(release_path), "--repo-root", str(repo)]

    assert rel.main(base) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["command"] == "check"
    assert out["issues"] == []
    assert out["frozen_tree_sha256"] == rel.compute_frozen_tree(repo, PATTERNS).sha256

    (repo / "frozen" / "a.txt").write_text("edited\n")
    assert rel.main(base) == 1
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert any("frozen/a.txt" in issue for issue in out["issues"])

    assert rel.main(["check", "--release", str(tmp_path / "nonexistent.yaml"), "--repo-root", str(repo)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["ok"] is False

    assert rel.main(["check", "--repo-root", str(repo)]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "usage"
    assert rel.main(["bogus"]) == 2
    assert json.loads(capsys.readouterr().err)["ok"] is False

    plain = tmp_path / "plain"
    plain.mkdir()
    assert rel.main(["check", "--release", str(release_path), "--repo-root", str(plain)]) == 2
    capsys.readouterr()


def test_cli_module_entry_point_exits_2_on_a_missing_release(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    proc = subprocess.run(
        [sys.executable, "-m", "wsi_ai.release", "check", "--release", "/nonexistent.yaml"],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 2
    assert json.loads(proc.stderr)["ok"] is False
