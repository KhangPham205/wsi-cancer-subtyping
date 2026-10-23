"""D-02/D-03: the release-freeze library over fixture git repositories (``wsi_ai.release``).

Every fixture repository is a tmp git repo built with argv-only ``git init/add/commit``; nothing reads the real
tree, so these tests run before ``experiments/configs/release_v1.yaml`` exists (created by 18-21).
"""

from __future__ import annotations

import json
import os
import re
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


def ok_probes(release: rel.Release, **overrides: object) -> rel.ReleaseProbes:
    """Stub probes that agree with *release* on every external fact (checks 2 and 3 pass)."""
    values: dict[str, object] = {
        "fingerprints": lambda: {"rcfg_id": release.rcfg_id, "gcfg_id": release.gcfg_id},
        "inference_pipeline_version": lambda: release.inference_pipeline_version,
        "active_index_id": lambda: release.index_id,
        "registry_weights_sha256": lambda model_id: release.model_weights_sha256[model_id],
        "evaluated_weights_sha256": lambda model_id: release.model_weights_sha256[model_id],
    }
    values.update(overrides)
    return rel.ReleaseProbes(**values)  # type: ignore[arg-type]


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
    release = frozen_release(repo)
    assert rel.check_release(repo, release, ok_probes(release)) == []


def test_check_release_reports_changed_file(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    (repo / "frozen" / "sub" / "b.txt").write_text("beta edited\n")
    issues = rel.check_release(repo, release, ok_probes(release))
    assert len(issues) == 1
    assert "frozen/sub/b.txt" in issues[0]
    assert "changed" in issues[0]


def test_check_release_reports_added_and_removed_files(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    (repo / "frozen" / "new.txt").write_text("new\n")
    _git(repo, "add", "--", "frozen/new.txt")
    _git(repo, "rm", "-q", "--", "cfg/one.yaml")
    issues = rel.check_release(repo, release, ok_probes(release))
    assert "frozen tree: added frozen/new.txt" in issues
    assert "frozen tree: removed cfg/one.yaml" in issues
    assert len(issues) == 2


def test_check_release_ignores_an_untracked_file_under_a_pattern(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    (repo / "frozen" / "stray.txt").write_text("stray\n")
    assert rel.check_release(repo, release, ok_probes(release)) == []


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
    release = frozen_release(repo)
    rel.dump_release(release_path, release)
    probes = ok_probes(release)
    base = ["check", "--release", str(release_path), "--repo-root", str(repo)]

    assert rel.main(base, probes=probes) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["command"] == "check"
    assert out["issues"] == []
    assert out["frozen_tree_sha256"] == rel.compute_frozen_tree(repo, PATTERNS).sha256

    (repo / "frozen" / "a.txt").write_text("edited\n")
    assert rel.main(base, probes=probes) == 1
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


# ============================================================================= Task 2: probes, freeze, demo, patterns
REPO = AI_ROOT.parents[1]
RELEASE_V1 = REPO / "experiments" / "configs" / "release_v1.yaml"


def _no_rag_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make ``wsi_ai.evaluation.rag_run`` unimportable whether or not 17-08 has shipped it."""
    import wsi_ai.evaluation as evaluation

    monkeypatch.setitem(sys.modules, "wsi_ai.evaluation.rag_run", None)
    monkeypatch.delattr(evaluation, "rag_run", raising=False)


def _fake_rag_run(monkeypatch: pytest.MonkeyPatch, **attributes: object) -> None:
    import types

    import wsi_ai.evaluation as evaluation

    module = types.ModuleType("wsi_ai.evaluation.rag_run")
    for name, value in attributes.items():
        setattr(module, name, value)
    monkeypatch.setitem(sys.modules, "wsi_ai.evaluation.rag_run", module)
    monkeypatch.setattr(evaluation, "rag_run", module, raising=False)


def _unavailable(owner: str, detail: str = "stub"):
    def probe(*_args: object) -> object:
        raise rel.ProbeUnavailable(owner, detail)

    return probe


# ----------------------------------------------------------------------------- checks 2 and 3 through stub probes
def test_check_release_fingerprint_drift_reported(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    live = {"rcfg_id": release.rcfg_id, "gcfg_id": "gcfg_ffffffffffffffff"}
    issues = rel.check_release(repo, release, ok_probes(release, fingerprints=lambda: live))
    assert issues == [f"gcfg_id: release {release.gcfg_id} != recomputed gcfg_ffffffffffffffff"]

    both = {"rcfg_id": "rcfg_eeeeeeeeeeeeeeee", "gcfg_id": "gcfg_ffffffffffffffff"}
    issues = rel.check_release(repo, release, ok_probes(release, fingerprints=lambda: both))
    assert [i.split(":")[0] for i in issues] == ["rcfg_id", "gcfg_id"]

    assert rel.check_release(repo, release, ok_probes(release, fingerprints=lambda: {})) != []


def test_check_release_weights_mismatch_reported(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    registry = dict(release.model_weights_sha256)
    registry["model_deployed_v1"] = "1" * 64
    evaluated = dict(release.model_weights_sha256)
    evaluated["model_baseline_v1"] = "2" * 64
    probes = ok_probes(
        release,
        registry_weights_sha256=lambda model_id: registry[model_id],
        evaluated_weights_sha256=lambda model_id: evaluated[model_id],
    )
    issues = rel.check_release(repo, release, probes)
    assert len(issues) == 2
    assert any("model_deployed_v1" in i and "registry" in i and "1" * 12 in i for i in issues)
    assert any("model_baseline_v1" in i and "Phase 16 evaluated" in i and "2" * 12 in i for i in issues)


def test_check_release_pipeline_version_and_index_mismatch_reported(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)
    probes = ok_probes(
        release,
        inference_pipeline_version=lambda: "9.9.9",
        active_index_id=lambda: "idx_ffffffffffffffff",
    )
    issues = rel.check_release(repo, release, probes)
    assert issues == [
        "inference_pipeline_version: release 1.1.0 != code 9.9.9",
        "index_id: release idx_0123456789abcdef != active idx_ffffffffffffffff",
    ]


def test_check_release_reports_an_unavailable_or_broken_probe_as_an_issue(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = frozen_release(repo)

    def broken() -> object:
        raise RuntimeError("boom with /abs/path/secret")

    probes = ok_probes(
        release,
        fingerprints=_unavailable("17-08", "rag_run missing"),
        active_index_id=broken,
        registry_weights_sha256=_unavailable("09-02"),
    )
    issues = rel.check_release(repo, release, probes)
    assert "rcfg/gcfg: unavailable (owner 17-08): rag_run missing" in issues
    assert "index_id: probe failed (RuntimeError)" in issues
    assert sum("unavailable (owner 09-02)" in i for i in issues) == 2  # one per model
    assert not any("secret" in i for i in issues)


# ----------------------------------------------------------------------------- default probes
def _write_json(path: Path, data: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def test_default_probes_report_unavailable_with_the_owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_rag_run(monkeypatch)
    probes = rel.default_probes(
        models_dir_path=tmp_path / "models", indexes_dir_path=tmp_path / "indexes", runs_dir_path=tmp_path / "runs"
    )
    (tmp_path / "indexes").mkdir()
    for probe, owner in (
        (probes.fingerprints, "17-05/17-08"),
        (probes.active_index_id, "11-31"),
        (lambda: probes.registry_weights_sha256("model_x"), "09-02"),
        (lambda: probes.evaluated_weights_sha256("model_x"), "16-02"),
        (lambda: probes.registry_weights_sha256("../escape"), "09-02"),
    ):
        with pytest.raises(rel.ProbeUnavailable) as excinfo:
            probe()
        assert excinfo.value.owner == owner
        assert str(tmp_path) not in str(excinfo.value)


def test_check_release_with_default_probes_never_guesses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION

    _no_rag_run(monkeypatch)
    repo = make_repo(tmp_path / "r", BASE_FILES)
    release = make_release(
        rel.compute_frozen_tree(repo, PATTERNS), inference_pipeline_version=INFERENCE_PIPELINE_VERSION
    )
    (tmp_path / "indexes").mkdir()
    probes = rel.default_probes(
        models_dir_path=tmp_path / "models", indexes_dir_path=tmp_path / "indexes", runs_dir_path=tmp_path / "runs"
    )
    issues = rel.check_release(repo, release, probes)
    # fingerprints, the active index and (registry, evaluated) for each of the two models: all unavailable
    assert len(issues) == 1 + 1 + 2 * 2
    assert all("unavailable (owner" in issue for issue in issues)
    assert all(str(tmp_path) not in issue for issue in issues)


def test_default_fingerprint_probe_uses_the_phase17_entry_point_only(monkeypatch: pytest.MonkeyPatch) -> None:
    probes = rel.default_probes()
    _fake_rag_run(monkeypatch)
    with pytest.raises(rel.ProbeUnavailable, match=rel.RAG_RUN_LIVE_FINGERPRINTS):
        probes.fingerprints()

    _fake_rag_run(monkeypatch, **{rel.RAG_RUN_LIVE_FINGERPRINTS: lambda: ["not", "a", "mapping"]})
    with pytest.raises(rel.ProbeUnavailable):
        probes.fingerprints()

    _fake_rag_run(monkeypatch, **{rel.RAG_RUN_LIVE_FINGERPRINTS: lambda: {"rcfg": "rcfg_a", "gcfg": "gcfg_b"}})
    assert probes.fingerprints() == {"rcfg_id": "rcfg_a", "gcfg_id": "gcfg_b"}

    _fake_rag_run(monkeypatch, **{rel.RAG_RUN_LIVE_FINGERPRINTS: lambda: {"rcfg_id": "rcfg_a"}})
    with pytest.raises(rel.ProbeUnavailable):
        probes.fingerprints()


def test_default_probes_read_the_registry_the_active_pointer_and_the_evaluated_card(tmp_path: Path) -> None:
    models, indexes, runs = tmp_path / "models", tmp_path / "indexes", tmp_path / "runs"
    probes = rel.default_probes(models_dir_path=models, indexes_dir_path=indexes, runs_dir_path=runs)

    _write_json(models / "model_deployed_v1" / "checkpoint.json", {"weights_sha256": HEX_A})
    assert probes.registry_weights_sha256("model_deployed_v1") == HEX_A
    _write_json(models / "model_bad" / "checkpoint.json", {"weights_sha256": "short"})
    with pytest.raises(rel.ProbeUnavailable):
        probes.registry_weights_sha256("model_bad")

    run_id = "20261021-0558_heldout_74321782"
    _write_json(
        models / "model_deployed_v1" / "model_card.json",
        {"held_out_test": {"status": "evaluated", "test_run_id": run_id}},
    )
    _write_json(runs / run_id / "model_cards" / "model_deployed_v1.after.json", {"model": {"weights_sha256": HEX_B}})
    assert probes.evaluated_weights_sha256("model_deployed_v1") == HEX_B
    _write_json(models / "model_deployed_v1" / "model_card.json", {"held_out_test": {"status": "not_evaluated"}})
    with pytest.raises(rel.ProbeUnavailable):
        probes.evaluated_weights_sha256("model_deployed_v1")

    indexes.mkdir()
    with pytest.raises(rel.ProbeUnavailable):
        probes.active_index_id()
    _write_json(
        indexes / "active.json",
        {"schema_version": "rag-active/1.0", "index_id": "idx_0123456789abcdef", "activated_at": "2026-10-23T00:00:00Z"},
    )
    assert probes.active_index_id() == "idx_0123456789abcdef"
    (indexes / "active.json").write_text("{not json")
    with pytest.raises(rel.ProbeUnavailable):
        probes.active_index_id()


def test_default_probe_pipeline_version_is_the_code_constant() -> None:
    from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION

    assert rel.default_probes().inference_pipeline_version() == INFERENCE_PIPELINE_VERSION


# ----------------------------------------------------------------------------- freeze
def _split_around(text: str, first: str, last: str) -> tuple[str, str]:
    """The bytes before the ``first:`` top-level key and from the ``last:`` top-level key on."""
    return text[: text.index(f"\n{first}:") + 1], text[text.index(f"\n{last}:") + 1 :]


def _seeded_release_file(tmp_path: Path) -> tuple[Path, Path, rel.Release]:
    repo = make_repo(tmp_path / "r", BASE_FILES)
    tree = rel.compute_frozen_tree(repo, PATTERNS)
    first = rel.HistoryEntry(at="2026-10-01T00:00:00Z", reason="initial freeze")
    release = make_release(tree)
    release = rel.Release(**{**release.__dict__, "frozen_tree": rel.FrozenTreeRecord(**{**release.frozen_tree.__dict__, "history": (first,)})})
    target = tmp_path / "release_v1.yaml"
    rel.dump_release(target, release)
    text = target.read_text()
    text = text.replace("release: 1.0.0\n", "# hand-written note, must survive a freeze\nrelease: 1.0.0\n")
    text = text.replace("\ndemo:", "\n# trailing comment before demo\n\ndemo:")
    target.write_text(text)
    return repo, target, release


def test_freeze_rewrites_only_frozen_tree_and_appends_history(tmp_path: Path) -> None:
    repo, target, release = _seeded_release_file(tmp_path)
    before = target.read_text()

    (repo / "frozen" / "a.txt").write_text("edited\n")
    record = rel.freeze_release(target, repo, "lint fix in a.txt", now=lambda: "2026-10-23T08:00:00Z")

    after = target.read_text()
    assert _split_around(after, "release", "frozen_tree")[0] == _split_around(before, "release", "frozen_tree")[0]
    assert after[after.index("\n# trailing comment before demo") :] == before[before.index("\n# trailing comment before demo") :]
    assert after != before
    assert "# hand-written note, must survive a freeze" in after

    loaded = rel.load_release(target)
    assert loaded.frozen_tree == record
    assert loaded.frozen_tree.patterns == release.frozen_tree.patterns
    assert loaded.frozen_tree.sha256 == rel.compute_frozen_tree(repo, PATTERNS).sha256 != release.frozen_tree.sha256
    assert [(h.at, h.reason) for h in loaded.frozen_tree.history] == [
        ("2026-10-01T00:00:00Z", "initial freeze"),
        ("2026-10-23T08:00:00Z", "lint fix in a.txt"),
    ]
    assert rel.Release(**{**loaded.__dict__, "frozen_tree": release.frozen_tree}) == release
    assert rel.check_release(repo, loaded, ok_probes(loaded)) == []

    rel.freeze_release(target, repo, "second", now=lambda: "2026-10-23T09:00:00Z")
    assert [h.reason for h in rel.load_release(target).frozen_tree.history] == ["initial freeze", "lint fix in a.txt", "second"]
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".release")] == []


def test_freeze_requires_a_reason_and_leaves_the_file_alone_on_refusal(tmp_path: Path) -> None:
    repo, target, _ = _seeded_release_file(tmp_path)
    before = target.read_bytes()
    for reason in ("", "   ", "see /home/someone/notes.txt"):
        with pytest.raises(rel.ReleaseError):
            rel.freeze_release(target, repo, reason)
        assert target.read_bytes() == before
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(rel.ReleaseError):
        rel.freeze_release(target, plain, "needs a git tree")
    assert target.read_bytes() == before


def test_cli_freeze_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo, target, _ = _seeded_release_file(tmp_path)
    base = ["freeze", "--release", str(target), "--repo-root", str(repo)]

    (repo / "frozen" / "a.txt").write_text("edited\n")
    assert rel.main([*base, "--reason", "non-semantic edit"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True and out["command"] == "freeze" and out["history_entries"] == 2
    assert out["frozen_tree_sha256"] == rel.compute_frozen_tree(repo, PATTERNS).sha256

    assert rel.main([*base, "--reason", "  "]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "release_error"
    assert rel.main(base) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "usage"
    assert rel.main(["freeze", "--release", str(tmp_path / "absent.yaml"), "--reason", "x"]) == 2
    capsys.readouterr()
    assert len(rel.load_release(target).frozen_tree.history) == 2


# ----------------------------------------------------------------------------- default patterns
def _pinned_paths() -> set[str]:
    pins = json.loads((AI_ROOT / "tests" / "fixtures" / "knowledge" / "version_pins.json").read_text())["pins"]
    paths: set[str] = set()
    for entry in pins.values():
        if "file" in entry:
            paths.add(entry["file"])
        paths.update(entry.get("sources", {}))
    return paths


def test_default_patterns_cover_ruleset_and_router_files() -> None:
    from wsi_ai.generation.safety.ruleset import ROUTER_FILES, RULESET_FILES

    matchers = [rel.compile_pattern(p) for p in rel.DEFAULT_FROZEN_PATTERNS]

    def covered(path: str) -> bool:
        return any(m.fullmatch(path) for m in matchers)

    for package, relpath in (*RULESET_FILES, *ROUTER_FILES):
        path = f"src/ai/{package.replace('.', '/')}/{relpath}"
        assert covered(path), path
    pinned = _pinned_paths()
    assert len(pinned) >= 14  # 5 single files + the ten normalizers
    for path in sorted(pinned):
        assert covered(path), path
    for path in (
        "src/ai/wsi_ai/knowledge/index_build.py",
        "src/ai/wsi_ai/knowledge/embedders.py",
        "src/ai/wsi_ai/knowledge/_jats.py",
        "src/ai/wsi_ai/retrieval/selection.py",
        "src/ai/wsi_ai/features/feature_store.py",
        "src/ai/wsi_ai/imaging/patch_manifest.py",
        "src/ai/wsi_ai/inference/results.py",
        "src/ai/wsi_ai/knowledge/identity.py",
        "src/ai/wsi_ai/retrieval/__init__.py",
        "src/ai/wsi_ai/retrieval/config.py",
        "src/ai/wsi_ai/retrieval/evidence_pack.py",
        "src/ai/wsi_ai/generation/versions.py",
        "experiments/configs/eval_protocol_rag.frozen.json",
        "experiments/configs/eval_protocol_rag.yaml",
        "knowledge/sources.lock.yaml",
    ):
        assert covered(path), path
    assert not covered("src/ai/wsi_ai/release.py")  # the freeze tool itself is not an evaluated input
    assert all(not p.startswith(("/", "~")) for p in rel.DEFAULT_FROZEN_PATTERNS)


def test_default_patterns_match_the_real_tracked_tree() -> None:
    try:
        tree = rel.compute_frozen_tree(REPO, list(rel.DEFAULT_FROZEN_PATTERNS))
    except rel.ReleaseError as exc:
        if "git work tree" in str(exc):
            pytest.skip("the repository root is not a git work tree")
        raise
    files = {path for path, _ in tree.files}
    assert {
        "src/ai/wsi_ai/knowledge/chunking.py",
        "src/ai/wsi_ai/knowledge/kg.py",
        "src/ai/wsi_ai/retrieval/selection.py",
        "src/ai/wsi_ai/knowledge/index_build.py",
        "src/ai/wsi_ai/generation/safety/engine.py",
    } <= files
    assert not any("__pycache__" in path for path in files)


# ----------------------------------------------------------------------------- demo block
def test_write_demo_block_has_no_slide_ids(tmp_path: Path) -> None:
    repo, target, release = _seeded_release_file(tmp_path)
    before = target.read_text()
    ids = ["slide_0123456789abcdef", "slide_fedcba9876543210", "slide_00000000000000aa"]
    digest = rel.slide_ids_sha256(ids)
    assert digest == rel.slide_ids_sha256(reversed(ids))
    assert digest == __import__("hashlib").sha256("\n".join(sorted(ids)).encode()).hexdigest()

    rel.write_demo_block(target, ["LUAD typical", "LUSC typical", "misprediction"], digest)
    after = target.read_text()
    assert after[: after.index("\ndemo:")] == before[: before.index("\ndemo:")]
    assert not any(slide_id in after for slide_id in ids)
    assert re.search(r"slide_[0-9a-f]{16}", after) is None
    loaded = rel.load_release(target)
    assert loaded.demo == {
        "roles": ["LUAD typical", "LUSC typical", "misprediction"],
        "slide_ids_sha256": digest,
        "languages": ["en", "vi"],
    }
    assert rel.Release(**{**loaded.__dict__, "demo": release.demo}) == release
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".release")] == []

    # an absent demo block is appended, a present one replaced
    target.write_text(after[: after.index("\n# trailing comment before demo")] + "\n")
    rel.write_demo_block(target, ["only"], digest, languages=("en",))
    assert rel.load_release(target).demo["languages"] == ["en"]
    rel.write_demo_block(target, ["only"], digest)
    assert rel.load_release(target).demo["languages"] == ["en", "vi"]
    assert target.read_text().count("demo:") == 1


@pytest.mark.parametrize(
    ("roles", "digest", "languages"),
    [
        (["slide_0123456789abcdef"], HEX_A, ("en",)),
        (["TCGA-AB-1234"], HEX_A, ("en",)),
        (["/home/someone/slide"], HEX_A, ("en",)),
        (["ok", "ok"], HEX_A, ("en",)),
        ([], HEX_A, ("en",)),
        ("LUAD", HEX_A, ("en",)),
        (["ok"], "abc", ("en",)),
        (["ok"], HEX_A, ()),
        (["ok"], HEX_A, ("english",)),
        (["ok"], HEX_A, "en"),
    ],
)
def test_write_demo_block_rejects_anything_that_could_name_a_slide(tmp_path: Path, roles, digest, languages) -> None:
    _, target, _ = _seeded_release_file(tmp_path)
    before = target.read_bytes()
    with pytest.raises(rel.ReleaseError):
        rel.write_demo_block(target, roles, digest, languages)
    assert target.read_bytes() == before


def test_slide_ids_sha256_refuses_empty_and_duplicate_ids() -> None:
    for bad in ([], ["a", "a"], [""], [1]):
        with pytest.raises(rel.ReleaseError):
            rel.slide_ids_sha256(bad)  # type: ignore[arg-type]


# ----------------------------------------------------------------------------- YAML hygiene
def _hygiene_findings(path: Path) -> list[str]:
    import yaml

    from wsi_ai.privacy import INTERNAL_ID, TCGA_BARCODE
    from wsi_ai.runtime.paths import is_absolute_path_string

    text = path.read_text()
    findings = [kind for kind, rx in (("barcode", TCGA_BARCODE), ("internal id", INTERNAL_ID)) if rx.search(text)]

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                walk(key)
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, str) and is_absolute_path_string(node):
            findings.append("absolute path")

    walk(yaml.safe_load(text))
    return findings


def test_release_yaml_has_no_absolute_paths_or_barcodes(tmp_path: Path) -> None:
    repo, target, _ = _seeded_release_file(tmp_path)
    rel.write_demo_block(target, ["LUAD typical", "misprediction"], rel.slide_ids_sha256(["slide_0123456789abcdef"]))
    rel.freeze_release(target, repo, "hygiene sample")
    assert _hygiene_findings(target) == []
    rel.load_release(target)

    # the scan itself works: a leaking copy is caught by the file-level checks and refused by the loader
    leaky = tmp_path / "leaky.yaml"
    leaky.write_text(target.read_text().replace("release: 1.0.0", "release: /home/someone/rel TCGA-AB-1234"))
    assert "barcode" in _hygiene_findings(leaky)
    with pytest.raises(rel.ReleaseError):
        rel.load_release(leaky)

    if RELEASE_V1.exists():  # the real file, once 18-21 has written it
        assert _hygiene_findings(RELEASE_V1) == []
        rel.load_release(RELEASE_V1)


def test_frozen_tree_matches_release() -> None:
    if not RELEASE_V1.exists():
        pytest.skip("release_v1.yaml absent; created by 18-21")
    release = rel.load_release(RELEASE_V1)
    tree = rel.compute_frozen_tree(REPO, list(release.frozen_tree.patterns))
    assert tree.sha256 == release.frozen_tree.sha256
    assert tree.files == release.frozen_tree.files
