"""Generate the M1 walkthrough notebook (lab layout: PHẦN 1..11, Vietnamese text).

A read-mostly companion to the two M1 runs: it re-checks the same pins as the signed CV notebook
(``phase20b_m1_cv``) and the refit notebook (``phase20d_m1_refit``), then walks through every step of
M1 on the real development data (data, Phikon-v2 features, grid coordinates, the 5x3 split, the
Hilbert-ordered bidirectional Mamba mixer, the training recipe), reads the signed CV and refit outputs
instead of re-training them, and ends with attention maps on a few development slides.

Optional: ``RUN_REPLAY = True`` (cell 6.3) re-trains the single unit r0f0 into scratch to show the training
loop; its numbers are a reproduction check only, never a new result. Nothing here touches a held-out slide.
"""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent


def markdown(source: str) -> dict:
    return {"cell_type": "markdown", "metadata": {},
            "source": textwrap.dedent(source).strip().splitlines(True)}


def code(source: str) -> dict:
    return {
        "cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
        "source": textwrap.dedent(source).strip().splitlines(True),
    }


cells = [
    # ------------------------------------------------------------------------------------------------ intro
    markdown("""
    # M1 — MambaMIL trên Phikon-v2: phân loại LUAD / LUSC (walkthrough theo từng bước)

    Notebook này trình bày lại **toàn bộ pipeline của M1** theo bố cục một bài lab: mỗi phần có *mục tiêu*,
    *đầu vào/đầu ra* và một ô kiểm tra trên dữ liệu thật. Notebook **không huấn luyện lại** CV đã ký: kết quả được đọc từ
    output của run đã ký (`wsi-k20b-mamba-cv` version 2) và run refit (`wsi-phase20d-m1-refit`; checkpoint đăng ký trong
    app là version 3, ô 1.4 báo version nào đang được gắn), sau khi
    kiểm tra lại các pin (code, protocol, split, cache, learning rate, image, kernel).

    ### Sơ đồ quy trình

    `120 slide phát triển (LUAD/LUSC)` → `Phikon-v2: embedding 1.024 chiều/patch (K-04, đã chạy trước)` →
    `Tọa độ lưới (row, col)` → `5-fold × 3 repeats` → `M1: Linear 1.024→256 + ReLU + dropout` →
    `Hilbert order` → `Mamba hai chiều (LN + residual)` → `Trả về thứ tự gốc` → `Gated attention theo lớp → logits` →
    `CV 15/15` → `Refit 2 epoch + temperature` → `Attention map`

    ### Cài đặt Kaggle trước khi chạy

    1. **Accelerator: GPU T4 ×2**, **Internet: On**, *Environment → Pin to original environment* (image được kiểm tra ở 1.2).
    2. *Add Input* — datasets riêng tư: `honolulu0630/wsi-code-20d` (git bundle), `honolulu0630/wsi-cohort-meta`,
       `honolulu0630/wsi-feat-phikon2-dev` (version 1), `honolulu0630/wsi-wheels-t4`;
       notebook outputs: `honolulu0630/wsi-k20b-mamba-cv` (CV đã ký) và `honolulu0630/wsi-phase20d-m1-refit` (refit).
    3. *Run All*, rồi *Save Version*. Kết quả nằm ở `/kaggle/working/m1-lab` (tab **Output**).

    **Quy tắc:** tập held-out không có trên Kaggle (`test_access_count = 0`); log chỉ in số đếm, `slide_id` và
    `patient_key`, không in barcode TCGA hay GDC id; trọng số Phikon-v2 không có trong notebook này (chỉ dùng embedding đã trích).
    Attention là **tín hiệu liên quan theo patch, không phải vị trí khối u**.
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 1
    markdown("""
    ---
    ## PHẦN 1 — Môi trường chạy

    **Mục tiêu:** dùng đúng code bundle, đúng image Kaggle đã pin, đúng CUDA wheels của Mamba, và chứng minh
    kernel CUDA cho cùng kết quả với bản scan tham chiếu bằng PyTorch.

    **Đầu ra:** `SHA`, `ENV`, `KERNEL` (ghi vào manifest ở PHẦN 11).
    """),
    markdown("""
    ### 1.1. Chọn và kiểm tra code bundle

    Bundle là một `git bundle` bất biến. Commit phải chứa commit `2598d9db` (nơi learning rate chung được đóng băng)
    và cây làm việc phải sạch.
    """),
    code("""
    # 1.1 — Code bundle
    import glob, hashlib, json, os, shutil, subprocess, sys, time
    from pathlib import Path

    EXPECTED_SHA = None              # tuỳ chọn: commit ngắn của bundle, để dừng sớm nếu gắn nhầm version
    BINDING_COMMIT = "2598d9db"      # commit đóng băng learning rate chung (phải là tổ tiên)
    KIN, KWORK = "/kaggle/input", "/kaggle/working"
    OUT = f"{KWORK}/m1-lab"
    FIG = f"{OUT}/figures"
    CODE, W = "/tmp/wsi-code", "/tmp/wsi"
    T0 = time.time()
    os.makedirs(FIG, exist_ok=True)

    def sha256_file(path):
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(8 * 1024**2), b""):
                h.update(block)
        return h.hexdigest()

    bundles = sorted(glob.glob(f"{KIN}/**/wsi-code-*.bundle", recursive=True))
    assert len(bundles) == 1, f"cần đúng một code bundle; tìm thấy {len(bundles)}"
    if os.path.isdir(CODE):
        shutil.rmtree(CODE)
    subprocess.run(["git", "clone", "-q", bundles[0], CODE], check=True)
    SHA = subprocess.check_output(["git", "-C", CODE, "rev-parse", "HEAD"], text=True).strip()
    if EXPECTED_SHA:
        assert SHA.startswith(EXPECTED_SHA), f"bundle là {SHA[:12]}, cần {EXPECTED_SHA}"
    subprocess.run(["git", "-C", CODE, "merge-base", "--is-ancestor", BINDING_COMMIT, SHA], check=True)
    assert not subprocess.check_output(["git", "-C", CODE, "status", "--porcelain"], text=True).strip()
    BUNDLE_SHA = sha256_file(bundles[0])
    BINDING = f"{CODE}/experiments/configs/phase19_run_binding.json"
    binding = json.load(open(BINDING, encoding="utf-8"))
    assert binding["status"] == "frozen"
    BINDING_SHA = sha256_file(BINDING)
    print({"code_sha": SHA, "bundle_sha256": BUNDLE_SHA, "binding_sha256": BINDING_SHA})
    """),
    markdown("""
    ### 1.2. Cài `wsi_ai` từ bundle và kiểm tra image / GPU

    Image phải là image đã pin của protocol (digest `fc720c15…`). Nếu Kaggle báo tên registry khác nhưng cùng digest,
    notebook vẫn chạy phần đọc kết quả, chỉ tắt bước huấn luyện lại 6.3 (runner yêu cầu đúng chuỗi image).
    """),
    code("""
    # 1.2 — Cài đặt + image + GPU
    install = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir", "-e",
                              f"{CODE}/src/ai[ml]"], capture_output=True, text=True)
    print(install.stderr[-1500:])
    assert install.returncode == 0, "cài wsi_ai[ml] thất bại"
    import importlib, torch
    if f"{CODE}/src/ai" not in sys.path:
        sys.path.insert(0, f"{CODE}/src/ai")
    if f"{CODE}/experiments" not in sys.path:
        sys.path.insert(0, f"{CODE}/experiments")
    importlib.invalidate_caches()
    import wsi_ai
    assert wsi_ai.__file__.startswith(CODE), wsi_ai.__file__
    EXPECTED_IMAGE = "gcr.io/kaggle-gpu-images/python@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf"
    IMAGE = os.environ.get("KAGGLE_DOCKER_IMAGE") or ""
    assert IMAGE.endswith(EXPECTED_IMAGE.split("@")[1]), f"image không phải image đã pin: {IMAGE}"
    IMAGE_EXACT = IMAGE == EXPECTED_IMAGE
    assert torch.cuda.device_count() >= 1 and all("T4" in torch.cuda.get_device_name(i)
                                                  for i in range(torch.cuda.device_count()))
    DEVICE, SCAN = "cuda", "kernel"
    ENV = {"image": IMAGE, "image_exact": IMAGE_EXACT, "torch": torch.__version__, "cuda": torch.version.cuda,
           "gpu_names": [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]}
    print(ENV)
    """),
    markdown("""
    ### 1.3. CUDA wheels của Mamba và parity kernel ↔ tham chiếu

    `causal-conv1d` và `mamba-ssm` không có wheel cho T4 (sm_75) với PyTorch này, nên dùng wheel đã build sẵn trong
    `wsi-wheels-t4`, kiểm tra SHA-256. Sau đó test `kernel == reference` (atol 2e-3) và các test hợp đồng của mixer phải pass
    trước khi đọc bất kỳ bag có nhãn nào.
    """),
    code("""
    # 1.3 — Wheels + parity + test hợp đồng
    WHEELS = {"causal_conv1d-1.7.0": None, "mamba_ssm-2.3.2.post1": None}
    found = sorted(glob.glob(f"{KIN}/**/*.whl", recursive=True))
    sums_files = sorted(glob.glob(f"{KIN}/**/wsi-wheels-t4/SHA256SUMS.txt", recursive=True)) or \\
                 [p for p in sorted(glob.glob(f"{KIN}/**/SHA256SUMS.txt", recursive=True))
                  if any(os.path.dirname(w) == os.path.dirname(p) for w in found)]
    assert sums_files, "BLOCKED: gắn honolulu0630/wsi-wheels-t4 (thiếu SHA256SUMS.txt)"
    pinned = dict(line.split()[::-1] for line in open(sums_files[0], encoding="utf-8") if line.strip())
    for prefix in WHEELS:
        hits = [w for w in found if os.path.basename(w).startswith(prefix)]
        assert len(hits) == 1, f"BLOCKED: cần đúng một wheel {prefix}, tìm thấy {len(hits)}"
        digest = sha256_file(hits[0])
        assert pinned.get(os.path.basename(hits[0])) == digest, f"SHA-256 của {prefix} khác SHA256SUMS.txt"
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", hits[0]], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-1500:]
        WHEELS[prefix] = digest
    env_pt = {**os.environ, "TMPDIR": "/tmp/pt"}; os.makedirs("/tmp/pt", exist_ok=True)
    k = subprocess.run([sys.executable, "-m", "pytest", "-o", "addopts=", "-v", "-rs", "-p", "no:cacheprovider",
                        "tests/test_mamba_mixer.py::test_kernel_matches_reference_when_available"],
                       cwd=f"{CODE}/src/ai", capture_output=True, text=True, env=env_pt)
    assert "PASSED" in k.stdout, "parity kernel ↔ reference không pass: " + k.stdout[-800:]
    t = subprocess.run([sys.executable, "-m", "pytest", "-o", "addopts=", "-q", "-p", "no:cacheprovider",
                        "tests/test_context_mil_contract.py", "tests/test_mamba_mixer.py", "tests/test_hilbert.py"],
                       cwd=f"{CODE}/src/ai", capture_output=True, text=True, env=env_pt)
    print(t.stdout[-800:]); assert t.returncode == 0, "test hợp đồng / Mamba / Hilbert thất bại"
    KERNEL = {"wheels_sha256": WHEELS, "kernel_parity": "passed", "tests": t.stdout.strip().splitlines()[-1]}
    print(KERNEL)
    """),
    markdown("""
    ### 1.4. Tìm output của run CV đã ký và run refit

    Cả hai được gắn dưới dạng *notebook output*. Manifest của CV phải ghi đúng binding learning rate, protocol đã ký,
    15/15 lượt và learning rate 1e-4.
    """),
    code("""
    # 1.4 — Output CV đã ký + refit
    cv_summaries = sorted(glob.glob(f"{KIN}/**/runs/M1/lr1e-4/summary.json", recursive=True))
    assert len(cv_summaries) == 1, f"cần đúng một output CV của M1; tìm thấy {len(cv_summaries)}"
    CV_RUN_DIR = os.path.dirname(cv_summaries[0])
    cv_manifests = sorted(glob.glob(f"{KIN}/**/phase20b-m1-cv/run_manifest.json", recursive=True))
    assert len(cv_manifests) == 1
    CV_MANIFEST = json.load(open(cv_manifests[0], encoding="utf-8"))
    assert CV_MANIFEST["schema"] == "phase20b-m1-cv-run/1" and CV_MANIFEST["variant"] == "M1"
    assert CV_MANIFEST["n_units_completed"] == CV_MANIFEST["n_units_expected"] == 15
    assert CV_MANIFEST["binding_sha256"] == BINDING_SHA == "373ccf14eae2ccfbadc6f5854841882d68a72172c8dfde1a7ba1ae582dd3c996"
    assert CV_MANIFEST["protocol_sha256"] == "7f6d4242f1ba6e09d4c6ba3040990312f94801004727810262df6183ec3d7799"
    assert CV_MANIFEST["selected_learning_rate"] == 1e-4
    CV_CONFIG = json.load(open(f"{CV_RUN_DIR}/run_config.json", encoding="utf-8"))
    assert CV_CONFIG["protocol_status"] == "signed" and not CV_CONFIG["deviations"]

    refit_results = sorted(glob.glob(f"{KIN}/**/phase20d-m1-refit/M1/refit_result.json", recursive=True))
    assert len(refit_results) == 1, f"cần đúng một output refit; tìm thấy {len(refit_results)}"
    REFIT_DIR = os.path.dirname(refit_results[0])
    REFIT_RESULT = json.load(open(refit_results[0], encoding="utf-8"))
    ckpts = sorted(glob.glob(f"{REFIT_DIR}/checkpoint/*/checkpoint.json"))
    assert len(ckpts) == 1
    REFIT_CKPT = os.path.dirname(ckpts[0])
    assert sha256_file(f"{REFIT_CKPT}/model_weights.pt") == REFIT_RESULT["weights_sha256"]
    # Checkpoint đăng ký trong app = refit version 3. Kaggle gắn version mới nhất của output nếu không chọn version.
    REGISTERED_REFIT_WEIGHTS = "4378eeaf3244912f36fe77caa839e63392bfb800fdde841c4a73588dd9a8458b"
    REFIT_IS_REGISTERED = REFIT_RESULT["weights_sha256"] == REGISTERED_REFIT_WEIGHTS
    print({"cv_code_sha": CV_MANIFEST["code_sha"][:12], "cv_units": CV_MANIFEST["n_units_completed"],
           "refit_status": REFIT_RESULT["status"], "refit_epochs": REFIT_RESULT["epochs"],
           "refit_weights": REFIT_RESULT["weights_sha256"][:12], "refit = checkpoint đăng ký (v3)": REFIT_IS_REGISTERED})
    if not REFIT_IS_REGISTERED:
        print("Lưu ý: output refit được gắn KHÔNG phải version 3 (checkpoint đăng ký trong app). "
              "Cùng công thức (2 epoch, cùng T), nhưng trọng số khác; chọn version 3 khi Add Input để khớp app.")
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 2
    markdown("""
    ---
    ## PHẦN 2 — Dữ liệu: 120 slide phát triển

    **Dữ liệu:** M1 dùng **120 slide phát triển, tương ứng 120 bệnh nhân**, nhãn **LUAD / LUSC**. Tập held-out
    (30 bệnh nhân) **không được đưa lên Kaggle**: bản handoff đã xoá mọi dòng held-out, nên `test_access_count = 0`.

    **Cách chứng minh:** `derive_dev_pins.py derive` kiểm tra P1–P4: mọi file khớp `SHA256SUMS` của handoff (P1); task config,
    split và registry trỏ về cùng các file gốc (P2); 120 dòng dev, 0 dòng held-out (P3); chia lại 5×3 trên bảng 120 dòng
    tái tạo đúng 15 lượt của split đã đóng băng (P4).

    **Đầu ra:** `dev_subset_proof.json`, bảng số đếm theo lớp.
    """),
    code("""
    # 2.1 — Dev-subset proof (P1–P4)
    IN_META = sorted(glob.glob(f"{KIN}/**/cohort-meta/data", recursive=True))
    SUMS = sorted(glob.glob(f"{KIN}/**/handoff-SHA256SUMS.txt", recursive=True))
    assert len(IN_META) == len(SUMS) == 1, "thiếu hoặc trùng metadata cohort"
    for sub in ("raw", "splits"):
        if not os.path.isdir(f"{W}/data/{sub}"):
            shutil.copytree(f"{IN_META[0]}/{sub}", f"{W}/data/{sub}")
    SPLIT = f"{W}/data/splits/tcga_nsclc_luad_lusc/cv_split_v1.json"
    PINS = f"{W}/data/splits/tcga_nsclc_luad_lusc/dev_subset"
    proof_cmd = [sys.executable, f"{CODE}/experiments/datasets/tcga_nsclc/derive_dev_pins.py", "derive",
                 "--task-config", f"{CODE}/experiments/configs/tcga_nsclc_luad_lusc.yaml",
                 "--label-csv", f"{W}/data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv",
                 "--selection-csv", f"{W}/data/raw/tcga_nsclc/manifest/selection_v1.csv", "--split", SPLIT,
                 "--registry", f"{W}/data/splits/tcga_nsclc_luad_lusc/cohort_extractions_v1.json",
                 "--handoff-sums", SUMS[0], "--out-dir", PINS]
    proof = subprocess.run(proof_cmd, cwd=f"{CODE}/src/ai", capture_output=True, text=True)
    print(proof.stdout[-1200:], proof.stderr[-1200:])
    assert proof.returncode == 0, "dev-subset proof thất bại"
    shutil.copy2(f"{PINS}/dev_subset_proof.json", OUT)
    SPLIT_SHA = sha256_file(SPLIT)
    assert SPLIT_SHA == "1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e"
    print({"split_sha256": SPLIT_SHA})
    """),
    code("""
    # 2.2 — Bảng dữ liệu phát triển (chỉ số đếm)
    import numpy as np
    import pandas as pd
    from IPython.display import display
    import run_context_cv as rcv
    from wsi_ai.tasks.labels import patient_key

    _inputs0 = rcv.load_inputs(Path(PINS), Path(SPLIT))
    TASK = _inputs0["task"]
    CLASS_NAMES = list(TASK.class_names)
    samples = _inputs0["dataset"].samples
    PKEY = {s.slide_id: patient_key(TASK.task_id, s.patient_id) for s in samples}
    LABEL = {s.slide_id: s.label_index for s in samples}
    n_test_rows = sum(1 for s in samples if s.split == "test")
    data_table = (pd.DataFrame({"class": [s.class_label for s in samples], "patient": [PKEY[s.slide_id] for s in samples]})
                  .groupby("class").agg(slides=("patient", "size"), patients=("patient", "nunique")))
    display(data_table)
    assert len(samples) == 120 and len(set(PKEY.values())) == 120 and n_test_rows == 0
    print({"classes": CLASS_NAMES, "dev_slides": len(samples), "dev_patients": len(set(PKEY.values())),
           "held_out_rows_on_kaggle": n_test_rows})
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 3
    markdown("""
    ---
    ## PHẦN 3 — Đặc trưng Phikon-v2 và tọa độ patch

    **Trích xuất đặc trưng:** Phikon-v2 đã được chạy trước (Kaggle K-04) để tạo **embedding 1.024 chiều cho từng patch**
    của 120 slide. M1 nhận các embedding này làm đầu vào; **encoder Phikon-v2 không được fine-tune**.

    **Tọa độ patch:** mỗi patch có tọa độ level-0 trong bảng patch của manifest; chia cho bước lưới (stride level-0) được
    **ô lưới nguyên `(row, col)`**. Hàng `i` của embedding và hàng `i` của tọa độ là **cùng một patch** (hợp đồng của cache).

    **Đầu ra:** bảng thống kê số patch/bag, kiểm tra căn hàng feature ↔ tọa độ cho cả 120 slide.
    """),
    code("""
    # 3.1 — Pin cache K-04 (manifest SHA, 120/120) và extraction map
    def feature_root(path):
        return os.path.isdir(path) and any(os.path.isdir(f"{slide}/features")
                                            for slide in glob.glob(f"{path}/slide_*"))
    feature_inputs = [p for p in sorted(glob.glob(f"{KIN}/**/wsi-feat-phikon2-dev*", recursive=True)) if feature_root(p)]
    manifests = sorted(glob.glob(f"{KIN}/**/k04/k04_manifest.json", recursive=True))
    coverages = sorted(glob.glob(f"{KIN}/**/k04/cohort_features_dev_v1.json", recursive=True))
    maps = sorted(glob.glob(f"{KIN}/**/k04/extraction_map_v1.json", recursive=True))
    assert len(feature_inputs) == len(manifests) == len(coverages) == len(maps) == 1
    coverage = json.load(open(coverages[0], encoding="utf-8"))
    assert coverage["summary"]["n_ok"] == coverage["summary"]["n_slides"] == 120
    EMAP = f"{PINS}/extraction_map_v1.json"
    shutil.copy2(maps[0], EMAP)
    emap = json.load(open(EMAP, encoding="utf-8"))
    assert emap["complete"] and emap["n_slides"] == 120
    assert coverage["cohort_extractions_sha256"] == emap["rehosted_registry_sha256"]
    FEAT = f"{W}/feat"
    if not os.path.isdir(FEAT):
        shutil.copytree(feature_inputs[0], FEAT)
    MANIFEST = manifests[0]
    MANIFEST_SHA = sha256_file(MANIFEST)
    assert MANIFEST_SHA == "0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920"
    assert CV_MANIFEST["split_sha256"] == SPLIT_SHA and CV_MANIFEST["cache_manifest_sha256"] == MANIFEST_SHA
    print({"k04_version": 1, "manifest_sha256": MANIFEST_SHA, "coverage": coverage["summary"]["n_ok"]})
    """),
    code("""
    # 3.2 — Bag của 120 slide và số patch mỗi bag
    import torch
    from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags

    INPUTS = rcv.load_inputs(Path(PINS), Path(SPLIT), Path(EMAP))
    DEV_IDS = sorted(INPUTS["dataset"].by_slide_id())
    BAGS, missing, _notes = resolve_bags(Path(FEAT), INPUTS["dataset"], DEV_IDS, FeatureSelector(encoder_id="phikon_v2"),
                                         extraction_ids=INPUTS["extraction_ids"])
    assert not missing and len(BAGS) == 120, f"thiếu bag: {len(missing)}"
    BAG_BY_ID = {b.slide_id: b for b in BAGS}

    def load_bag(bag, *, training=False, max_instances=None, seed=0, epoch=0):
        # Một bag: (embedding [N, 1024], tọa độ lưới [N, 2] int64, nhãn, slide_id) — đúng đường đọc của runner.
        ds = FeatureBagDataset([bag], training=training, max_instances=max_instances, seed=seed, with_coords=True)
        ds.set_epoch(epoch)
        return ds[0]

    counts = np.array([b.patch_count for b in BAGS])
    MAX_FULL_BAG = int(CV_CONFIG["model"]["max_full_bag"])
    bag_stats = pd.Series({"slides": len(counts), "tổng patch": int(counts.sum()), "min": int(counts.min()),
                           "median": int(np.median(counts)), "p90": int(np.percentile(counts, 90)),
                           "max": int(counts.max()), "max_full_bag": MAX_FULL_BAG})
    display(bag_stats.to_frame("Phikon-v2 bags"))
    assert counts.max() <= MAX_FULL_BAG, "một bag vượt max_full_bag"

    import matplotlib.pyplot as plt
    plt.figure(figsize=(7, 3))
    plt.hist(counts, bins=30)
    plt.axvline(MAX_FULL_BAG, color="r", ls="--", label=f"max_full_bag = {MAX_FULL_BAG:,}")
    plt.xlabel("Số patch trong một bag"); plt.ylabel("Số slide"); plt.legend(); plt.title("Kích thước bag (120 slide phát triển)")
    plt.tight_layout(); plt.savefig(f"{FIG}/bag_sizes.png", dpi=120); plt.show()
    """),
    code("""
    # 3.3 — Feature và tọa độ giữ đúng hàng (cả 120 slide)
    import h5py
    from wsi_ai.features.feature_store import FEATURES_H5, FeatureCacheEntry
    from wsi_ai.models.coords import coords_for_cache

    problems, dims = [], set()
    for bag in BAGS:
        entry = FeatureCacheEntry(bag.feature_id, bag.feature_dir, bag.feature_manifest)
        with h5py.File(str(entry.directory / FEATURES_H5), "r") as f:
            n_emb, dim = f["embeddings"].shape
        cells = coords_for_cache(entry)
        dims.add(int(dim))
        ok = (n_emb == len(cells) == bag.patch_count and cells.dtype == np.int64 and cells.min() >= 0
              and len(np.unique(cells, axis=0)) == len(cells))
        if not ok:
            problems.append(bag.slide_id)
    assert not problems and dims == {1024}, f"{len(problems)} bag lệch hàng / trùng ô; dims={dims}"
    print(f"120/120 bag: số hàng embedding == số hàng tọa độ, dim = 1024, mỗi ô lưới (row, col) chứa đúng một patch")

    # Ví dụ: 5 hàng đầu của một bag (tọa độ level-0 → ô lưới)
    example = BAGS[0]
    entry = FeatureCacheEntry(example.feature_id, example.feature_dir, example.feature_manifest)
    table = entry.load_patch_table()
    cells = coords_for_cache(entry)
    display(pd.DataFrame({"patch_index": table["patch_index"][:5], "x_level0": table["x_level0"][:5],
                          "y_level0": table["y_level0"][:5], "row": cells[:5, 0], "col": cells[:5, 1]}))
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 4
    markdown("""
    ---
    ## PHẦN 4 — Chia dữ liệu đánh giá: 5-fold × 3 repeats

    M1 chạy **5-fold × 3 repeats** trên 120 slide phát triển = **15 lượt**. Mỗi lượt có ba vai trò, không giao nhau:

    | Vai trò | Dùng để |
    |---|---|
    | **train** | cập nhật trọng số |
    | **inner validation** | chọn epoch (early stopping, ReduceLROnPlateau) |
    | **outer validation** | đánh giá fold (ROC-AUC, balanced accuracy, macro-F1) |

    Trong mỗi repeat, 5 tập outer validation phủ đúng 120 slide một lần. Đây **không phải** một lần chia
    train/validation/test cố định: mỗi slide được đánh giá 3 lần, bởi 3 mô hình khác nhau, và chưa lần nào là held-out.
    Split được đóng băng (SHA `1809edae…`) trước khi huấn luyện.
    """),
    code("""
    # 4.1 — 15 lượt và kiểm tra vai trò
    rows = []
    for u in INPUTS["units"]:
        roles = {r: set(u[r]) for r in ("train", "inner_val", "outer_val")}
        pk = {r: {PKEY[s] for s in ids} for r, ids in roles.items()}
        assert not (pk["train"] & pk["inner_val"] or pk["train"] & pk["outer_val"] or pk["inner_val"] & pk["outer_val"]), \\
            "một bệnh nhân nằm ở hai vai trò"
        outer_labels = [LABEL[s] for s in u["outer_val"]]
        rows.append({"unit": f"r{u['repeat']}f{u['fold']}", "seed": u["seed"], "train": len(u["train"]),
                     "inner_val": len(u["inner_val"]), "outer_val": len(u["outer_val"]),
                     f"outer {CLASS_NAMES[0]}": outer_labels.count(0), f"outer {CLASS_NAMES[1]}": outer_labels.count(1)})
    UNITS = pd.DataFrame(rows).set_index("unit")
    display(UNITS)
    for rep in sorted({u["repeat"] for u in INPUTS["units"]}):
        outer = [s for u in INPUTS["units"] if u["repeat"] == rep for s in u["outer_val"]]
        assert sorted(outer) == DEV_IDS, f"repeat {rep}: outer validation không phủ đúng 120 slide"
    print("15 lượt; mỗi repeat: outer validation phủ 120/120 slide đúng một lần; không bệnh nhân nào ở hai vai trò")
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 5
    markdown("""
    ---
    ## PHẦN 5 — Kiến trúc M1

    M1 = phần chung `context_mil` (giống P1-cls và T1) + **mixer Mamba**. Chỉ mixer khác giữa các model so sánh.

    | Bước | Phép tính | Kích thước |
    |---|---|---|
    | Chiếu đặc trưng | `Linear(1024→256) → ReLU → Dropout(0,25)` | `[N, 1024] → [N, 256]` |
    | Sắp xếp patch | Hilbert order trên ô lưới `(row, col)` | hoán vị của `N` hàng |
    | Mamba mixer | `x + Mamba_fwd(LN(x)) + flip(Mamba_bwd(flip(LN(x))))`; `d_model=256, d_state=16, d_conv=4, expand=2`; **không** positional encoding Fourier | `[N, 256]` |
    | Trả về thứ tự gốc | hoán vị ngược | `[N, 256]` |
    | Phân loại | gated attention **riêng cho LUAD và LUSC**: `a = softmax(W·(tanh(V·h) ⊙ σ(U·h)))`, logit lớp `k` = `Σᵢ aᵢₖ · (C·hᵢ)ₖ` | `[N, 2]` attention → `[2]` logits |

    Mamba là mô hình chuỗi, nên thứ tự đưa vào quan trọng. **Hilbert order** giữ các patch gần nhau trên slide ở gần nhau
    trong chuỗi, tốt hơn thứ tự theo hàng (raster), vốn nhảy cả chiều rộng slide ở mỗi lần xuống dòng. Vì thứ tự chỉ phụ
    thuộc vào tọa độ, xáo trộn các hàng `(feature, tọa độ)` cùng nhau không đổi kết quả (kiểm tra ở 5.4).

    Notebook dùng trọng số của **checkpoint refit** để minh hoạ (cấu hình trùng với run CV đã ký).
    """),
    code("""
    # 5.1 — Dựng M1 từ checkpoint refit, đếm tham số
    import copy
    from wsi_ai.models.checkpoint import load_checkpoint
    from wsi_ai.models.factory import build_model

    def load_m1(directory, scan=None):
        # Đọc checkpoint (kiểm tra hợp đồng + SHA trọng số); scan cho phép đổi đường scan (kernel ↔ reference).
        contract, base = load_checkpoint(Path(directory), device="cpu")
        cfg = copy.deepcopy(contract.model_config)
        if scan:
            cfg["mixer_config"]["scan_backend"] = scan
        model = build_model(contract.architecture, cfg)
        model.load_state_dict(base.state_dict(), strict=True)
        return contract, model.to(DEVICE).eval()

    REFIT_CONTRACT, M1 = load_m1(REFIT_CKPT, scan=SCAN)
    cfg = REFIT_CONTRACT.model_config
    cv_model = {k: v for k, v in CV_CONFIG["model"].items()}
    assert {k: cfg[k] for k in cv_model} == cv_model, "cấu hình refit khác run CV đã ký"
    assert cfg["mixer"] == "mamba" and cfg["mixer_config"]["direction"] == "bi"
    assert cfg["mixer_config"]["positional_encoding"] is False and M1.mixer.position is None
    mc = M1.mixer.config
    assert (mc.d_model, mc.d_state, mc.d_conv, mc.expand, mc.ordering) == (256, 16, 4, 2, "hilbert")

    def n_params(module):
        return sum(p.numel() for p in module.parameters())
    display(pd.DataFrame({"tham số": {
        "instance_encoder (Linear 1024→256)": n_params(M1.instance_encoder),
        "mixer (LN + Mamba xuôi + Mamba ngược)": n_params(M1.mixer),
        "head (gated attention theo lớp + classifier)": n_params(M1.head),
        "tổng": n_params(M1)}}))
    print(M1)
    """),
    code("""
    # 5.2 — Hilbert order so với raster trên một slide thật
    from wsi_ai.models.hilbert import hilbert_order

    demo_bag = sorted(BAGS, key=lambda b: b.patch_count)[len(BAGS) // 4]     # một bag nhỏ-vừa, dễ nhìn
    _emb, demo_coords, _y, demo_sid = load_bag(demo_bag)
    cells = demo_coords.numpy()
    orders = {"raster (theo hàng)": np.lexsort((cells[:, 1], cells[:, 0])), "Hilbert": hilbert_order(cells)}
    aspect = (np.ptp(cells[:, 0]) + 1) / (np.ptp(cells[:, 1]) + 1)
    fig, axes = plt.subplots(1, 2, figsize=(12, min(9, 6 * aspect + 1.2)))
    rows = []
    for ax, (name, order) in zip(axes, orders.items()):
        seq = cells[order]
        jumps = np.linalg.norm(np.diff(seq, axis=0).astype(float), axis=1)
        rows.append({"thứ tự": name, "bước trung bình (ô)": round(float(jumps.mean()), 2),
                     "tỉ lệ bước > 1,5 ô": round(float((jumps > 1.5).mean()), 3), "bước lớn nhất (ô)": round(float(jumps.max()), 1)})
        ax.plot(seq[:, 1], seq[:, 0], lw=0.4, color="0.6")
        ax.scatter(seq[:, 1], seq[:, 0], c=np.arange(len(seq)), s=4, cmap="viridis")
        ax.set_title(f"{name}: {len(seq):,} patch"); ax.invert_yaxis(); ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])
    plt.suptitle(f"Chuỗi patch đưa vào Mamba (màu = vị trí trong chuỗi) — {demo_sid}")
    plt.tight_layout(); plt.savefig(f"{FIG}/hilbert_vs_raster.png", dpi=120); plt.show()
    display(pd.DataFrame(rows).set_index("thứ tự"))
    """),
    code("""
    # 5.3 — Một lượt forward trên full bag, từng bước
    emb, coords, y, sid = load_bag(demo_bag)
    x, c = emb.to(DEVICE), coords.to(DEVICE)
    with torch.no_grad():
        h = M1.instance_encoder(x)                         # [N, 256]
        perm = torch.as_tensor(hilbert_order(coords.numpy()), device=DEVICE)
        mixed = M1.mixer(h, c)                             # Hilbert → Mamba 2 chiều → thứ tự gốc
        logits, att, contrib = M1.head(mixed)              # att [N, 2]: một phân phối attention cho mỗi lớp
        full = M1(x, coords=c)
    assert torch.allclose(full.logits, logits, atol=1e-5)
    assert torch.allclose(att.sum(0), torch.ones(2, device=DEVICE), atol=1e-4)
    assert torch.allclose(contrib.sum(0), logits, atol=1e-4)
    display(pd.DataFrame([
        {"bước": "embedding Phikon-v2", "shape": tuple(x.shape)},
        {"bước": "chiếu 1024→256 + ReLU (+dropout khi train)", "shape": tuple(h.shape)},
        {"bước": "hoán vị Hilbert", "shape": tuple(perm.shape)},
        {"bước": "Mamba 2 chiều, trả về thứ tự gốc", "shape": tuple(mixed.shape)},
        {"bước": "attention theo lớp (mỗi cột tổng = 1)", "shape": tuple(att.shape)},
        {"bước": "logits", "shape": tuple(logits.shape)}]).set_index("bước"))
    print({"slide_id": sid, "nhãn": CLASS_NAMES[y], "logits": [round(float(v), 4) for v in logits],
           "scan": M1.mixer.last_backend})
    """),
    code("""
    # 5.4 — Xáo trộn hàng (feature, tọa độ) cùng nhau: thứ tự Hilbert không đổi → logits không đổi
    g = torch.Generator().manual_seed(0)
    shuffle = torch.randperm(x.shape[0], generator=g).to(DEVICE)
    with torch.no_grad():
        shuffled = M1(x[shuffle], coords=c[shuffle])
    diff = float((shuffled.logits - full.logits).abs().max())
    print({"max |Δ logit|": diff})
    assert diff < 1e-4
    """),
    code("""
    # 5.5 — Full bag: không chia chunk; giới hạn max_full_bag
    try:
        M1(x, instance_chunk_size=max(1, x.shape[0] // 2), coords=c)
        raise AssertionError("chunked forward lẽ ra phải bị từ chối")
    except ValueError as exc:
        print("Chia chunk bị từ chối:", exc)
    largest = max(BAGS, key=lambda b: b.patch_count)
    emb_l, coords_l, _yl, _sid_l = load_bag(largest)
    torch.cuda.reset_peak_memory_stats() if DEVICE == "cuda" else None
    t_start = time.time()
    with torch.no_grad():
        out_l = M1(emb_l.to(DEVICE), coords=coords_l.to(DEVICE))
    if DEVICE == "cuda":
        torch.cuda.synchronize()
    print({"bag lớn nhất (patch)": int(emb_l.shape[0]), "max_full_bag": M1.max_full_bag,
           "giây": round(time.time() - t_start, 3),
           "VRAM đỉnh (GiB)": round(torch.cuda.max_memory_allocated() / 2**30, 3) if DEVICE == "cuda" else None})
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 6
    markdown("""
    ---
    ## PHẦN 6 — Huấn luyện

    | Thành phần | Giá trị |
    |---|---|
    | Optimizer | AdamW, learning rate **1e-4** (chọn bởi pilot P1-cls chung, binding `373ccf14…`, không pilot riêng cho M1), weight decay 5e-4 |
    | Số epoch | tối đa **100**; **early stopping** theo **inner validation loss** (patience 5) |
    | Lịch learning rate | **ReduceLROnPlateau** (factor 0,5, patience 2, min 1e-6) |
    | Mất cân bằng lớp | **inverse-frequency class weighting** |
    | Bag khi train | tối đa **8.192 patch, lấy không hoàn lại** (mẫu mới mỗi epoch); validation và inference dùng **toàn bộ bag** |
    | Batch | 1 bag; seed theo lượt (`unit_seed`) |

    Tất cả đến từ `train_phase19_defaults.yaml` (SHA nằm trong protocol đã ký) và được ghi lại trong `run_config.json`.
    """),
    code("""
    # 6.1 — Công thức huấn luyện của run đã ký
    tr = CV_CONFIG["training"]
    display(pd.Series({"learning_rate": tr["learning_rate"], "weight_decay": tr["weight_decay"], "epochs (tối đa)": tr["epochs"],
                       "selection_metric": tr["selection_metric"], "early_stopping_patience": tr["early_stopping_patience"],
                       "lr_scheduler": tr["lr_scheduler"], "class_weighting": tr["class_weighting"],
                       "max_instances_train": tr["max_instances_train"], "dropout": CV_CONFIG["model"]["dropout"],
                       "lr binding": float(binding["selected_learning_rate"])}).to_frame("giá trị"))
    assert tr["learning_rate"] == float(binding["selected_learning_rate"]) == 1e-4
    assert tr["epochs"] == 100 and tr["selection_metric"] == "val_loss" and tr["class_weighting"] == "inverse_frequency"
    assert tr["lr_scheduler"]["type"] == "reduce_on_plateau" and tr["max_instances_train"] == 8192
    """),
    code("""
    # 6.2 — Lấy mẫu 8.192 patch không hoàn lại: feature và tọa độ đi cùng nhau
    MAX_TRAIN = int(tr["max_instances_train"])
    emb_full, coords_full, _y, big_sid = load_bag(largest)
    row_of_cell = {tuple(cell): i for i, cell in enumerate(coords_full.numpy())}
    picked = []
    for epoch in (0, 1):
        emb_s, coords_s, _y, _sid = load_bag(largest, training=True, max_instances=MAX_TRAIN, seed=1337, epoch=epoch)
        idx = np.array([row_of_cell[tuple(cell)] for cell in coords_s.numpy()])
        assert len(idx) == MAX_TRAIN == len(set(idx.tolist())), "lấy mẫu phải không hoàn lại"
        assert torch.equal(emb_s, emb_full[idx]), "feature và tọa độ bị lệch hàng sau khi lấy mẫu"
        picked.append(set(idx.tolist()))
    print({"slide": big_sid, "bag đầy đủ": int(emb_full.shape[0]), "mẫu mỗi epoch": MAX_TRAIN,
           "chung giữa epoch 0 và 1": len(picked[0] & picked[1])})
    """),
    markdown("""
    ### 6.3. (Tuỳ chọn) Chạy lại một lượt: r0f0

    Để thấy vòng huấn luyện thật, ô dưới chạy lại **một** lượt (`r0f0`, ~2 phút trên T4) bằng đúng runner, protocol,
    binding và cache của run đã ký, vào thư mục tạm. Đây chỉ là **kiểm tra tái lập**, không phải kết quả mới và không thay
    số của run đã ký. Đặt `RUN_REPLAY = False` để bỏ qua.
    """),
    code("""
    # 6.3 — Chạy lại lượt r0f0 (tuỳ chọn)
    RUN_REPLAY = True
    REPLAY = None
    if RUN_REPLAY and not IMAGE_EXACT:
        print("Bỏ qua: runner yêu cầu đúng chuỗi image của protocol, phiên này là", IMAGE)
    elif RUN_REPLAY:
        replay_dir = "/tmp/m1-replay/runs"
        jobs = "/tmp/wsi-jobs-replay"
        os.makedirs(jobs, exist_ok=True)
        cmd = [sys.executable, f"{CODE}/experiments/run_context_cv.py", "train",
               "--pins-dir", PINS, "--split", SPLIT, "--run-dir", replay_dir, "--extraction-map", EMAP,
               "--protocol", f"{CODE}/experiments/configs/phase19_context_protocol.draft.yaml", "--cache-manifest", MANIFEST,
               "--variant", "M1", "--lr", "1e-4", "--binding", BINDING, "--processed-dir", FEAT, "--units", "r0f0",
               "--device", "cuda", "--scan-backend", "kernel"]
        env = {**os.environ, "CUDA_VISIBLE_DEVICES": "0", "WSI_JOBS_DIR": jobs, "WSI_REPO_ROOT": CODE}
        r = subprocess.run(cmd, cwd=f"{CODE}/src/ai", env=env, capture_output=True, text=True)
        print(r.stdout[-1500:], r.stderr[-800:])
        assert r.returncode == 0, f"chạy lại r0f0 thất bại: {r.returncode}"
        REPLAY = json.load(open(f"{replay_dir}/M1/lr1e-4/r0f0/report.json", encoding="utf-8"))
        signed = json.load(open(f"{CV_RUN_DIR}/r0f0/report.json", encoding="utf-8"))
        display(pd.DataFrame({
            "run đã ký": {"best_epoch": signed["best_epoch"], "epochs": len(signed["history"]),
                          "outer ROC-AUC": signed["metrics"]["outer_val"]["macro_auroc"]},
            "chạy lại": {"best_epoch": REPLAY["best_epoch"], "epochs": len(REPLAY["history"]),
                         "outer ROC-AUC": REPLAY["metrics"]["outer_val"]["macro_auroc"]}}))
        fig, ax = plt.subplots(figsize=(7, 3.5))
        for name, rep, ls in (("đã ký", signed, "-"), ("chạy lại", REPLAY, "--")):
            hist = pd.DataFrame(rep["history"])
            ax.plot(hist.epoch, hist.train_loss, ls, color="C0", label=f"train loss ({name})")
            ax.plot(hist.epoch, hist.val_loss, ls, color="C1", label=f"inner-val loss ({name})")
        ax.set_xlabel("epoch"); ax.set_title("r0f0: run đã ký và chạy lại"); ax.legend(fontsize=8)
        plt.tight_layout(); plt.savefig(f"{FIG}/replay_r0f0.png", dpi=120); plt.show()
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 7
    markdown("""
    ---
    ## PHẦN 7 — Kết quả CV đã ký (15/15 lượt)

    **Môi trường chạy:** CV đã ký chạy trên Kaggle với **2× Tesla T4** và image được pin; notebook của run đã kiểm tra
    code bundle, protocol, split, cache, learning-rate binding, CUDA wheels và parity giữa kernel với reference scan.

    **Cách đọc:** mỗi số là **ước lượng trên development CV** (trung bình 15 lượt, CI 95 % theo repeated-CV đã hiệu
    chỉnh), **không phải kết quả held-out**.
    """),
    code("""
    # 7.1 — Bảng metric
    SUMMARY = json.load(open(f"{CV_RUN_DIR}/summary.json", encoding="utf-8"))
    assert SUMMARY["variant"] == "M1" and SUMMARY["test_access_count"] == 0
    assert SUMMARY["n_units_completed"] == SUMMARY["n_units_expected"] == 15
    names = {"roc_auc": "ROC-AUC", "balanced_accuracy": "Balanced accuracy", "macro_f1": "Macro-F1",
             "brier": "Brier (chưa hiệu chỉnh)", "ece_em5": "ECE, 5 bin cùng khối (chưa hiệu chỉnh)"}
    metric_rows = []
    for key, label in names.items():
        m = SUMMARY["metrics"][key]
        metric_rows.append({"metric": label, "mean": round(m["mean"], 4), "SD": round(m["sd"], 4),
                            "CI 95 % (corrected)": f"[{m['ci95'][0]:.4f}; {m['ci95'][1]:.4f}]",
                            "repeat means": " / ".join(f"{v:.3f}" for v in m["repeat_means"])})
    METRICS = pd.DataFrame(metric_rows).set_index("metric")
    display(METRICS)
    auc = SUMMARY["metrics"]["roc_auc"]
    assert round(auc["mean"], 4) == 0.8417 and [round(v, 4) for v in auc["ci95"]] == [0.7664, 0.9169]
    print(SUMMARY["honesty"])
    """),
    code("""
    # 7.2 — ROC-AUC từng lượt, đường học và tài nguyên
    REPORTS = {}
    for unit in UNITS.index:
        REPORTS[unit] = {"report": json.load(open(f"{CV_RUN_DIR}/{unit}/report.json", encoding="utf-8")),
                         "resource": json.load(open(f"{CV_RUN_DIR}/{unit}/resource.json", encoding="utf-8"))}
    per_unit = pd.DataFrame({u: {"outer ROC-AUC": v["report"]["metrics"]["outer_val"]["macro_auroc"],
                                 "outer bACC": v["report"]["metrics"]["outer_val"]["balanced_accuracy"],
                                 "best epoch": v["report"]["best_epoch"], "epochs": len(v["report"]["history"]),
                                 "early stop": v["report"]["stopped_early"],
                                 "giây/epoch": round(v["resource"]["epoch_seconds"], 1),
                                 "VRAM đỉnh (MiB)": v["resource"].get("peak_reserved_mib")} for u, v in REPORTS.items()}).T
    display(per_unit)

    fig, ax = plt.subplots(figsize=(10, 3.5))
    colors = [f"C{int(u[1])}" for u in per_unit.index]
    ax.bar(per_unit.index, per_unit["outer ROC-AUC"].astype(float), color=colors)
    ax.axhline(auc["mean"], color="k", lw=1, label=f"mean {auc['mean']:.4f}")
    ax.axhspan(*auc["ci95"], color="k", alpha=0.08, label="CI 95 % (corrected)")
    ax.set_ylim(0.5, 1.0); ax.set_ylabel("outer-validation ROC-AUC"); ax.set_title("M1: 15 lượt (màu = repeat)")
    ax.legend(); plt.tight_layout(); plt.savefig(f"{FIG}/per_unit_auc.png", dpi=120); plt.show()

    fig, axes = plt.subplots(3, 5, figsize=(15, 7), sharex=True, sharey=True)
    for ax, (unit, v) in zip(axes.ravel(), REPORTS.items()):
        hist = pd.DataFrame(v["report"]["history"])
        ax.plot(hist.epoch, hist.train_loss, label="train")
        ax.plot(hist.epoch, hist.val_loss, label="inner val")
        ax.axvline(v["report"]["best_epoch"], color="k", ls=":", lw=1)
        ax.set_title(unit, fontsize=9)
    axes[0, 0].legend(fontsize=7)
    fig.suptitle("Loss theo epoch (đường chấm = epoch có inner-val loss thấp nhất, trọng số được giữ)")
    plt.tight_layout(); plt.savefig(f"{FIG}/learning_curves.png", dpi=120); plt.show()
    """),
    code("""
    # 7.3 — Dự đoán out-of-fold gộp theo repeat (mỗi slide một lần mỗi repeat)
    from sklearn.metrics import confusion_matrix, roc_auc_score
    oof = []
    for unit in UNITS.index:
        oof.extend(json.load(open(f"{CV_RUN_DIR}/{unit}/oof.json", encoding="utf-8")))
    oof = pd.DataFrame([{"repeat": r["repeat"], "true": r["true_index"],
                         "p_lusc": r["probabilities"][CLASS_NAMES[1]], "pred": int(np.argmax(r["logits"]))} for r in oof])
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4))
    pooled = {}
    for ax, (rep, g) in zip(axes, oof.groupby("repeat")):
        assert len(g) == 120
        cm = confusion_matrix(g.true, g.pred, labels=[0, 1])
        pooled[f"repeat {rep}"] = round(roc_auc_score(g.true, g.p_lusc), 4)
        ax.imshow(cm, cmap="Blues")
        for i in range(2):
            for j in range(2):
                ax.text(j, i, cm[i, j], ha="center", va="center")
        ax.set_xticks([0, 1], CLASS_NAMES); ax.set_yticks([0, 1], CLASS_NAMES)
        ax.set_xlabel("dự đoán"); ax.set_ylabel("nhãn"); ax.set_title(f"repeat {rep}")
    plt.tight_layout(); plt.savefig(f"{FIG}/oof_confusion.png", dpi=120); plt.show()
    print("ROC-AUC OOF gộp mỗi repeat:", pooled)
    print("(Thấp hơn trung bình theo fold vì xếp hạng chung các slide do 5 mô hình khác nhau chấm.)")
    """),
    markdown("""
    ### 7.4. Lưu ý về kết luận

    - **Run cũ ROC-AUC 0,854** (2026-11-20) dùng learning rate **5e-4**, chọn bằng pilot riêng của M1 trước khi protocol được ký,
      nên được ghi là **protocol deviation**; **không gộp** với run đã ký ở trên.
    - Hồ sơ hiện tại **chưa đủ dữ liệu cho các so sánh chính thức** (chưa có kiểm định cặp theo ADR-75), nên **chưa thể kết luận
      M1 tốt hơn hay kém hơn T1, P1-cls hoặc V4**. Các số của những model đó chỉ là bối cảnh.
    - Mọi số ở PHẦN 7 là **development CV**; held-out chưa được mở cho M1.
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 8
    markdown("""
    ---
    ## PHẦN 8 — Refit cho demo và temperature calibration

    Sau CV, một checkpoint M1 được **refit** trên 120 slide phát triển với **2 epoch** (lower median của 15 best epoch) và
    learning rate 1e-4, để làm **demo thử nghiệm**. **Temperature calibration T = 3,0487** được fit trên **pooled OOF logits**
    của 15 mô hình CV rồi áp dụng cho mô hình refit (xấp xỉ). Một guard kiểm tra mô hình refit không ở mức may rủi.

    **M1 vẫn ở trạng thái experimental; V4 tiếp tục là model deployed.**
    """),
    code("""
    # 8.1 — Kết quả refit, guard, calibration, parity
    assert REFIT_RESULT["status"] == "completed" and REFIT_RESULT["variant"] == "M1"
    assert REFIT_RESULT["epochs"] == 2 and REFIT_RESULT["learning_rate"] == 1e-4
    assert round(REFIT_RESULT["temperature"], 4) == 3.0487 and REFIT_RESULT["guard"]["passed"]
    assert REFIT_CONTRACT.model_config["mixer_config"]["scan_backend"] == "kernel"
    TEMPERATURE = float(REFIT_RESULT["temperature"])
    display(pd.DataFrame([{"kiểm tra": c["name"], "giá trị": round(c["value"], 4),
                           "ngưỡng": c["threshold"], "pass": c["passed"]} for c in REFIT_RESULT["guard"]["checks"]]).set_index("kiểm tra"))
    calib = json.load(open(f"{REFIT_DIR}/calibration.json", encoding="utf-8"))
    print("Calibration trên pooled OOF logits của 15 mô hình CV (khác trung bình theo lượt ở 7.1):")
    display(pd.DataFrame({"trước": calib["before"], "sau T (cross-fit)": calib["after_crossfit"]}).loc[["brier", "ece_em5", "nll"]].round(4))
    parity = json.load(open(f"{os.path.dirname(REFIT_DIR)}/parity_kernel_vs_reference.json", encoding="utf-8"))
    display(pd.DataFrame([{"bag": p["bag_rank"], "patch": p["n_patches"], "max |Δ logit|": p["max_abs_diff"],
                           "cùng argmax": p["same_argmax"]} for p in parity["bags"]]).set_index("bag"))
    assert parity["passed"]
    print({"temperature": round(TEMPERATURE, 4), "deployment": "experimental (V4 vẫn là model deployed)"})
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 9
    markdown("""
    ---
    ## PHẦN 9 — Attention map trên vài slide phát triển

    **Inference:** Mamba cần ngữ cảnh giữa các patch nên chạy trên **full bag**, không chia chunk (`max_full_bag = 32.768`;
    bag phát triển lớn nhất có 28.345 patch).

    Mỗi slide có **hai** bản đồ: attention của nhánh **LUAD** và của nhánh **LUSC** (mỗi nhánh là một phân phối trên các
    patch). Màu là **thứ hạng attention trong cùng slide** (0 → 1), vẽ trên lưới `(row, col)` của patch (không cần ảnh WSI gốc).

    - `HEATMAP_SOURCE = "refit"` (mặc định): mô hình refit đã **huấn luyện trên chính 120 slide này**, nên đây là bản đồ
      **in-sample, chỉ để minh hoạ**. Xác suất dùng temperature T.
    - `HEATMAP_SOURCE = "cv_fold"`: mỗi slide được chấm bởi mô hình của lượt `r0fk` mà slide đó nằm ở **outer validation**
      (out-of-fold); xác suất chưa hiệu chỉnh.

    > **Attention là tín hiệu liên quan theo patch (association), không chứng minh vị trí khối u (not localisation).**
    """),
    code("""
    # 9.1 — Chọn slide và tính attention trên full bag
    from scipy.stats import rankdata, spearmanr

    HEATMAP_SOURCE = "refit"      # "refit" hoặc "cv_fold"
    HEATMAP_PER_CLASS = 2
    HEATMAP_DIR = f"{OUT}/heatmaps"
    os.makedirs(HEATMAP_DIR, exist_ok=True)

    chosen = []
    for k in range(len(CLASS_NAMES)):
        of_class = sorted((b for b in BAGS if b.label_index == k), key=lambda b: (b.patch_count, b.slide_id))
        mid = len(of_class) // 2
        chosen += of_class[mid:mid + HEATMAP_PER_CLASS]

    def model_for(slide_id):
        if HEATMAP_SOURCE == "refit":
            return M1, TEMPERATURE, "refit (in-sample)"
        unit = next(u for u in INPUTS["units"] if u["repeat"] == 0 and slide_id in u["outer_val"])
        name = f"r0f{unit['fold']}"
        ck = sorted(glob.glob(f"{CV_RUN_DIR}/{name}/checkpoint/*/checkpoint.json"))
        assert len(ck) == 1
        return load_m1(os.path.dirname(ck[0]), scan=SCAN)[1], 1.0, f"{name} (out-of-fold)"

    ATTN = []
    for bag in chosen:
        emb, coords, y, sid = load_bag(bag)
        model, temp, source = model_for(sid)
        with torch.no_grad():
            out = model(emb.to(DEVICE), coords=coords.to(DEVICE))
        prob = torch.softmax(out.logits / temp, dim=0).cpu().numpy()
        ATTN.append({"slide_id": sid, "true": CLASS_NAMES[y], "pred": CLASS_NAMES[int(prob.argmax())],
                     f"p_{CLASS_NAMES[1]}": round(float(prob[1]), 4), "n_patches": int(emb.shape[0]), "model": source,
                     "rank corr LUAD↔LUSC": round(float(spearmanr(out.class_attention[:, 0].cpu(), out.class_attention[:, 1].cpu())[0]), 3),
                     "coords": coords.numpy(), "attention": out.class_attention.cpu().numpy()})
    display(pd.DataFrame([{k: v for k, v in a.items() if k not in ("coords", "attention")} for a in ATTN]))
    """),
    code("""
    # 9.2 — Vẽ attention map (thứ hạng trong slide) cho LUAD và LUSC
    def grid_image(cells, values):
        img = np.full((int(cells[:, 0].max()) + 1, int(cells[:, 1].max()) + 1), np.nan)
        img[cells[:, 0], cells[:, 1]] = values
        return img

    cmap = plt.get_cmap("inferno").copy(); cmap.set_bad("white")
    for a in ATTN:
        cells = a["coords"]
        aspect = (np.ptp(cells[:, 0]) + 1) / (np.ptp(cells[:, 1]) + 1)
        fig, axes = plt.subplots(1, 3, figsize=(14, min(8, 4.2 * aspect + 1.6)))
        axes[0].imshow(grid_image(cells, np.ones(len(cells))), cmap="Greys", vmin=0, vmax=1.5)
        axes[0].set_title(f"Patch mô ({len(cells):,})")
        for ax, k in zip(axes[1:], range(len(CLASS_NAMES))):
            ranks = rankdata(a["attention"][:, k]) / len(cells)
            im = ax.imshow(grid_image(cells, ranks), cmap=cmap, vmin=0, vmax=1)
            ax.set_title(f"Attention nhánh {CLASS_NAMES[k]} (thứ hạng)")
        for ax in axes:
            ax.set_xticks([]); ax.set_yticks([])
        fig.colorbar(im, ax=axes[1:], shrink=0.8, label="thứ hạng attention trong slide")
        fig.suptitle(f"{a['slide_id']} | nhãn {a['true']} | dự đoán {a['pred']} (p_{CLASS_NAMES[1]} = {a[f'p_{CLASS_NAMES[1]}']}) "
                     f"| {a['model']}\\nAttention = tín hiệu liên quan, không phải vị trí khối u", fontsize=10)
        path = f"{HEATMAP_DIR}/{a['slide_id']}_{HEATMAP_SOURCE}.png"
        plt.savefig(path, dpi=110, bbox_inches="tight"); plt.show()
    print("Đã lưu attention map vào", HEATMAP_DIR)
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 10
    markdown("""
    ---
    ## PHẦN 10 — Lưu kết quả và kiểm tra định danh

    Ghi một manifest gọn (code, image, pin, SHA của output đã đọc) và quét mọi file trong `/kaggle/working` để chắc chắn
    không có barcode TCGA hay GDC UUID thật.
    """),
    code("""
    # 10.1 — Manifest + quét định danh
    import csv
    from wsi_ai import privacy

    pd.DataFrame([{k: v for k, v in a.items() if k not in ("coords", "attention")} for a in ATTN]).to_csv(
        f"{OUT}/heatmap_slides.csv", index=False)
    METRICS.to_csv(f"{OUT}/cv_metrics.csv")
    per_unit.to_csv(f"{OUT}/cv_per_unit.csv")
    LAB = {"schema": "m1-lab-run/1", "code_sha": SHA, "bundle_sha256": BUNDLE_SHA, "binding_sha256": BINDING_SHA,
           "environment": ENV, "kernel": KERNEL, "split_sha256": SPLIT_SHA, "cache_manifest_sha256": MANIFEST_SHA,
           "cv_run_manifest": {k: CV_MANIFEST[k] for k in ("code_sha", "protocol_sha256", "n_units_completed")},
           "cv_summary_sha256": sha256_file(f"{CV_RUN_DIR}/summary.json"),
           "refit_weights_sha256": REFIT_RESULT["weights_sha256"], "refit_is_registered_v3": REFIT_IS_REGISTERED,
           "temperature": TEMPERATURE,
           "heatmap_source": HEATMAP_SOURCE, "replay_r0f0": None if REPLAY is None else {
               "best_epoch": REPLAY["best_epoch"], "outer_auroc": REPLAY["metrics"]["outer_val"]["macro_auroc"]},
           "test_access_count": 0, "elapsed_seconds": round(time.time() - T0, 1),
           "honesty": "development CV estimate and in-sample illustrations; no held-out slide; attention is not localisation"}
    json.dump(LAB, open(f"{OUT}/m1_lab_manifest.json", "w"), indent=1, sort_keys=True)

    real_ids = set()
    for rel in ("tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv", "tcga_nsclc/manifest/selection_v1.csv"):
        for row in csv.DictReader(open(f"{W}/data/raw/{rel}", encoding="utf-8")):
            for value in row.values():
                if value:
                    real_ids.update(x.lower() for x in privacy.GDC_UUID.findall(value))
                    real_ids.update(x.lower() for x in privacy.TCGA_BARCODE.findall(value))
    hits = []
    for root, _, files in os.walk(KWORK):
        for filename in files:
            path = os.path.join(root, filename)
            if filename.endswith((".pt", ".whl", ".h5", ".png")):
                continue
            try:
                content = open(path, errors="ignore").read()
            except OSError:
                continue
            found = {x.lower() for x in set(privacy.TCGA_BARCODE.findall(content)) | set(privacy.GDC_UUID.findall(content))}
            if found & real_ids:
                hits.append(os.path.relpath(path, KWORK))
    assert not hits, f"có định danh thật trong output: {hits}"
    print(json.dumps({k: LAB[k] for k in ("code_sha", "split_sha256", "temperature", "elapsed_seconds")}, indent=1))
    print(sorted(os.path.relpath(os.path.join(r, f), OUT) for r, _, fs in os.walk(OUT) for f in fs))
    """),
    markdown("""
    ---
    ## PHẦN 11 — Tóm tắt

    | Mục | M1 |
    |---|---|
    | Dữ liệu | 120 slide phát triển = 120 bệnh nhân, LUAD/LUSC; held-out không lên Kaggle, `test_access_count = 0` |
    | Đặc trưng | Phikon-v2, 1.024 chiều/patch, trích trước (K-04); encoder không fine-tune |
    | Tọa độ | ô lưới nguyên `(row, col)` từ manifest, cùng hàng với feature |
    | Đánh giá | 5-fold × 3 repeats; train / inner validation (chọn epoch) / outer validation (đánh giá) |
    | Mô hình | 1.024→256 + ReLU + dropout 0,25 → Hilbert → Mamba 2 chiều (LN + residual; d_model 256, d_state 16, d_conv 4, expand 2; không PE Fourier) → thứ tự gốc → gated attention theo lớp |
    | Huấn luyện | AdamW 1e-4, ≤ 100 epoch, inverse-frequency, ReduceLROnPlateau, early stopping theo inner-val loss; train ≤ 8.192 patch/bag không hoàn lại |
    | Inference | full bag, không chunk; giới hạn 32.768 (lớn nhất 28.345) |
    | Kết quả CV (đã ký) | 15/15; ROC-AUC **0,8417** [0,7664; 0,9169]; balanced accuracy 0,7250; macro-F1 0,7185 — development CV, không phải held-out |
    | Lưu ý | run cũ 0,854 (lr 5e-4) là protocol deviation, không gộp; chưa đủ dữ liệu để so sánh chính thức với T1, P1-cls, V4 |
    | Refit/demo | 2 epoch, T = 3,0487 từ pooled OOF logits; M1 experimental, V4 vẫn deployed |

    ### Tệp kết quả (`/kaggle/working/m1-lab`)

    | Tệp | Nội dung |
    |---|---|
    | `m1_lab_manifest.json` | code, image, pin, SHA của các output đã đọc, kết quả chạy lại r0f0 (nếu có) |
    | `cv_metrics.csv`, `cv_per_unit.csv` | bảng metric và 15 lượt |
    | `figures/*.png` | kích thước bag, Hilbert vs raster, ROC-AUC từng lượt, đường học, confusion OOF, chạy lại r0f0 |
    | `heatmaps/*.png`, `heatmap_slides.csv` | attention map LUAD/LUSC của các slide đã chọn |
    | `dev_subset_proof.json` | chứng minh P1–P4 của tập phát triển |

    ### Mã và hồ sơ tham khảo

    - [Mamba mixer](https://github.com/KhangPham205/wsi-cancer-subtyping/blob/phase20c-compare/src/ai/wsi_ai/models/mixers/mamba.py)
    - [ContextMIL dùng chung](https://github.com/KhangPham205/wsi-cancer-subtyping/blob/phase20c-compare/src/ai/wsi_ai/models/context_mil.py)
    - [CV runner](https://github.com/KhangPham205/wsi-cancer-subtyping/blob/phase20c-compare/experiments/run_context_cv.py)
    - [Hồ sơ run Mamba 20B](https://github.com/KhangPham205/wsi-cancer-subtyping/blob/phase20c-compare/.planning/phases/20-transmil-vs-mambamil/20B-MAMBA-RUN.md)
    """),
]

notebook = {
    "cells": cells,
    "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.11"},
    },
    "nbformat": 4,
    "nbformat_minor": 5,
}
for index, cell in enumerate(cells, start=1):
    cell["id"] = f"m1-lab-{index}"
if __name__ == "__main__":
    (HERE / "m1_lab.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", HERE / "m1_lab.ipynb")
