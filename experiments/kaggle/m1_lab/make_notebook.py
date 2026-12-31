"""Generate the M1 walkthrough notebook (lab layout: PHẦN 0..11, Vietnamese text).

One configuration cell (PHẦN 0) chooses the mode and the dataset; every later cell reads from it.

- ``MODE = "signed"`` (default): a read-mostly companion to the two M1 runs. It re-checks the same pins as the
  signed CV notebook (``phase20b_m1_cv``) and the refit notebook (``phase20d_m1_refit``), walks through every step of
  M1 on the 120 development slides, reads the signed CV and refit outputs instead of re-training them (optional:
  ``RUN_REPLAY`` re-trains unit r0f0 into scratch as a reproduction check) and ends with attention maps.
- ``MODE = "explore"``: trains M1 with the same architecture and recipe on another dataset described in ``DATASET``
  (task config, label CSV, Phikon-v2 feature caches): a fresh patient-grouped 5x3 split, every unit through
  ``wsi_ai.training.runner.run_cv_unit``, the corrected CV summary, then the same result and attention cells. It is
  outside the signed protocol and every number it prints is labelled exploratory. Rows with ``split == test`` are
  dropped before anything is read.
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


def code_if(mode: str, title: str, source: str) -> dict:
    """A code cell whose body runs only in ``mode``; the other mode prints that the cell is skipped."""
    body = textwrap.indent(textwrap.dedent(source).strip(), "    ")
    return code(f'{title}\nif MODE == "{mode}":\n{body}\nelse:\n    print("MODE = {{}}: bỏ qua ô này".format(MODE))')



cells = [
    # ------------------------------------------------------------------------------------------------ intro
    markdown("""
    # M1 — MambaMIL trên Phikon-v2 (walkthrough theo từng bước)

    Notebook trình bày **toàn bộ pipeline của M1** theo bố cục một bài lab: mỗi phần có *mục tiêu*, *đầu vào/đầu ra*
    và một ô kiểm tra trên dữ liệu thật. Có hai chế độ, chọn ở **PHẦN 0**:

    | `MODE` | Dữ liệu | Huấn luyện | Kết quả |
    |---|---|---|---|
    | `"signed"` (mặc định) | 120 slide phát triển TCGA-NSCLC (LUAD/LUSC) | **không** train lại; đọc output của run CV đã ký (`wsi-k20b-mamba-cv` v2) và run refit (`wsi-phase20d-m1-refit`; checkpoint đăng ký trong app là v3) sau khi kiểm tra lại mọi pin | số đã ký (development CV) |
    | `"explore"` | dataset bạn khai báo trong `DATASET` | train M1 (cùng kiến trúc, cùng công thức) trên split 5×3 mới | **thăm dò, ngoài protocol đã ký** |

    ### Sơ đồ quy trình

    `Slide + nhãn` → `Phikon-v2: embedding 1.024 chiều/patch (trích trước)` → `Tọa độ lưới (row, col)` →
    `5-fold × 3 repeats` → `M1: Linear 1.024→256 + ReLU + dropout` → `Hilbert order` → `Mamba hai chiều (LN + residual)` →
    `Trả về thứ tự gốc` → `Gated attention theo lớp → logits` → `Kết quả CV` → (`Refit + temperature`) → `Attention map`

    ### Cài đặt Kaggle trước khi chạy

    1. **Accelerator: GPU T4 ×2**, **Internet: On**, *Environment → Pin to original environment* (image được kiểm tra ở 1.2).
    2. *Add Input* — luôn cần: `honolulu0630/wsi-code-20d` (git bundle), `honolulu0630/wsi-wheels-t4`.
       - `signed`: thêm `honolulu0630/wsi-cohort-meta`, `honolulu0630/wsi-feat-phikon2-dev` (version 1) và notebook outputs
         `honolulu0630/wsi-k20b-mamba-cv`, `honolulu0630/wsi-phase20d-m1-refit` (chọn version 3 để khớp app).
       - `explore`: thêm dataset chứa task config + label CSV và dataset feature Phikon-v2 của bạn (xem PHẦN 0).
    3. *Run All*, rồi *Save Version*. Kết quả nằm ở `/kaggle/working/m1-lab` (tab **Output**).

    **Quy tắc:** không đưa tập held-out lên Kaggle (`test_access_count = 0`); log chỉ in số đếm, `slide_id` và `patient_key`,
    không in barcode TCGA hay GDC id; trọng số Phikon-v2 không có trong notebook này (chỉ dùng embedding đã trích).
    Attention là **tín hiệu liên quan theo patch, không phải vị trí khối u**.
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 0
    markdown("""
    ---
    ## PHẦN 0 — Cấu hình: chế độ chạy và dataset

    **Đây là ô duy nhất cần sửa khi đổi dataset.** Các phần sau chỉ đọc `MODE`, `DATASET` (và `SIGNED`, không sửa).

    Dataset cho `explore` cần:

    | Thành phần | Yêu cầu |
    |---|---|
    | Task config (`.yaml`) | `task_id`, `task_name`, `label_mapping` (≥ 2 lớp), `dataset_manifest` (label CSV, tương đối với file yaml) |
    | Label CSV | cột `slide_id`, `slide_ref`, `patient_id`, `class_label` (tuỳ chọn `split`; dòng `split = test` bị **bỏ**) |
    | Feature Phikon-v2 | thư mục `processed` do `prepare_features.py --encoder-id phikon_v2` tạo: `slide_<id>/features/<feat_id>/` + `patch_manifest.json` (stride) cho mỗi slide trong CSV |

    Đường dẫn nhận: đường dẫn tuyệt đối, đường dẫn trong code bundle (`experiments/...`), hoặc glob dưới `/kaggle/input`
    (`"**/ten-dataset/..."`, phải khớp đúng một kết quả).
    """),
    code("""
    # 0 — Chế độ và dataset (sửa ở đây)
    MODE = "signed"          # "signed": kiểm tra lại run M1 đã ký | "explore": train M1 trên DATASET

    DATASET = {              # chỉ dùng khi MODE = "explore"
        "name": "my_dataset",
        "task_config": "**/my-labels/task.yaml",        # task config (.yaml)
        "label_csv": None,                              # None = dataset_manifest của task config; hoặc glob/đường dẫn
        "features": "**/my-phikon2-features",           # thư mục processed chứa slide_<id>/features/...
        "encoder_id": "phikon_v2",
        "cv": {"n_folds": 5, "n_repeats": 3, "inner_val_fraction": 0.15, "seed": 1337},
        "training": {"learning_rate": 1e-4},            # ghi đè công thức M1, vd. {"learning_rate": 1e-4, "epochs": 5} để chạy thử
        "units": "all",                                 # "all" hoặc "r0f0,r0f1" để chạy thử vài lượt
        "expected_n_slides": None,                      # tuỳ chọn: số slide mong đợi (sau khi bỏ dòng test)
    }

    SIGNED = {               # pin của run đã ký (MODE = "signed") — không sửa
        "binding_sha256": "373ccf14eae2ccfbadc6f5854841882d68a72172c8dfde1a7ba1ae582dd3c996",
        "protocol_sha256": "7f6d4242f1ba6e09d4c6ba3040990312f94801004727810262df6183ec3d7799",
        "split_sha256": "1809edae0a98a57ab7f7f8f5c9debb3cae3c51830910fe7f1140a5b90c41689e",
        "cache_manifest_sha256": "0e1c4fe141fab3ab26b1d894206cef70a06cc7faef1fbb28a02d4fe1878f5920",
        "registered_refit_weights": "4378eeaf3244912f36fe77caa839e63392bfb800fdde841c4a73588dd9a8458b",
        "n_slides": 120, "roc_auc_mean": 0.8417, "roc_auc_ci95": [0.7664, 0.9169], "temperature": 3.0487,
    }
    assert MODE in ("signed", "explore"), MODE
    print({"MODE": MODE, "dataset": "tcga_nsclc_luad_lusc_dev (đã ký)" if MODE == "signed" else DATASET["name"]})
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 1
    markdown("""
    ---
    ## PHẦN 1 — Môi trường chạy

    **Mục tiêu:** dùng đúng code bundle, đúng image Kaggle đã pin, đúng CUDA wheels của Mamba, và chứng minh
    kernel CUDA cho cùng kết quả với bản scan tham chiếu bằng PyTorch.

    **Đầu ra:** `SHA`, `ENV`, `KERNEL`, cấu hình M1 `CV_CONFIG` (ghi vào manifest ở PHẦN 10).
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

    def resolve_input(spec, *, want_dir=False):
        # Đường dẫn tuyệt đối, đường dẫn trong code bundle, hoặc glob dưới /kaggle/input (đúng một kết quả).
        for candidate in (spec, os.path.join(CODE, spec)):
            if os.path.isabs(candidate) and os.path.exists(candidate):
                return candidate
        hits = [p for p in sorted(glob.glob(os.path.join(KIN, spec), recursive=True))
                if os.path.isdir(p) == want_dir]
        assert len(hits) == 1, f"'{spec}' khớp {len(hits)} đường dẫn dưới {KIN} (cần đúng 1)"
        return hits[0]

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

    Image phải là image đã pin của protocol (digest `fc720c15…`), vì CUDA wheels của Mamba được build cho đúng PyTorch
    của image đó. Nếu Kaggle báo tên registry khác nhưng cùng digest, notebook vẫn chạy, chỉ tắt bước chạy lại 6.3
    (runner đã ký yêu cầu đúng chuỗi image).
    """),
    code("""
    # 1.2 — Cài đặt + image + GPU
    install = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir", "-e",
                              f"{CODE}/src/ai[ml]"], capture_output=True, text=True)
    print(install.stderr[-1500:])
    assert install.returncode == 0, "cài wsi_ai[ml] thất bại"
    os.environ.setdefault("WSI_REPO_ROOT", CODE)
    os.environ.setdefault("WSI_JOBS_DIR", "/tmp/wsi-jobs-lab"); os.makedirs(os.environ["WSI_JOBS_DIR"], exist_ok=True)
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
    ### 1.4. Cấu hình M1 (và output của run đã ký)

    - `signed`: tìm output CV đã ký và refit; manifest CV phải ghi đúng binding learning rate, protocol đã ký, 15/15 lượt,
      learning rate 1e-4. Cấu hình M1 đọc từ `run_config.json` của run đã ký.
    - `explore`: dựng cấu hình M1 từ cùng công thức (`train_phase19_defaults.yaml` + biến thể `M1` của CV runner), áp
      `DATASET["training"]`. Kết quả sẽ ghi vào `/kaggle/working/m1-lab/explore_runs/`.
    """),
    code("""
    # 1.4 — Cấu hình M1
    import run_context_cv as rcv
    TEMPERATURE, REFIT_RESULT, REFIT_DIR, REFIT_IS_REGISTERED, CV_MANIFEST = 1.0, None, None, False, None
    if MODE == "signed":
        cv_summaries = sorted(glob.glob(f"{KIN}/**/runs/M1/lr1e-4/summary.json", recursive=True))
        assert len(cv_summaries) == 1, f"cần đúng một output CV của M1; tìm thấy {len(cv_summaries)}"
        CV_RUN_DIR = os.path.dirname(cv_summaries[0])
        cv_manifests = sorted(glob.glob(f"{KIN}/**/phase20b-m1-cv/run_manifest.json", recursive=True))
        assert len(cv_manifests) == 1
        CV_MANIFEST = json.load(open(cv_manifests[0], encoding="utf-8"))
        assert CV_MANIFEST["schema"] == "phase20b-m1-cv-run/1" and CV_MANIFEST["variant"] == "M1"
        assert CV_MANIFEST["n_units_completed"] == CV_MANIFEST["n_units_expected"] == 15
        assert CV_MANIFEST["binding_sha256"] == BINDING_SHA == SIGNED["binding_sha256"]
        assert CV_MANIFEST["protocol_sha256"] == SIGNED["protocol_sha256"]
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
        REFIT_IS_REGISTERED = REFIT_RESULT["weights_sha256"] == SIGNED["registered_refit_weights"]
        print({"cv_code_sha": CV_MANIFEST["code_sha"][:12], "cv_units": CV_MANIFEST["n_units_completed"],
               "refit_status": REFIT_RESULT["status"], "refit_epochs": REFIT_RESULT["epochs"],
               "refit_weights": REFIT_RESULT["weights_sha256"][:12], "refit = checkpoint đăng ký (v3)": REFIT_IS_REGISTERED})
        if not REFIT_IS_REGISTERED:
            print("Lưu ý: output refit được gắn KHÔNG phải version 3 (checkpoint đăng ký trong app). "
                  "Cùng công thức (2 epoch, cùng T), nhưng trọng số khác; chọn version 3 khi Add Input để khớp app.")
    else:
        from wsi_ai.training.runner import load_training_defaults, merge_training_config
        defaults = load_training_defaults(Path(f"{CODE}/experiments/configs/train_phase19_defaults.yaml"))
        training, base_model = merge_training_config(defaults, {"training": {"device": DEVICE, **DATASET["training"]}})
        model_cfg = {**base_model, **rcv.VARIANTS["M1"]["model"]}
        model_cfg["mixer_config"] = {**model_cfg["mixer_config"], "scan_backend": SCAN}
        CV_CONFIG = {"schema": "m1-lab-explore/1", "variant": "M1", "architecture": "context_mil",
                     "dataset": DATASET["name"], "encoder_id": DATASET["encoder_id"], "model": model_cfg,
                     "training": training, "learning_rate": training["learning_rate"],
                     "protocol_status": "explore", "deviations": ["thăm dò: ngoài protocol 19-S3 đã ký, split mới"]}
        CV_RUN_DIR = f"{OUT}/explore_runs/M1/{rcv._lr_tag(training['learning_rate'])}"
        os.makedirs(CV_RUN_DIR, exist_ok=True)
        print({"run_dir": CV_RUN_DIR, "learning_rate": training["learning_rate"], "epochs": training["epochs"]})
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 2
    markdown("""
    ---
    ## PHẦN 2 — Dữ liệu

    **`signed`:** M1 dùng **120 slide phát triển, tương ứng 120 bệnh nhân**, nhãn **LUAD / LUSC**. Tập held-out
    (30 bệnh nhân) **không được đưa lên Kaggle**: bản handoff đã xoá mọi dòng held-out, nên `test_access_count = 0`.
    `derive_dev_pins.py derive` kiểm tra P1–P4: mọi file khớp `SHA256SUMS` của handoff (P1); task config, split và registry
    trỏ về cùng các file gốc (P2); 120 dòng dev, 0 dòng held-out (P3); chia lại 5×3 trên bảng 120 dòng tái tạo đúng 15 lượt
    của split đã đóng băng (P4).

    **`explore`:** đọc task config và label CSV trong `DATASET`; dòng có `split = test` bị bỏ trước khi đọc bất kỳ bag nào.

    **Đầu ra:** `TASK`, `DATA` (các slide dùng được), bảng số đếm theo lớp.
    """),
    code_if("signed", "# 2.1 — Dev-subset proof (P1–P4)", """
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
    assert SPLIT_SHA == SIGNED["split_sha256"]
    print({"split_sha256": SPLIT_SHA})
    """),
    code("""
    # 2.2 — Task, nhãn và bảng dữ liệu (chỉ số đếm)
    import dataclasses
    import numpy as np
    import pandas as pd
    from IPython.display import display
    from wsi_ai.tasks.labels import load_labeled_dataset, patient_key
    from wsi_ai.tasks.task_config import load_task_config

    if MODE == "signed":
        _inputs0 = rcv.load_inputs(Path(PINS), Path(SPLIT))
        TASK, DATA = _inputs0["task"], _inputs0["dataset"]
        LABEL_CSVS = [f"{W}/data/raw/tcga_nsclc/labels/tcga_nsclc_luad_lusc_v1.csv",
                      f"{W}/data/raw/tcga_nsclc/manifest/selection_v1.csv"]
        n_dropped = 0
    else:
        TASK = load_task_config(Path(resolve_input(DATASET["task_config"])))
        label_csv = resolve_input(DATASET["label_csv"]) if DATASET["label_csv"] else str(TASK.dataset_manifest)
        LABEL_CSVS = [label_csv]
        full = load_labeled_dataset(Path(label_csv), TASK, data_dir=None, require_files=False)
        n_dropped = sum(1 for s in full.samples if s.split == "test")
        DATA = dataclasses.replace(full, samples=[s for s in full.samples if s.split != "test"])
    CLASS_NAMES = list(TASK.class_names)
    samples = DATA.samples
    PKEY = {s.slide_id: patient_key(TASK.task_id, DATA.patient_group_id(s)) for s in samples}
    LABEL = {s.slide_id: s.label_index for s in samples}
    data_table = (pd.DataFrame({"class": [s.class_label for s in samples], "patient": [PKEY[s.slide_id] for s in samples]})
                  .groupby("class").agg(slides=("patient", "size"), patients=("patient", "nunique")))
    display(data_table)
    assert all(s.split != "test" for s in samples)
    if MODE == "signed":
        assert len(samples) == SIGNED["n_slides"] and len(set(PKEY.values())) == 120 and n_dropped == 0
    elif DATASET["expected_n_slides"] is not None:
        assert len(samples) == DATASET["expected_n_slides"], f"{len(samples)} slide, cần {DATASET['expected_n_slides']}"
    print({"task": TASK.task_id, "classes": CLASS_NAMES, "slides": len(samples), "patients": len(set(PKEY.values())),
           "dòng split=test bị bỏ": n_dropped})
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 3
    markdown("""
    ---
    ## PHẦN 3 — Đặc trưng Phikon-v2 và tọa độ patch

    **Trích xuất đặc trưng:** Phikon-v2 đã được chạy trước (`signed`: Kaggle K-04) để tạo **embedding 1.024 chiều cho từng
    patch**. M1 nhận các embedding này làm đầu vào; **encoder Phikon-v2 không được fine-tune**.

    **Tọa độ patch:** mỗi patch có tọa độ level-0 trong bảng patch của manifest; chia cho bước lưới (stride level-0) được
    **ô lưới nguyên `(row, col)`**. Hàng `i` của embedding và hàng `i` của tọa độ là **cùng một patch** (hợp đồng của cache).

    **Đầu ra:** `BAGS` (một bag/slide), bảng thống kê số patch/bag, kiểm tra căn hàng feature ↔ tọa độ cho mọi slide.
    """),
    code("""
    # 3.1 — Nguồn feature (signed: pin cache K-04 + extraction map)
    FEAT = f"{W}/feat"
    MANIFEST_SHA, EXTRACTION_IDS = None, None
    if MODE == "signed":
        ENCODER_ID = "phikon_v2"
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
        FEAT_SRC = feature_inputs[0]
        MANIFEST = manifests[0]
        MANIFEST_SHA = sha256_file(MANIFEST)
        assert MANIFEST_SHA == SIGNED["cache_manifest_sha256"]
        assert CV_MANIFEST["split_sha256"] == SPLIT_SHA and CV_MANIFEST["cache_manifest_sha256"] == MANIFEST_SHA
        INPUTS = rcv.load_inputs(Path(PINS), Path(SPLIT), Path(EMAP))
        EXTRACTION_IDS = INPUTS["extraction_ids"]
    else:
        ENCODER_ID = DATASET["encoder_id"]
        FEAT_SRC = resolve_input(DATASET["features"], want_dir=True)
        assert glob.glob(f"{FEAT_SRC}/slide_*/features"), f"{FEAT_SRC} không có slide_<id>/features/"
    if not os.path.isdir(FEAT):
        shutil.copytree(FEAT_SRC, FEAT)
    print({"features": FEAT_SRC, "encoder_id": ENCODER_ID, "manifest_sha256": MANIFEST_SHA})
    """),
    code("""
    # 3.2 — Bag của mọi slide và số patch mỗi bag
    import torch
    import matplotlib.pyplot as plt
    from wsi_ai.training.bag_dataset import FeatureBagDataset, FeatureSelector, resolve_bags

    DEV_IDS = sorted(DATA.by_slide_id())
    BAGS, missing, _notes = resolve_bags(Path(FEAT), DATA, DEV_IDS, FeatureSelector(encoder_id=ENCODER_ID),
                                         extraction_ids=EXTRACTION_IDS)
    assert not missing, f"{len(missing)} slide không có cache '{ENCODER_ID}' (ví dụ: {missing[:3]})"
    BAG_BY_ID = {b.slide_id: b for b in BAGS}

    def load_bag(bag, *, training=False, max_instances=None, seed=0, epoch=0):
        # Một bag: (embedding [N, D], tọa độ lưới [N, 2] int64, nhãn, slide_id) — đúng đường đọc của runner.
        ds = FeatureBagDataset([bag], training=training, max_instances=max_instances, seed=seed, with_coords=True)
        ds.set_epoch(epoch)
        return ds[0]

    counts = np.array([b.patch_count for b in BAGS])
    MAX_FULL_BAG = int(CV_CONFIG["model"]["max_full_bag"])
    bag_stats = pd.Series({"slides": len(counts), "tổng patch": int(counts.sum()), "min": int(counts.min()),
                           "median": int(np.median(counts)), "p90": int(np.percentile(counts, 90)),
                           "max": int(counts.max()), "max_full_bag": MAX_FULL_BAG})
    display(bag_stats.to_frame(f"{ENCODER_ID} bags"))
    assert counts.max() <= MAX_FULL_BAG, "một bag vượt max_full_bag (M1 không chia chunk)"

    plt.figure(figsize=(7, 3))
    plt.hist(counts, bins=30)
    plt.axvline(MAX_FULL_BAG, color="r", ls="--", label=f"max_full_bag = {MAX_FULL_BAG:,}")
    plt.xlabel("Số patch trong một bag"); plt.ylabel("Số slide"); plt.legend(); plt.title(f"Kích thước bag ({len(counts)} slide)")
    plt.tight_layout(); plt.savefig(f"{FIG}/bag_sizes.png", dpi=120); plt.show()
    """),
    code("""
    # 3.3 — Feature và tọa độ giữ đúng hàng (mọi slide)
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
    assert not problems and len(dims) == 1, f"{len(problems)} bag lệch hàng / trùng ô; dims={dims}"
    IN_DIM = dims.pop()
    if MODE == "signed" or ENCODER_ID == "phikon_v2":
        assert IN_DIM == 1024, f"Phikon-v2 phải có 1.024 chiều, cache có {IN_DIM}"
    print(f"{len(BAGS)}/{len(BAGS)} bag: số hàng embedding == số hàng tọa độ, dim = {IN_DIM}, "
          "mỗi ô lưới (row, col) chứa đúng một patch")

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

    M1 chạy **5-fold × 3 repeats** = **15 lượt**. Mỗi lượt có ba vai trò, không giao nhau:

    | Vai trò | Dùng để |
    |---|---|
    | **train** | cập nhật trọng số |
    | **inner validation** | chọn epoch (early stopping, ReduceLROnPlateau) |
    | **outer validation** | đánh giá fold (ROC-AUC, balanced accuracy, macro-F1) |

    Trong mỗi repeat, các tập outer validation phủ mọi slide đúng một lần. Đây **không phải** một lần chia
    train/validation/test cố định: mỗi slide được đánh giá một lần mỗi repeat, bởi các mô hình khác nhau.

    - `signed`: split đã đóng băng (SHA `1809edae…`) trước khi huấn luyện.
    - `explore`: split mới, chia theo bệnh nhân và giữ tỉ lệ lớp, bằng `make_cv_split` với `DATASET["cv"]`; lưu ở
      `explore_split.json`.
    """),
    code("""
    # 4.1 — Các lượt và kiểm tra vai trò
    if MODE == "signed":
        UNIT_LIST = INPUTS["units"]
    else:
        from wsi_ai.tasks.splits import CVConfig, make_cv_split
        cv_split = make_cv_split(DATA, CVConfig(test_strategy="none", **DATASET["cv"]))
        UNIT_LIST = [{"repeat": f.repeat, "fold": f.fold, "seed": f.unit_seed, "train": sorted(f.train),
                      "inner_val": sorted(f.inner_val), "outer_val": sorted(f.val)} for f in cv_split.folds]
        split_text = json.dumps(UNIT_LIST, sort_keys=True)
        SPLIT_SHA = hashlib.sha256(split_text.encode()).hexdigest()
        open(f"{OUT}/explore_split.json", "w").write(split_text)
        for w in cv_split.warnings:
            print("cảnh báo split:", w)
    rows = []
    for u in UNIT_LIST:
        roles = {r: set(u[r]) for r in ("train", "inner_val", "outer_val")}
        pk = {r: {PKEY[s] for s in ids} for r, ids in roles.items()}
        assert not (pk["train"] & pk["inner_val"] or pk["train"] & pk["outer_val"] or pk["inner_val"] & pk["outer_val"]), \\
            "một bệnh nhân nằm ở hai vai trò"
        outer_labels = [LABEL[s] for s in u["outer_val"]]
        rows.append({"unit": f"r{u['repeat']}f{u['fold']}", "seed": u["seed"], "train": len(u["train"]),
                     "inner_val": len(u["inner_val"]), "outer_val": len(u["outer_val"]),
                     **{f"outer {c}": outer_labels.count(k) for k, c in enumerate(CLASS_NAMES)}})
    UNITS = pd.DataFrame(rows).set_index("unit")
    display(UNITS)
    N_REPEATS = len({u["repeat"] for u in UNIT_LIST}); N_FOLDS = len(UNIT_LIST) // N_REPEATS
    for rep in range(N_REPEATS):
        outer = [s for u in UNIT_LIST if u["repeat"] == rep for s in u["outer_val"]]
        assert sorted(outer) == DEV_IDS, f"repeat {rep}: outer validation không phủ đúng mọi slide"
    print(f"{len(UNIT_LIST)} lượt ({N_FOLDS}-fold × {N_REPEATS} repeats); mỗi repeat: outer validation phủ "
          f"{len(DEV_IDS)}/{len(DEV_IDS)} slide đúng một lần; không bệnh nhân nào ở hai vai trò; split sha {SPLIT_SHA[:12]}")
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
    | Phân loại | gated attention **riêng cho từng lớp** (LUAD, LUSC): `a = softmax(W·(tanh(V·h) ⊙ σ(U·h)))`, logit lớp `k` = `Σᵢ aᵢₖ · (C·hᵢ)ₖ` | `[N, K]` attention → `[K]` logits |

    Mamba là mô hình chuỗi, nên thứ tự đưa vào quan trọng. **Hilbert order** giữ các patch gần nhau trên slide ở gần nhau
    trong chuỗi, tốt hơn thứ tự theo hàng (raster), vốn nhảy cả chiều rộng slide ở mỗi lần xuống dòng. Vì thứ tự chỉ phụ
    thuộc vào tọa độ, xáo trộn các hàng `(feature, tọa độ)` cùng nhau không đổi kết quả (kiểm tra ở 5.4).

    `signed`: dùng trọng số của **checkpoint refit** (cấu hình trùng với run CV đã ký). `explore`: mô hình **chưa huấn
    luyện**, chỉ để minh hoạ kiến trúc và shape trước PHẦN 6.
    """),
    code("""
    # 5.1 — Dựng M1, đếm tham số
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

    if MODE == "signed":
        REFIT_CONTRACT, M1 = load_m1(REFIT_CKPT, scan=SCAN)
        cfg = REFIT_CONTRACT.model_config
        assert {k: cfg[k] for k in CV_CONFIG["model"]} == CV_CONFIG["model"], "cấu hình refit khác run CV đã ký"
    else:
        cfg = {**CV_CONFIG["model"], "in_dim": IN_DIM, "num_classes": len(CLASS_NAMES)}
        M1 = build_model("context_mil", cfg).to(DEVICE).eval()
        print("explore: mô hình chưa huấn luyện (chỉ minh hoạ kiến trúc và shape)")
    assert cfg["mixer"] == "mamba" and cfg["mixer_config"]["direction"] == "bi"
    assert cfg["mixer_config"]["positional_encoding"] is False and M1.mixer.position is None
    mc = M1.mixer.config
    assert (mc.d_model, mc.d_state, mc.d_conv, mc.expand, mc.ordering) == (256, 16, 4, 2, "hilbert")

    def n_params(module):
        return sum(p.numel() for p in module.parameters())
    display(pd.DataFrame({"tham số": {
        f"instance_encoder (Linear {IN_DIM}→256)": n_params(M1.instance_encoder),
        "mixer (LN + Mamba xuôi + Mamba ngược)": n_params(M1.mixer),
        "head (gated attention theo lớp + classifier)": n_params(M1.head),
        "tổng": n_params(M1)}}))
    print(M1)
    """),
    code("""
    # 5.2 — Hilbert order so với raster trên một slide thật
    from wsi_ai.models.hilbert import hilbert_order

    demo_bag = sorted(BAGS, key=lambda b: (b.patch_count, b.slide_id))[len(BAGS) // 4]   # một bag nhỏ-vừa, dễ nhìn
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
    K = len(CLASS_NAMES)
    emb, coords, y, sid = load_bag(demo_bag)
    x, c = emb.to(DEVICE), coords.to(DEVICE)
    with torch.no_grad():
        h = M1.instance_encoder(x)                         # [N, 256]
        perm = torch.as_tensor(hilbert_order(coords.numpy()), device=DEVICE)
        mixed = M1.mixer(h, c)                             # Hilbert → Mamba 2 chiều → thứ tự gốc
        logits, att, contrib = M1.head(mixed)              # att [N, K]: một phân phối attention cho mỗi lớp
        full = M1(x, coords=c)
    assert torch.allclose(full.logits, logits, atol=1e-5)
    assert torch.allclose(att.sum(0), torch.ones(K, device=DEVICE), atol=1e-4)
    assert torch.allclose(contrib.sum(0), logits, atol=1e-4)
    display(pd.DataFrame([
        {"bước": f"embedding {ENCODER_ID}", "shape": tuple(x.shape)},
        {"bước": f"chiếu {IN_DIM}→256 + ReLU (+dropout khi train)", "shape": tuple(h.shape)},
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
    if DEVICE == "cuda":
        torch.cuda.reset_peak_memory_stats()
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

    Tất cả đến từ `train_phase19_defaults.yaml` (SHA nằm trong protocol đã ký). `explore` dùng cùng file này, chỉ ghi đè
    những gì có trong `DATASET["training"]`.
    """),
    code("""
    # 6.1 — Công thức huấn luyện
    tr = CV_CONFIG["training"]
    display(pd.Series({"learning_rate": tr["learning_rate"], "weight_decay": tr["weight_decay"], "epochs (tối đa)": tr["epochs"],
                       "selection_metric": tr["selection_metric"], "early_stopping_patience": tr["early_stopping_patience"],
                       "lr_scheduler": tr["lr_scheduler"], "class_weighting": tr["class_weighting"],
                       "max_instances_train": tr["max_instances_train"], "dropout": CV_CONFIG["model"]["dropout"],
                       "lr binding (run đã ký)": float(binding["selected_learning_rate"])}).to_frame("giá trị"))
    assert tr["selection_metric"] == "val_loss" and tr["lr_scheduler"]["type"] == "reduce_on_plateau"
    if MODE == "signed":
        assert tr["learning_rate"] == float(binding["selected_learning_rate"]) == 1e-4
        assert tr["epochs"] == 100 and tr["class_weighting"] == "inverse_frequency" and tr["max_instances_train"] == 8192
    """),
    code("""
    # 6.2 — Lấy mẫu tối đa max_instances_train patch không hoàn lại: feature và tọa độ đi cùng nhau
    MAX_TRAIN = int(tr["max_instances_train"])
    emb_full, coords_full, _y, big_sid = load_bag(largest)
    n_keep = min(MAX_TRAIN, int(emb_full.shape[0]))
    row_of_cell = {tuple(cell): i for i, cell in enumerate(coords_full.numpy())}
    picked = []
    for epoch in (0, 1):
        emb_s, coords_s, _y, _sid = load_bag(largest, training=True, max_instances=MAX_TRAIN, seed=1337, epoch=epoch)
        idx = np.array([row_of_cell[tuple(cell)] for cell in coords_s.numpy()])
        assert len(idx) == n_keep == len(set(idx.tolist())), "lấy mẫu phải không hoàn lại"
        assert torch.equal(emb_s, emb_full[idx]), "feature và tọa độ bị lệch hàng sau khi lấy mẫu"
        picked.append(set(idx.tolist()))
    print({"slide": big_sid, "bag đầy đủ": int(emb_full.shape[0]), "mẫu mỗi epoch": n_keep,
           "chung giữa epoch 0 và 1": len(picked[0] & picked[1])})
    if emb_full.shape[0] <= MAX_TRAIN:
        print("(bag lớn nhất không vượt max_instances_train: khi train dùng toàn bộ bag)")
    """),
    markdown("""
    ### 6.3. (`signed`, tuỳ chọn) Chạy lại một lượt: r0f0

    Ô dưới chạy lại **một** lượt (`r0f0`, ~2 phút trên T4) bằng đúng runner, protocol, binding và cache của run đã ký, vào
    thư mục tạm. Đây chỉ là **kiểm tra tái lập**, không phải kết quả mới và không thay số của run đã ký.
    Đặt `RUN_REPLAY = False` để bỏ qua.
    """),
    code_if("signed", "# 6.3 — Chạy lại lượt r0f0 (tuỳ chọn)", """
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
    markdown("""
    ### 6.4. (`explore`) Huấn luyện M1 trên dataset mới

    Mỗi lượt đi qua đúng hàm của CV runner (`run_cv_unit`): train trên *train*, chọn epoch trên *inner validation*, đánh giá
    *outer validation*, ghi `report.json`, `oof.json`, `resource.json` và checkpoint vào `explore_runs/M1/<lr>/r<repeat>f<fold>/`
    (cùng bố cục với run đã ký, nên PHẦN 7 và 9 đọc được như nhau). Lượt đã có `report.json` được bỏ qua (chạy tiếp được).
    Cuối cùng tóm tắt bằng `summarize_cv` (CI 95 % repeated-CV đã hiệu chỉnh).

    Thời gian tham khảo: 120 slide TCGA-NSCLC ≈ 80 giây/lượt trên một T4, ≈ 20 phút cho 15 lượt.
    """),
    code_if("explore", "# 6.4 — Huấn luyện M1 (explore)", """
    from types import MappingProxyType
    from wsi_ai.evaluation.cv_analysis import summarize_cv
    from wsi_ai.runtime.gpu_session import gpu_session
    from wsi_ai.tasks.splits import test_set_sha256
    from wsi_ai.training.runner import CVContext, CVUnitSpec, run_cv_unit
    from wsi_ai.training.trainer import TrainingConfig

    config_sha = hashlib.sha256(json.dumps({**CV_CONFIG, "split_sha256": SPLIT_SHA}, sort_keys=True).encode()).hexdigest()
    run_cfg_path = f"{CV_RUN_DIR}/run_config.json"
    if os.path.exists(run_cfg_path):
        assert json.load(open(run_cfg_path))["config_sha256"] == config_sha, "run dir chứa một cấu hình khác: xoá hoặc đổi tên"
    else:
        json.dump({**CV_CONFIG, "split_sha256": SPLIT_SHA, "config_sha256": config_sha}, open(run_cfg_path, "w"), indent=1, sort_keys=True)
    ctx = CVContext(
        task=TASK, dataset=DATA, processed_dir=Path(FEAT), selectors=(FeatureSelector(encoder_id=ENCODER_ID),),
        training_config=TrainingConfig(**CV_CONFIG["training"]), architecture="context_mil",
        model_overrides=MappingProxyType(CV_CONFIG["model"]), encoder_roles=("primary",),
        cfg=MappingProxyType({"variant": "M1", "config_sha256": config_sha,
                              "cv_provenance": {"cv_split_sha256": SPLIT_SHA, "test_set_sha256": test_set_sha256([]),
                                                "eval_protocol_sha256": config_sha}}),
        test_policy="evaluate",   # không có id held-out nào trong DATA (dòng split=test đã bị bỏ ở 2.2)
    )
    wanted = None if DATASET["units"] == "all" else {w.strip() for w in DATASET["units"].split(",")}
    todo = [u for u in UNIT_LIST if wanted is None or f"r{u['repeat']}f{u['fold']}" in wanted]
    started = time.time()
    with gpu_session(device=DEVICE, mode="auto", holder_kind="cli", holder_id=f"m1-lab:{os.getpid()}",
                     purpose="cv_training", wait_s=60.0, min_free_bytes=2 * 1024**3) as session:
        ctx = dataclasses.replace(ctx, lease=session.lease)
        for u in todo:
            name = f"r{u['repeat']}f{u['fold']}"
            unit_dir = Path(CV_RUN_DIR) / name
            if (unit_dir / "report.json").is_file() and (unit_dir / "oof.json").is_file():
                print(name, "đã có, bỏ qua"); continue
            spec = CVUnitSpec(variant="M1", repeat=u["repeat"], fold=u["fold"], train_ids=u["train"],
                              inner_val_ids=u["inner_val"], outer_val_ids=u["outer_val"], seed=u["seed"],
                              learning_rate=CV_CONFIG["learning_rate"], model_id=f"cv_m1_{name}", unit_dir=unit_dir)
            if DEVICE == "cuda":
                torch.cuda.reset_peak_memory_stats()
            result = run_cv_unit(spec, ctx, log=lambda m: None)
            resource = {"unit": name, "unit_seconds": result.unit_seconds, "epoch_seconds": result.epoch_seconds,
                        "epochs_completed": len(result.report["history"]),
                        "peak_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20, 1) if DEVICE == "cuda" else None}
            (unit_dir / "resource.json").write_text(json.dumps(resource, indent=1, sort_keys=True))
            (unit_dir / "oof.json").write_text(json.dumps(result.oof_rows, indent=1, sort_keys=True))
            m = result.report["metrics"]["outer_val"] or {}
            print(f"{name}: outer ROC-AUC {m.get('macro_auroc')}, best epoch {result.best_epoch}, {result.unit_seconds:.0f} s")
    print(f"huấn luyện xong: {round(time.time() - started)} s")

    oof, reports = [], []
    for unit_dir in sorted(p for p in Path(CV_RUN_DIR).glob("r*f*") if (p / "report.json").is_file()):
        oof.extend(json.load(open(unit_dir / "oof.json")))
        reports.append(json.load(open(unit_dir / "report.json")))
    ratio = float(np.mean([len(u["outer_val"]) / (len(u["train"]) + len(u["inner_val"])) for u in UNIT_LIST]))
    summary = summarize_cv(oof, class_names=CLASS_NAMES, ratio=ratio, variant="M1",
                           label=f"M1 context_mil on {ENCODER_ID} ({DATASET['name']}, explore)",
                           unit_reports=[{"repeat": r["unit"]["repeat"], "fold": r["unit"]["fold"], "best_epoch": r["best_epoch"],
                                          "stopped_early": r["stopped_early"], "epoch_seconds": r["epoch_seconds"]} for r in reports])
    summary.update({"n_units_completed": len(reports), "n_units_expected": len(UNIT_LIST),
                    "honesty": f"Ước lượng CV thăm dò trên {DATASET['name']} ({len(DEV_IDS)} slide); ngoài protocol đã ký; "
                               "không có slide held-out"})
    json.dump(summary, open(f"{CV_RUN_DIR}/summary.json", "w"), indent=1, sort_keys=True, default=str)
    print({"units": f"{len(reports)}/{len(UNIT_LIST)}", "summary": f"{CV_RUN_DIR}/summary.json"})
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 7
    markdown("""
    ---
    ## PHẦN 7 — Kết quả CV

    **`signed`:** CV đã ký chạy trên Kaggle với **2× Tesla T4** và image được pin; notebook của run đã kiểm tra code bundle,
    protocol, split, cache, learning-rate binding, CUDA wheels và parity giữa kernel với reference scan. 15/15 lượt.

    **`explore`:** kết quả của 6.4, **thăm dò, ngoài protocol đã ký**; không so sánh trực tiếp với số đã ký.

    **Cách đọc:** mỗi số là **ước lượng trên development CV** (trung bình các lượt, CI 95 % theo repeated-CV đã hiệu
    chỉnh), **không phải kết quả held-out**.
    """),
    code("""
    # 7.1 — Bảng metric
    SUMMARY = json.load(open(f"{CV_RUN_DIR}/summary.json", encoding="utf-8"))
    assert SUMMARY["test_access_count"] == 0
    if MODE == "signed":
        assert SUMMARY["variant"] == "M1" and SUMMARY["n_units_completed"] == SUMMARY["n_units_expected"] == 15
    names = {"roc_auc": "ROC-AUC", "balanced_accuracy": "Balanced accuracy", "macro_f1": "Macro-F1",
             "brier": "Brier (chưa hiệu chỉnh)", "ece_em5": "ECE, 5 bin cùng khối (chưa hiệu chỉnh)"}
    metric_rows = []
    for key, label in names.items():
        m = SUMMARY["metrics"].get(key) or {}
        if m.get("mean") is None:
            continue
        ci = m.get("ci95") or [float("nan"), float("nan")]
        metric_rows.append({"metric": label, "mean": round(m["mean"], 4), "SD": round(m["sd"], 4) if m.get("sd") is not None else None,
                            "CI 95 % (corrected)": f"[{ci[0]:.4f}; {ci[1]:.4f}]",
                            "repeat means": " / ".join(f"{v:.3f}" for v in m.get("repeat_means") or [])})
    METRICS = pd.DataFrame(metric_rows).set_index("metric")
    display(METRICS)
    auc = SUMMARY["metrics"]["roc_auc"]
    if MODE == "signed":
        assert round(auc["mean"], 4) == SIGNED["roc_auc_mean"] and [round(v, 4) for v in auc["ci95"]] == SIGNED["roc_auc_ci95"]
    print({"lượt hoàn thành": f"{SUMMARY['n_units_completed']}/{SUMMARY['n_units_expected']}"})
    print(SUMMARY["honesty"])
    """),
    code("""
    # 7.2 — ROC-AUC từng lượt, đường học và tài nguyên
    REPORTS = {}
    for unit in UNITS.index:
        if os.path.isfile(f"{CV_RUN_DIR}/{unit}/report.json"):
            REPORTS[unit] = {"report": json.load(open(f"{CV_RUN_DIR}/{unit}/report.json", encoding="utf-8")),
                             "resource": json.load(open(f"{CV_RUN_DIR}/{unit}/resource.json", encoding="utf-8"))}
    per_unit = pd.DataFrame({u: {"outer ROC-AUC": v["report"]["metrics"]["outer_val"]["macro_auroc"],
                                 "outer bACC": v["report"]["metrics"]["outer_val"]["balanced_accuracy"],
                                 "best epoch": v["report"]["best_epoch"], "epochs": len(v["report"]["history"]),
                                 "early stop": v["report"]["stopped_early"],
                                 "giây/epoch": round(v["resource"]["epoch_seconds"] or 0, 1),
                                 "VRAM đỉnh (MiB)": v["resource"].get("peak_reserved_mib")} for u, v in REPORTS.items()}).T
    display(per_unit)

    fig, ax = plt.subplots(figsize=(10, 3.5))
    colors = [f"C{int(u[1:u.index('f')])}" for u in per_unit.index]
    ax.bar(per_unit.index, per_unit["outer ROC-AUC"].astype(float), color=colors)
    ax.axhline(auc["mean"], color="k", lw=1, label=f"mean {auc['mean']:.4f}")
    if auc.get("ci95"):
        ax.axhspan(*auc["ci95"], color="k", alpha=0.08, label="CI 95 % (corrected)")
    ax.set_ylim(0.0, 1.0); ax.set_ylabel("outer-validation ROC-AUC"); ax.set_title(f"M1: {len(per_unit)} lượt (màu = repeat)")
    ax.legend(); plt.tight_layout(); plt.savefig(f"{FIG}/per_unit_auc.png", dpi=120); plt.show()

    fig, axes = plt.subplots(N_REPEATS, N_FOLDS, figsize=(3 * N_FOLDS, 2.4 * N_REPEATS), sharex=True, sharey=True, squeeze=False)
    for unit, v in REPORTS.items():
        rep, fold = int(unit[1:unit.index("f")]), int(unit[unit.index("f") + 1:])
        ax = axes[rep, fold]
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
    oof_rows = []
    for unit in REPORTS:
        oof_rows.extend(json.load(open(f"{CV_RUN_DIR}/{unit}/oof.json", encoding="utf-8")))
    oof = pd.DataFrame([{"repeat": r["repeat"], "true": r["true_index"], "pred": int(np.argmax(r["logits"])),
                         **{f"p_{c}": r["probabilities"][c] for c in CLASS_NAMES}} for r in oof_rows])
    reps = sorted(oof.repeat.unique())
    fig, axes = plt.subplots(1, len(reps), figsize=(3.7 * len(reps), 3.4), squeeze=False)
    pooled = {}
    for ax, rep in zip(axes[0], reps):
        g = oof[oof.repeat == rep]
        cm = confusion_matrix(g.true, g.pred, labels=list(range(K)))
        if g.true.nunique() == K:
            probs = g[[f"p_{c}" for c in CLASS_NAMES]].to_numpy()
            pooled[f"repeat {rep}"] = round(roc_auc_score(g.true, probs[:, 1]) if K == 2
                                            else roc_auc_score(g.true, probs, multi_class="ovr"), 4)
        ax.imshow(cm, cmap="Blues")
        for i in range(K):
            for j in range(K):
                ax.text(j, i, cm[i, j], ha="center", va="center")
        ax.set_xticks(range(K), CLASS_NAMES); ax.set_yticks(range(K), CLASS_NAMES)
        ax.set_xlabel("dự đoán"); ax.set_ylabel("nhãn"); ax.set_title(f"repeat {rep} ({len(g)} slide)")
    plt.tight_layout(); plt.savefig(f"{FIG}/oof_confusion.png", dpi=120); plt.show()
    print("ROC-AUC OOF gộp mỗi repeat:", pooled)
    print("(Thường thấp hơn trung bình theo fold vì xếp hạng chung các slide do nhiều mô hình khác nhau chấm.)")
    """),
    markdown("""
    ### 7.4. Lưu ý về kết luận (run đã ký)

    - **Run cũ ROC-AUC 0,854** (2026-11-20) dùng learning rate **5e-4**, chọn bằng pilot riêng của M1 trước khi protocol được ký,
      nên được ghi là **protocol deviation**; **không gộp** với run đã ký.
    - Hồ sơ hiện tại **chưa đủ dữ liệu cho các so sánh chính thức** (chưa có kiểm định cặp theo ADR-75), nên **chưa thể kết luận
      M1 tốt hơn hay kém hơn T1, P1-cls hoặc V4**. Các số của những model đó chỉ là bối cảnh.
    - Mọi số ở PHẦN 7 là **development CV**; held-out chưa được mở cho M1.
    - Kết quả `explore` là thăm dò trên dataset khác; không gộp, không xếp hạng với số đã ký.
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 8
    markdown("""
    ---
    ## PHẦN 8 — Refit cho demo và temperature calibration (`signed`)

    Sau CV, một checkpoint M1 được **refit** trên 120 slide phát triển với **2 epoch** (lower median của 15 best epoch) và
    learning rate 1e-4, để làm **demo thử nghiệm**. **Temperature calibration T = 3,0487** được fit trên **pooled OOF logits**
    của 15 mô hình CV rồi áp dụng cho mô hình refit (xấp xỉ). Một guard kiểm tra mô hình refit không ở mức may rủi.

    **M1 vẫn ở trạng thái experimental; V4 tiếp tục là model deployed.** `explore` không refit (PHẦN 9 dùng các mô hình fold).
    """),
    code_if("signed", "# 8.1 — Kết quả refit, guard, calibration, parity", """
    assert REFIT_RESULT["status"] == "completed" and REFIT_RESULT["variant"] == "M1"
    assert REFIT_RESULT["epochs"] == 2 and REFIT_RESULT["learning_rate"] == 1e-4
    assert round(REFIT_RESULT["temperature"], 4) == SIGNED["temperature"] and REFIT_RESULT["guard"]["passed"]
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
    ## PHẦN 9 — Attention map trên vài slide

    **Inference:** Mamba cần ngữ cảnh giữa các patch nên chạy trên **full bag**, không chia chunk (`max_full_bag = 32.768`;
    bag phát triển lớn nhất của run đã ký có 28.345 patch).

    Mỗi slide có **một bản đồ cho mỗi lớp** (mỗi nhánh attention là một phân phối trên các patch). Màu là **thứ hạng
    attention trong cùng slide** (0 → 1), vẽ trên lưới `(row, col)` của patch (không cần ảnh WSI gốc).

    - `HEATMAP_SOURCE = "refit"` (chỉ `signed`, mặc định): mô hình refit đã **huấn luyện trên chính các slide này**, nên đây
      là bản đồ **in-sample, chỉ để minh hoạ**. Xác suất dùng temperature T.
    - `HEATMAP_SOURCE = "cv_fold"` (luôn dùng ở `explore`): mỗi slide được chấm bởi mô hình của lượt `r0fk` mà slide đó nằm ở
      **outer validation** (out-of-fold); xác suất chưa hiệu chỉnh.

    > **Attention là tín hiệu liên quan theo patch (association), không chứng minh vị trí khối u (not localisation).**
    """),
    code("""
    # 9.1 — Chọn slide và tính attention trên full bag
    from scipy.stats import rankdata, spearmanr

    HEATMAP_SOURCE = "refit" if MODE == "signed" else "cv_fold"     # signed: có thể đổi sang "cv_fold"
    HEATMAP_PER_CLASS = 2
    HEATMAP_DIR = f"{OUT}/heatmaps"
    os.makedirs(HEATMAP_DIR, exist_ok=True)

    def r0_unit(slide_id):
        return next(u for u in UNIT_LIST if u["repeat"] == 0 and slide_id in u["outer_val"])

    def has_model(bag):
        if HEATMAP_SOURCE == "refit":
            return True
        return bool(glob.glob(f"{CV_RUN_DIR}/r0f{r0_unit(bag.slide_id)['fold']}/checkpoint/*/checkpoint.json"))

    chosen = []
    for k in range(K):
        of_class = sorted((b for b in BAGS if b.label_index == k and has_model(b)), key=lambda b: (b.patch_count, b.slide_id))
        mid = len(of_class) // 2
        chosen += of_class[mid:mid + HEATMAP_PER_CLASS]
    assert chosen, "không có slide nào có mô hình (explore: cần ít nhất một lượt repeat 0 đã train)"

    def model_for(slide_id):
        if HEATMAP_SOURCE == "refit":
            return M1, TEMPERATURE, "refit (in-sample)"
        name = f"r0f{r0_unit(slide_id)['fold']}"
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
        attention = out.class_attention.cpu().numpy()
        pred = int(prob.argmax())
        ATTN.append({"slide_id": sid, "true": CLASS_NAMES[y], "pred": CLASS_NAMES[pred], "p_pred": round(float(prob[pred]), 4),
                     "n_patches": int(emb.shape[0]), "model": source,
                     "rank corr nhánh 0↔1": round(float(spearmanr(attention[:, 0], attention[:, 1])[0]), 3),
                     "coords": coords.numpy(), "attention": attention})
    display(pd.DataFrame([{k: v for k, v in a.items() if k not in ("coords", "attention")} for a in ATTN]))
    """),
    code("""
    # 9.2 — Vẽ attention map (thứ hạng trong slide) cho từng lớp
    def grid_image(cells, values):
        img = np.full((int(cells[:, 0].max()) + 1, int(cells[:, 1].max()) + 1), np.nan)
        img[cells[:, 0], cells[:, 1]] = values
        return img

    cmap = plt.get_cmap("inferno").copy(); cmap.set_bad("white")
    for a in ATTN:
        cells = a["coords"]
        aspect = (np.ptp(cells[:, 0]) + 1) / (np.ptp(cells[:, 1]) + 1)
        fig, axes = plt.subplots(1, 1 + K, figsize=(4.7 * (1 + K), min(8, 4.2 * aspect + 1.6)))
        axes[0].imshow(grid_image(cells, np.ones(len(cells))), cmap="Greys", vmin=0, vmax=1.5)
        axes[0].set_title(f"Patch mô ({len(cells):,})")
        for ax, k in zip(axes[1:], range(K)):
            ranks = rankdata(a["attention"][:, k]) / len(cells)
            im = ax.imshow(grid_image(cells, ranks), cmap=cmap, vmin=0, vmax=1)
            ax.set_title(f"Attention nhánh {CLASS_NAMES[k]} (thứ hạng)")
        for ax in axes:
            ax.set_xticks([]); ax.set_yticks([])
        fig.colorbar(im, ax=axes[1:], shrink=0.8, label="thứ hạng attention trong slide")
        fig.suptitle(f"{a['slide_id']} | nhãn {a['true']} | dự đoán {a['pred']} (p = {a['p_pred']}) "
                     f"| {a['model']}\\nAttention = tín hiệu liên quan, không phải vị trí khối u", fontsize=10)
        path = f"{HEATMAP_DIR}/{a['slide_id']}_{HEATMAP_SOURCE}.png"
        plt.savefig(path, dpi=110, bbox_inches="tight"); plt.show()
    print("Đã lưu attention map vào", HEATMAP_DIR)
    """),

    # ------------------------------------------------------------------------------------------------ PHẦN 10
    markdown("""
    ---
    ## PHẦN 10 — Lưu kết quả và kiểm tra định danh

    Ghi một manifest gọn (chế độ, code, image, pin, SHA của output) và quét mọi file trong `/kaggle/working` để chắc chắn
    không có barcode TCGA hay GDC UUID thật nào xuất hiện trong label CSV.
    """),
    code("""
    # 10.1 — Manifest + quét định danh
    import csv
    from wsi_ai import privacy

    pd.DataFrame([{k: v for k, v in a.items() if k not in ("coords", "attention")} for a in ATTN]).to_csv(
        f"{OUT}/heatmap_slides.csv", index=False)
    METRICS.to_csv(f"{OUT}/cv_metrics.csv")
    per_unit.to_csv(f"{OUT}/cv_per_unit.csv")
    replay = globals().get("REPLAY")
    LAB = {"schema": "m1-lab-run/2", "mode": MODE, "dataset": "tcga_nsclc_luad_lusc_dev" if MODE == "signed" else DATASET["name"],
           "code_sha": SHA, "bundle_sha256": BUNDLE_SHA, "binding_sha256": BINDING_SHA,
           "environment": ENV, "kernel": KERNEL, "split_sha256": SPLIT_SHA, "cache_manifest_sha256": MANIFEST_SHA,
           "model": CV_CONFIG["model"], "training": CV_CONFIG["training"],
           "n_slides": len(DEV_IDS), "units_completed": SUMMARY["n_units_completed"],
           "cv_summary_sha256": sha256_file(f"{CV_RUN_DIR}/summary.json"),
           "roc_auc_mean": SUMMARY["metrics"]["roc_auc"].get("mean"), "roc_auc_ci95": SUMMARY["metrics"]["roc_auc"].get("ci95"),
           "refit_weights_sha256": REFIT_RESULT["weights_sha256"] if REFIT_RESULT else None,
           "refit_is_registered_v3": REFIT_IS_REGISTERED, "temperature": TEMPERATURE if MODE == "signed" else None,
           "heatmap_source": HEATMAP_SOURCE,
           "replay_r0f0": None if replay is None else {"best_epoch": replay["best_epoch"],
                                                       "outer_auroc": replay["metrics"]["outer_val"]["macro_auroc"]},
           "test_access_count": 0, "elapsed_seconds": round(time.time() - T0, 1),
           "honesty": ("development CV estimate (signed) and in-sample illustrations" if MODE == "signed"
                       else "exploratory CV outside the signed protocol") + "; no held-out slide; attention is not localisation"}
    json.dump(LAB, open(f"{OUT}/m1_lab_manifest.json", "w"), indent=1, sort_keys=True, default=str)

    real_ids = set()
    for path in LABEL_CSVS:
        for row in csv.DictReader(open(path, encoding="utf-8")):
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
    print(json.dumps({k: LAB[k] for k in ("mode", "dataset", "code_sha", "split_sha256", "units_completed", "elapsed_seconds")}, indent=1))
    print(sorted(os.path.relpath(os.path.join(r, f), OUT) for r, _, fs in os.walk(OUT) for f in fs
                 if not f.endswith((".pt", "checkpoint.json")))[:40])
    """),
    markdown("""
    ---
    ## PHẦN 11 — Tóm tắt (run đã ký)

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
    | `m1_lab_manifest.json` | chế độ, dataset, code, image, pin, SHA của output, kết quả chạy lại r0f0 (nếu có) |
    | `cv_metrics.csv`, `cv_per_unit.csv` | bảng metric và từng lượt |
    | `figures/*.png` | kích thước bag, Hilbert vs raster, ROC-AUC từng lượt, đường học, confusion OOF, chạy lại r0f0 |
    | `heatmaps/*.png`, `heatmap_slides.csv` | attention map theo lớp của các slide đã chọn |
    | `dev_subset_proof.json` (`signed`) | chứng minh P1–P4 của tập phát triển |
    | `explore_split.json`, `explore_runs/` (`explore`) | split 5×3 mới; `report.json`, `oof.json`, checkpoint mỗi lượt, `summary.json` |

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
