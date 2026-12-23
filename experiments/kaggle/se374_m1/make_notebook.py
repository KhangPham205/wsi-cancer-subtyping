"""Generate ``se374_m1.ipynb``: raw slides -> features -> MambaMIL (M1) -> validation -> one final test, in one notebook.

Based on the teammate notebook ``MambaMIL.ipynb`` (same model, recipe and stage order). Edit this file, not the
notebook: ``python make_notebook.py`` rewrites it. Usage and settings: ``README.md`` in this folder.
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CELLS = []


def md(text):
    CELLS.append(("markdown", text.strip("\n")))


def code(text):
    CELLS.append(("code", text.strip("\n")))


md(r"""
# MambaMIL end-to-end — LUAD / LUSC (dataset SE374)

**Slide gốc (.svs) → vùng mô → patch → feature Phikon-v2 → MambaMIL (M1) → validation → test (một lần).**
Dựa trên `MambaMIL.ipynb`: cùng kiến trúc M1 và cùng công thức huấn luyện.

**Cài đặt trước khi chạy:** Accelerator **GPU T4 ×2**, **Internet On**, attach `dinhtri950/dataset-se374` và
`honolulu0630/wsi-wheels-t4`.

| Muốn làm gì | Sửa ở mục 1 | Attach thêm |
|---|---|---|
| **Chạy đầy đủ (mặc định)** | không cần sửa | — |
| Chạy thử 4 slide | `PILOT = True` | — |
| Chạy tiếp khi hết giờ | giữ nguyên | output của lần chạy trước |
| Chấm test, **một lần duy nhất** | `RUN_TEST = True` | output của lần đã train xong |
| Chia việc cho nhóm | `NUM_PARTS = 3`, mỗi người một `PART` | — (người gộp: `NUM_PARTS = 1` + output của mọi phần) |

Kết quả chỉ dùng cho nghiên cứu, không dùng để chẩn đoán.
""")

md(r"""
## 1. Cấu hình

**Mặc định là chạy đầy đủ: không cần sửa gì, chỉ cần Save Version → Save & Run All** (ước tính 8–10 giờ, dùng toàn bộ mô).
""")

code(r'''
PILOT = False                  # False: chạy toàn bộ dataset | True: chỉ chạy thử 4 slide
RUN_TEST = False               # True: chỉ chấm tập test bằng model đã train (cần attach output đã train)
MAX_PATCHES_PER_SLIDE = None   # None: dùng toàn bộ mô | số (vd 3000): lấy ngẫu nhiên tối đa từng ấy patch mỗi slide
NUM_PARTS, PART = 1, 0         # chia việc: PART chạy từ 0 đến NUM_PARTS-1
STOP_AFTER_HOURS = 10.0        # không bắt đầu lượt trích feature mới sau mốc này (session Kaggle ~12 giờ)
''')

md(r"""
### Tham số kỹ thuật (thường không cần sửa)

Đổi bất kỳ giá trị nào trong `EXTRACTION` sẽ tạo bộ feature khác; notebook sẽ không trộn feature cũ với mới.
""")

code(r'''
import sys, os, json, math, random, time, hashlib, shutil, signal, subprocess, tempfile, importlib
from pathlib import Path

T_START = time.time()
INPUT_ROOT = Path("/kaggle/input")
OUT = Path("/kaggle/working/se374_run")     # được lưu lại sau khi chạy
TMP = Path("/tmp/se374")                    # tạm, không lưu
SCAN_BACKEND = "kernel"                     # "kernel": CUDA | "reference": chậm, chỉ để kiểm thử
HARD_STOP_HOURS = 11.0                      # dừng hẳn tiến trình trích feature
SLIDES_PER_BATCH = 20
FEATURE_BATCH_SIZE = 64
MAX_FAILED_SLIDES = 5                       # nhiều slide lỗi hơn mức này thì không train
MAX_NO_RESOLUTION = 6                       # dataset hiện có 3 slide thiếu độ phân giải; nhiều hơn mức này thì dừng

EXTRACTION = {
    "trident_commit": "27f724762550092f4812fb788d0d671f979ac481",
    "segmenter": "grandqc", "magnification": 20, "patch_size": 256, "overlap": 0,
    "encoder": "phikon_v2", "encoder_revision": "2ae989a9c40cffaa27f0a6cb29cc94d1d6f9a5fd", "feature_dim": 1024, "precision": "fp16",
    "max_patches_per_slide": MAX_PATCHES_PER_SLIDE, "sampling_seed": 42,
}
CLASSES = ["LUAD", "LUSC"]
MODEL = {"input_dim": 1024, "num_classes": 2, "d_model": 256, "d_state": 16, "d_conv": 4, "expand": 2,
         "attention_dim": 128, "dropout": 0.25, "max_full_bag": 200_000}
TRAIN = {"seed": 42, "epochs": 100, "lr": 1e-4, "weight_decay": 1e-4, "early_stop_patience": 5,
         "scheduler_patience": 2, "scheduler_factor": 0.5, "min_lr": 1e-6, "clip_norm": 5.0, "max_train_patches": 8192}

assert isinstance(NUM_PARTS, int) and NUM_PARTS >= 1 and 0 <= PART < NUM_PARTS, "PART phải từ 0 đến NUM_PARTS-1"
assert MAX_PATCHES_PER_SLIDE is None or MAX_PATCHES_PER_SLIDE >= 50, "MAX_PATCHES_PER_SLIDE quá nhỏ"
assert 0 < STOP_AFTER_HOURS < HARD_STOP_HOURS
assert not (PILOT and RUN_TEST), "Không chấm test khi PILOT = True"
assert not (RUN_TEST and NUM_PARTS > 1), "Chấm test với NUM_PARTS = 1"

def hours(): return (time.time() - T_START) / 3600
def digest(x): return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()
def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""): h.update(block)
    return h.hexdigest()
def save_json(obj, path):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp"); tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False)); os.replace(tmp, path)
def banner(title, **values):
    print("=" * 78); print(title)
    for k, v in values.items(): print(f"  {k:<24}: {v}")
    print("=" * 78, flush=True)
def step(text): print(f"[{hours():5.2f} h] {text}", flush=True)

EXTRACTION_ID = digest(EXTRACTION)[:16]
FEATURES = OUT / "features"
MODE = "test" if RUN_TEST else ("pilot" if PILOT else "full")
TMP.mkdir(parents=True, exist_ok=True)
banner("RUN", mode=MODE, part=f"{PART + 1}/{NUM_PARTS}", patches_per_slide=MAX_PATCHES_PER_SLIDE or "all", extraction_id=EXTRACTION_ID)
''')

md(r"""
## 2. Môi trường: GPU và Mamba

Kiểm tra Mamba **trước** khi trích feature, để lỗi môi trường lộ ra ngay chứ không phải sau nhiều giờ.
""")

code(r'''
import numpy as np, pandas as pd, h5py, torch
import torch.nn as nn, torch.nn.functional as F
import matplotlib.pyplot as plt
from IPython.display import display

assert torch.cuda.is_available(), "Bật Accelerator: GPU T4 x2"
DEVICE = torch.device("cuda"); N_GPUS = torch.cuda.device_count()
KERNEL_FN = None
if SCAN_BACKEND == "kernel":
    wheels = {}
    for prefix in ("causal_conv1d", "mamba_ssm"):
        hits = sorted(INPUT_ROOT.rglob(prefix + "*.whl"))
        assert len(hits) == 1, f"Cần đúng một wheel {prefix}; hãy attach honolulu0630/wsi-wheels-t4"
        wheels[prefix] = hits[0]
    sums = dict(reversed(l.split()) for l in (wheels["mamba_ssm"].parent / "SHA256SUMS.txt").read_text().splitlines() if l.strip())
    for w in wheels.values(): assert sums.get(w.name) == sha_file(w), f"SHA-256 không khớp: {w.name}"
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "einops"], check=True)
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-deps", *map(str, wheels.values())], capture_output=True, text=True)
    assert r.returncode == 0, "Wheel không hợp với image này (cần Python 3.13, torch 2.11):\n" + r.stderr[-1500:]
    importlib.invalidate_caches()
    from mamba_ssm.ops.selective_scan_interface import selective_scan_fn as KERNEL_FN

def seed_all(seed):
    random.seed(seed); np.random.seed(seed % 2**32); torch.manual_seed(seed); torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.benchmark = False; torch.backends.cudnn.deterministic = True

banner("ENVIRONMENT", python=sys.version.split()[0], torch=torch.__version__,
       gpus=[torch.cuda.get_device_name(i) for i in range(N_GPUS)], scan=SCAN_BACKEND)
''')

md(r"""
### Model M1

Linear 1024→256 → thứ tự Hilbert → Mamba hai chiều (pre-norm, residual) → gated attention riêng cho từng lớp.
""")

code(r'''
def hilbert_order(rc):
    p = np.asarray(rc, dtype=np.int64); p = p - p.min(axis=0)
    x, y = p[:, 1].copy(), p[:, 0].copy(); dist = np.zeros(len(p), dtype=np.int64)
    s = (1 << int(p.max()).bit_length()) // 2
    while s:
        rx, ry = (x & s) > 0, (y & s) > 0
        dist += s * s * ((3 * rx.astype(np.int64)) ^ ry.astype(np.int64))
        flip = ~ry & rx; x[flip] = s - 1 - x[flip]; y[flip] = s - 1 - y[flip]
        swap = ~ry; x[swap], y[swap] = y[swap].copy(), x[swap].copy()
        s //= 2
    return np.argsort(dist, kind="stable")

def reference_scan(u, dt, A, B, C, D, z, bias):
    dt = F.softplus(dt + bias[None, :, None]); state = u.new_zeros(u.shape[0], u.shape[1], A.shape[1]); ys = []
    for i in range(u.shape[-1]):
        d = dt[:, :, i, None]
        state = torch.exp(d * A[None]) * state + d * u[:, :, i, None] * B[:, None, :, i]
        ys.append((state * C[:, None, :, i]).sum(-1) + D[None] * u[:, :, i])
    return torch.stack(ys, dim=-1) * F.silu(z)

def selective_scan(u, dt, A, B, C, D, z, bias, backend):
    u, dt, A, B, C, D, z, bias = (t.float().contiguous() for t in (u, dt, A, B, C, D, z, bias))
    if backend == "reference": return reference_scan(u, dt, A, B, C, D, z, bias)
    return KERNEL_FN(u, dt, A, B, C, D, z=z, delta_bias=bias, delta_softplus=True)

class MambaBlock(nn.Module):
    def __init__(self, d, s, conv, expand, backend):
        super().__init__()
        self.inner, self.s, self.rank, self.backend = d * expand, s, math.ceil(d / 16), backend
        self.in_proj = nn.Linear(d, 2 * self.inner, bias=False)
        self.dwconv = nn.Conv1d(self.inner, self.inner, conv, padding=conv - 1, groups=self.inner)
        self.x_proj = nn.Linear(self.inner, self.rank + 2 * s, bias=False)
        self.dt_proj = nn.Linear(self.rank, self.inner)
        nn.init.uniform_(self.dt_proj.weight, -self.rank ** -0.5, self.rank ** -0.5)
        dt = torch.exp(torch.rand(self.inner) * (math.log(0.1) - math.log(0.001)) + math.log(0.001))
        with torch.no_grad(): self.dt_proj.bias.copy_(dt + torch.log(-torch.expm1(-dt)))
        self.A_log = nn.Parameter(torch.arange(1, s + 1, dtype=torch.float32).log().repeat(self.inner, 1))
        self.D = nn.Parameter(torch.ones(self.inner))
        self.out_proj = nn.Linear(self.inner, d, bias=False)
    def forward(self, h):
        u, z = self.in_proj(h).transpose(1, 2).chunk(2, dim=1)
        u = F.silu(self.dwconv(u)[..., :h.shape[1]])
        low, b, c = self.x_proj(u.transpose(1, 2)).split([self.rank, self.s, self.s], dim=-1)
        dt = F.linear(low, self.dt_proj.weight).transpose(1, 2)
        out = selective_scan(u, dt, -self.A_log.float().exp(), b.transpose(1, 2), c.transpose(1, 2),
                             self.D, z, self.dt_proj.bias, self.backend)
        return self.out_proj(out.transpose(1, 2).to(h.dtype))

class SpatialMixer(nn.Module):
    def __init__(self, cfg, backend):
        super().__init__()
        args = (cfg["d_model"], cfg["d_state"], cfg["d_conv"], cfg["expand"], backend)
        self.norm = nn.LayerNorm(cfg["d_model"]); self.fwd = MambaBlock(*args); self.bwd = MambaBlock(*args)
    def forward(self, h, coords):
        order = torch.as_tensor(hilbert_order(coords.cpu().numpy()), device=h.device)
        seq = self.norm(h)[order][None]
        mixed = (self.fwd(seq) + self.bwd(seq.flip(1)).flip(1)) * 0.5
        return h + mixed[0, torch.argsort(order)]

class ClassSpecificHead(nn.Module):
    def __init__(self, d, a, k):
        super().__init__()
        self.v, self.u, self.att, self.classifier = nn.Linear(d, a), nn.Linear(d, a), nn.Linear(a, k), nn.Linear(d, k)
    def forward(self, h):
        attention = self.att(torch.tanh(self.v(h)) * torch.sigmoid(self.u(h))).softmax(dim=0)
        return (attention * self.classifier(h)).sum(0), attention

class MambaMIL(nn.Module):
    def __init__(self, cfg, backend):
        super().__init__(); self.cfg = cfg
        self.instance_encoder = nn.Sequential(nn.Linear(cfg["input_dim"], cfg["d_model"]), nn.ReLU(), nn.Dropout(cfg["dropout"]))
        self.mixer = SpatialMixer(cfg, backend)
        self.head = ClassSpecificHead(cfg["d_model"], cfg["attention_dim"], cfg["num_classes"])
    def forward(self, x, coords):
        if not 0 < len(x) <= self.cfg["max_full_bag"] or len(x) != len(coords): raise ValueError(f"Bag không hợp lệ: {len(x)} patch")
        return self.head(self.mixer(self.instance_encoder(x), coords))

def build_model(backend=SCAN_BACKEND): return MambaMIL(MODEL, backend).to(DEVICE)

# Kiểm tra: không phụ thuộc thứ tự patch, attention cộng lại bằng 1, CUDA kernel khớp bản tham chiếu, gradient hữu hạn.
seed_all(TRAIN["seed"])
net = build_model().eval()
rc = torch.tensor([(i // 8, i % 8) for i in range(48)], device=DEVICE); xs = torch.randn(48, MODEL["input_dim"], device=DEVICE)
perm = torch.randperm(48, device=DEVICE)
with torch.no_grad():
    logits, att = net(xs, rc)
    assert torch.allclose(att.sum(0), torch.ones(2, device=DEVICE), atol=1e-5)
    assert torch.allclose(net(xs[perm], rc[perm])[0], logits, atol=1e-4), "Model phụ thuộc thứ tự patch"
    ref = build_model("reference").eval(); ref.load_state_dict(net.state_dict())
    PARITY = float((ref(xs, rc)[0] - logits).abs().max()); assert PARITY < 2e-3, f"Kernel lệch bản tham chiếu: {PARITY}"
F.cross_entropy(net.train()(xs, rc)[0][None], torch.tensor([0], device=DEVICE)).backward()
assert all(p.grad is not None and torch.isfinite(p.grad).all() for p in net.parameters())
N_PARAMS = sum(p.numel() for p in net.parameters())
banner("MODEL CHECK: PASS", parameters=f"{N_PARAMS:,}", kernel_vs_reference=f"{PARITY:.2e}")
del net, ref, xs, rc; torch.cuda.empty_cache()
''')

md(r"""
## 3. Danh sách slide

Dùng đúng split có sẵn của dataset. Slide, bệnh nhân và bệnh viện được đổi thành mã (`s000`, `p000`, `h00`) để barcode TCGA
không xuất hiện trong kết quả.
""")

code(r'''
def find_runs():
    """Các output trước đây được attach vào notebook."""
    return sorted(p.parent for p in INPUT_ROOT.rglob("extraction_settings.json") if (p.parent / "features").is_dir())

manifests = sorted(INPUT_ROOT.rglob("DATASET_MANIFEST.csv"))
assert RUN_TEST or len(manifests) == 1, "Attach dataset dinhtri950/dataset-se374"
SETTINGS = {"id": EXTRACTION_ID, "dataset_sha256": None if RUN_TEST else sha_file(manifests[0]), **EXTRACTION}
def settings_of(run): return json.loads((run / "extraction_settings.json").read_text())
def compatible(run):   # cùng cấu hình và cùng phiên bản dataset (mã s000... phụ thuộc vào manifest)
    old = settings_of(run); return old["id"] == EXTRACTION_ID and (RUN_TEST or old["dataset_sha256"] == SETTINGS["dataset_sha256"])

PREVIOUS = find_runs(); SAME = [r for r in PREVIOUS if compatible(r)]
if len(SAME) < len(PREVIOUS): print(f"CẢNH BÁO: bỏ qua {len(PREVIOUS) - len(SAME)} output có cấu hình trích feature hoặc phiên bản dataset khác")

if RUN_TEST:
    assert not list(INPUT_ROOT.rglob("test_results.json")) and not (OUT / "test_results.json").exists(), "Tập test đã được chấm trước đó. Không chấm lại."
    trained = [r for r in SAME if (r / "model" / "training_report.json").is_file()
               and not json.loads((r / "model" / "training_report.json").read_text())["pilot"]]
    assert len(trained) == 1, f"Cần attach đúng một output đã train đầy đủ (tìm thấy {len(trained)})"
    SOURCE = trained[0]; SETTINGS = settings_of(SOURCE)
    SLIDES = pd.read_csv(SOURCE / "slides.csv")
else:
    raw = pd.read_csv(manifests[0], dtype=str, keep_default_na=False).sort_values("file_id").reset_index(drop=True)
    assert raw.file_id.is_unique and set(raw.label) == set(CLASSES) and set(raw.split) == {"train", "validation", "test"}
    for column in ("patient_id", "source_site"):
        assert raw.groupby(column).split.nunique().max() == 1, f"{column} xuất hiện ở nhiều split"
    code_of = lambda col, prefix, width: raw[col].map({v: f"{prefix}{i:0{width}d}" for i, v in enumerate(sorted(raw[col].unique()))})
    SLIDES = pd.DataFrame({"key": [f"s{i:03d}" for i in range(len(raw))], "patient": code_of("patient_id", "p", 3),
        "hospital": code_of("source_site", "h", 2), "split": raw.split, "label": raw.label, "bytes": raw.size_bytes.astype("int64")})
    PATHS = dict(zip(SLIDES.key, (manifests[0].parent / p for p in raw.image_path)))
    missing = [k for k, p in PATHS.items() if not p.is_file()]
    assert not missing, f"Thiếu {len(missing)} file slide trong dataset"
    assert all(PATHS[k].stat().st_size == b for k, b in zip(SLIDES.key, SLIDES.bytes)), "Kích thước file không khớp manifest"
if (OUT / "extraction_settings.json").is_file() and settings_of(OUT) != SETTINGS:
    print("Cấu hình hoặc dataset đã đổi: xóa kết quả cũ trong", OUT); shutil.rmtree(OUT)
for d in (FEATURES, OUT / "model", OUT / "figures", OUT / "contours"): d.mkdir(parents=True, exist_ok=True)
save_json(SETTINGS, OUT / "extraction_settings.json")
print("Output trước đây dùng được:", len(SAME))
display(SLIDES.groupby(["split", "label"]).agg(slides=("key", "size"), hospitals=("hospital", "nunique")))
''')

md(r"""
## 4. Cài TRIDENT

TRIDENT cần Python < 3.13, còn Mamba cần Python 3.13 của Kaggle, nên TRIDENT chạy trong môi trường Python 3.12 riêng.
""")

code(r'''
import re, struct
from concurrent.futures import ThreadPoolExecutor, as_completed

def read_mpp(path):
    """Micron/pixel ghi trong thư mục TIFF đầu tiên của file .svs (Aperio); 0 nếu không có."""
    with open(path, "rb", buffering=0) as f:
        head = f.read(16); e = {b"II": "<", b"MM": ">"}[head[:2]]; big = struct.unpack(e + "H", head[2:4])[0] == 43
        count_t, count_n, off_t, entry_t, off_n = ("Q", 8, "Q", "HHQ", 8) if big else ("H", 2, "I", "HHI", 4)
        f.seek(struct.unpack(e + off_t, head[8:16] if big else head[4:8])[0])
        n, size = struct.unpack(e + count_t, f.read(count_n))[0], 20 if big else 12
        table = f.read(n * size)
        for i in range(n):
            row = table[i * size:(i + 1) * size]; tag, _, length = struct.unpack(e + entry_t, row[:size - off_n])
            if tag == 270:   # ImageDescription
                f.seek(struct.unpack(e + off_t, row[size - off_n:])[0])
                m = re.search(r"MPP\s*=\s*([\d.]+)", f.read(length).decode("latin1"))
                return float(m[1]) if m else 0.0
    return 0.0

if not RUN_TEST:
    TRIDENT, TENV = TMP / "TRIDENT", TMP / "trident_env"
    TPY = TENV / "bin" / "python"
    def sh(*cmd, **kw):
        r = subprocess.run(list(map(str, cmd)), capture_output=True, text=True, timeout=2400, **kw)
        assert r.returncode == 0, f"Lệnh lỗi: {' '.join(map(str, cmd))[:200]}\n{(r.stdout + r.stderr)[-2500:]}"
        return r.stdout
    INSTALLED = TMP / "trident_installed"
    if not INSTALLED.exists():
        step("cài TRIDENT (Python 3.12 riêng)...")
        sh(sys.executable, "-m", "pip", "install", "-q", "uv")
        uv = [sys.executable, "-m", "uv"]
        shutil.rmtree(TRIDENT, ignore_errors=True); shutil.rmtree(TENV, ignore_errors=True)
        sh("git", "clone", "-q", "https://github.com/mahmoodlab/TRIDENT", TRIDENT)
        sh("git", "-C", TRIDENT, "checkout", "-q", EXTRACTION["trident_commit"])
        # Phikon-v2 chạy fp16: nhanh hơn khoảng 3 lần, feature gần như không đổi (cosine > 0.9999 trên 300 patch thật).
        source = TRIDENT / "trident" / "patch_encoder_models" / "load.py"; text = source.read_text()
        at = text.index("precision = torch.float32", text.index("class Phikonv2InferenceEncoder"))
        assert "class " not in text[text.index("class Phikonv2InferenceEncoder") + 6:at], "TRIDENT đã đổi cấu trúc"
        source.write_text(text[:at] + text[at:].replace("torch.float32", "torch.float16", 1))
        sh(*uv, "venv", "-q", "--python", "3.12", TENV)
        sh(*uv, "pip", "install", "-q", "--python", TPY, "--exclude-newer", "2026-12-20", "torch==2.11.0", "torchvision==0.26.0", TRIDENT)
        INSTALLED.touch()
    # Phikon-v2 đúng phiên bản đã ghim (giấy phép Owkin: phi thương mại).
    PHIKON = TMP / "phikon_v2"; PHIKON.mkdir(exist_ok=True)
    PINS = {"config.json": "31b069a93e6b68741aba703e9b44b01c2e0d00a251023fde2af8e6fd80bc77fc",
            "model.safetensors": "261ae680fa699b3b951597fd57aa19c02ef735805acb104b93af69b36d928569"}
    step("tải và kiểm tra Phikon-v2...")
    for name, sha in PINS.items():
        target = PHIKON / name
        if not target.exists() or sha_file(target) != sha:
            sh("curl", "-fsSL", "--retry", 3, "--speed-limit", 10000, "--speed-time", 60, "-o", target,
               f"https://huggingface.co/owkin/phikon-v2/resolve/{EXTRACTION['encoder_revision']}/{name}")
        assert sha_file(target) == sha, f"SHA-256 của {name} không khớp"
    # Đọc độ phân giải của mọi slide. Thiếu thông tin này thì không xác định được độ phóng đại 20x.
    # Tải sẵn model tìm vùng mô một lần: nếu để hai GPU cùng tải, một tiến trình sẽ lỗi.
    step("tải model tìm vùng mô...")
    sh(TPY, "-c", f"from trident.segmentation_models.load import segmentation_model_factory as f; f('{EXTRACTION['segmenter']}')", cwd=TMP)
    # Chỉ đọc phần đầu file (vài lần đọc nhỏ, song song): mở cả slide bằng OpenSlide qua ổ mạng của Kaggle rất chậm.
    step(f"đọc độ phân giải của {len(PATHS)} slide...")
    mpp = {}
    with ThreadPoolExecutor(16) as pool:
        jobs = {pool.submit(read_mpp, p): k for k, p in PATHS.items()}
        for i, job in enumerate(as_completed(jobs), 1):
            try: mpp[jobs[job]] = job.result()
            except Exception: mpp[jobs[job]] = -1.0
            if i % 40 == 0 or i == len(jobs): step(f"  {i}/{len(jobs)}")
    SLIDES["mpp"] = SLIDES.key.map(mpp)
    SLIDES["usable"] = SLIDES.mpp > 0
    banner("TRIDENT READY", setup_minutes=round(hours() * 60, 1), usable_slides=int(SLIDES.usable.sum()),
           excluded_no_resolution=int((~SLIDES.usable).sum()))
    display(SLIDES[~SLIDES.usable][["key", "split", "label", "mpp"]])
    SLIDES.to_csv(OUT / "slides.csv", index=False)
    assert (~SLIDES.usable).sum() <= MAX_NO_RESOLUTION, "Quá nhiều slide không đọc được hoặc thiếu độ phân giải: kiểm tra dataset"
''')

md(r"""
## 5. Trích feature

Mỗi lượt xử lý một nhóm slide: tìm vùng mô → tọa độ patch → lấy ngẫu nhiên tối đa `MAX_PATCHES_PER_SLIDE` → Phikon-v2.
Slide đã xong được giữ lại, nên có thể dừng và chạy tiếp ở lần sau.
""")

code(r'''
def grid_from(coords, attrs):
    """Tọa độ level-0 (x, y) -> ô lưới (row, col), và số patch lệch lưới quá 1 pixel."""
    size, overlap = float(attrs["patch_size"]), float(attrs["overlap"])
    stride = float(attrs["patch_size_level0"]) * (size - overlap) / size
    xy = coords - coords.min(axis=0); grid = np.rint(xy / stride)
    return grid[:, ::-1].astype(np.int64), int((np.abs(xy - grid * stride) > 0.25 * stride).any(axis=1).sum())

def read_bag(path):
    with h5py.File(path, "r") as f:
        x, coords = f["features"][()].astype(np.float32), f["coords"][()].astype(np.int64)
        attrs, encoder = dict(f["coords"].attrs), f["features"].attrs.get("encoder")
    encoder = encoder.decode() if isinstance(encoder, bytes) else encoder
    if encoder != EXTRACTION["encoder"]: raise ValueError(f"encoder {encoder!r}")
    if x.ndim != 2 or x.shape[1] != EXTRACTION["feature_dim"] or len(x) == 0 or len(x) != len(coords): raise ValueError(f"shape {x.shape}")
    if not np.isfinite(x).all(): raise ValueError("feature có NaN/Inf")
    cap = EXTRACTION["max_patches_per_slide"]
    if cap and len(x) > cap: raise ValueError(f"{len(x)} patch > giới hạn {cap}")
    rc, off_grid = grid_from(coords, attrs)
    if off_grid or len(np.unique(rc, axis=0)) != len(rc): raise ValueError("tọa độ không nằm trên lưới patch")
    return x, rc, int(attrs.get("n_tissue_patches", len(x)))

def cap_patches(path, key):
    """Giữ ngẫu nhiên tối đa N patch; cùng slide và seed luôn cho cùng kết quả."""
    with h5py.File(path, "r+") as f:
        if "n_tissue_patches" in f["coords"].attrs: return
        coords, attrs = f["coords"][()], dict(f["coords"].attrs); cap = EXTRACTION["max_patches_per_slide"]
        attrs["n_tissue_patches"] = len(coords)
        if cap and len(coords) > cap:
            seed = int(hashlib.sha256(f"{EXTRACTION['sampling_seed']}:{key}".encode()).hexdigest()[:8], 16)
            coords = coords[np.sort(np.random.default_rng(seed).choice(len(coords), cap, replace=False))]
        del f["coords"]; f.create_dataset("coords", data=coords)
        for k, v in attrs.items(): f["coords"].attrs[k] = v

def trident(task, stage, job, log):
    e = EXTRACTION
    cmd = [TPY, TRIDENT / "run_batch_of_slides.py", "--task", task, "--wsi_dir", stage, "--job_dir", job, "--skip_errors",
           "--gpus", *range(N_GPUS), "--segmenter", e["segmenter"], "--mag", e["magnification"], "--patch_size", e["patch_size"],
           "--overlap", e["overlap"], "--patch_encoder", e["encoder"], "--patch_encoder_ckpt_path", PHIKON / "model.safetensors",
           "--seg_batch_size", 16, "--feat_batch_size", FEATURE_BATCH_SIZE]
    with open(log, "a") as f:
        p = subprocess.Popen(list(map(str, cmd)), cwd=TRIDENT, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        try: return p.wait(timeout=max(60, (HARD_STOP_HOURS - hours()) * 3600))
        except subprocess.TimeoutExpired: return "timeout"
        finally:
            try: os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError: pass

def collect(source, key):
    """Kiểm tra file feature rồi mới đưa vào output. Trả về lỗi, hoặc None nếu đạt."""
    try: read_bag(source)
    except Exception as exc: return f"{type(exc).__name__}: {exc}"
    tmp = FEATURES / f".{key}.tmp"
    with h5py.File(source, "r") as a, h5py.File(tmp, "w") as b:   # lưu float16: một nửa dung lượng
        for name, dtype in (("features", np.float16), ("coords", np.int64)):
            b.create_dataset(name, data=a[name][()].astype(dtype))
            for k, v in a[name].attrs.items(): b[name].attrs[k] = v
    os.replace(tmp, FEATURES / f"{key}.h5")

def stage_slides(keys, stage):
    """Chép slide sang ổ cục bộ: đọc ngẫu nhiên từng patch qua ổ mạng rất chậm. Không đủ chỗ thì đọc trực tiếp."""
    t, total = time.time(), sum(PATHS[k].stat().st_size for k in keys)
    if shutil.disk_usage(stage).free < total + 10e9:
        for k in keys: (stage / f"{k}.svs").symlink_to(PATHS[k])
        return step("  ổ tạm không đủ chỗ: đọc slide trực tiếp từ dataset")
    with ThreadPoolExecutor(4) as pool:
        jobs = {k: pool.submit(shutil.copyfile, PATHS[k], stage / f"{k}.svs") for k in keys}
    for k, job in jobs.items():
        if job.exception(): print(f"  không chép được {k}: {type(job.exception()).__name__}"); (stage / f"{k}.svs").unlink(missing_ok=True)
    step(f"  đã chép {len(keys)} slide, {total / 1e9:.1f} GB, {total / 1e6 / max(time.time() - t, 1e-3):.0f} MB/s")

def extract(keys):
    work = Path(tempfile.mkdtemp(dir=TMP)); stage, job, log = work / "slides", work / "job", work / "log.txt"; stage.mkdir()
    stage_slides(keys, stage)
    coords_dir = job / f"{EXTRACTION['magnification']:g}x_{EXTRACTION['patch_size']}px_{EXTRACTION['overlap']}px_overlap"
    problems = {}
    for task in ("seg", "coords", "feat"):
        result = trident(task, stage, job, log); step(f"  TRIDENT {task}: xong")
        if result != 0: print(f"  TRIDENT {task}: {result}\n" + log.read_text(errors="replace")[-1500:])
        if result == "timeout": break
        if task == "coords":
            for k in keys:
                if (coords_dir / "patches" / f"{k}_patches.h5").is_file(): cap_patches(coords_dir / "patches" / f"{k}_patches.h5", k)
    for k in keys:
        source = coords_dir / f"features_{EXTRACTION['encoder']}" / f"{k}.h5"
        error = collect(source, k) if source.is_file() else "TRIDENT không tạo feature"
        if error: problems[k] = error
        contour = job / "contours" / f"{k}.jpg"
        if contour.is_file(): shutil.copyfile(contour, OUT / "contours" / contour.name)
    if problems: shutil.copyfile(log, OUT / "last_trident_error.log")
    shutil.rmtree(work, ignore_errors=True)
    return problems
''')

code(r'''
def is_done(key): return (FEATURES / f"{key}.h5").is_file()

if not RUN_TEST:
    usable = SLIDES[SLIDES.usable]
    if PILOT:   # một slide cỡ trung bình cho mỗi lớp ở train và validation
        picks = [g.sort_values("bytes").key.iloc[len(g) // 2] for _, g in usable[usable.split != "test"].groupby(["split", "label"])]
        WANTED = usable[usable.key.isin(picks)]
    else: WANTED = usable
    # Chia phần cân bằng theo dung lượng; mọi người nhận cùng một cách chia.
    load, owner = [0] * NUM_PARTS, {}
    for k, b in WANTED.sort_values(["bytes", "key"], ascending=[False, True])[["key", "bytes"]].itertuples(index=False):
        i = load.index(min(load)); owner[k] = i; load[i] += b
    mine = [k for k in WANTED.key if owner[k] == PART]

    for run in SAME:   # dùng lại feature và ảnh vùng mô của các lần chạy trước
        if (run / "contours.zip").is_file(): shutil.unpack_archive(run / "contours.zip", OUT / "contours")
        for k in WANTED.key:
            if not is_done(k) and (run / "features" / f"{k}.h5").is_file():
                error = collect(run / "features" / f"{k}.h5", k)
                if error: print(f"Bỏ feature cũ {k}: {error}")
    restored = sum(map(is_done, WANTED.key))

    failures, batch_hours, tried = {}, 0.0, set()
    t0 = hours()
    while True:
        todo = [k for k in mine if not is_done(k)]
        batch = [k for k in todo if k not in tried][:SLIDES_PER_BATCH]
        retry = not batch
        if retry: batch = [k for k in todo if failures.get(k, (0,))[0] == 1][:SLIDES_PER_BATCH]   # thử lại đúng một lần
        if not batch: break
        if hours() + batch_hours > STOP_AFTER_HOURS: print("Hết thời gian cho phép: dừng để lưu tiến độ."); break
        start = hours(); problems = extract(batch); tried.update(batch); batch_hours = max(batch_hours, hours() - start)
        for k in batch:
            if k in problems: failures[k] = (failures.get(k, (0,))[0] + 1, problems[k])
            else: failures.pop(k, None)
        print(f"[{hours():5.2f} h] {'retry ' if retry else ''}{sum(map(is_done, mine))}/{len(mine)} slide xong, lỗi {len(problems)}", flush=True)

    done = [k for k in WANTED.key if is_done(k)]
    new = len(done) - restored
    FAILED = {k: e for k, (n, e) in failures.items() if n >= 2}
    pending = [k for k in WANTED.key if k not in done and k not in FAILED]
    minutes = (hours() - t0) * 60 / new if new else None
    save_json({"wanted": len(WANTED), "done": len(done), "restored": restored, "pending": len(pending), "failed": FAILED,
               "minutes_per_slide": minutes, "part": PART, "num_parts": NUM_PARTS}, OUT / "extraction_report.json")
    READY = not pending and len(FAILED) <= (0 if PILOT else MAX_FAILED_SLIDES)
    banner("FEATURES", done=f"{len(done)}/{len(WANTED)}", reused=restored, failed=len(FAILED), waiting=len(pending),
           minutes_per_slide=round(minutes, 2) if minutes else "-", next_step="train" if READY else "KHÔNG train")
    if PILOT and minutes: print(f"Ước tính cho {len(usable)} slide: {minutes * len(usable) / 60:.1f} giờ (thô, vì mỗi nhóm nhỏ tốn thêm thời gian nạp model)")
    if FAILED: display(pd.Series(FAILED, name="lỗi"))
    if pending: print("CHƯA XONG: lưu version này, attach output của nó (và của các PART khác), rồi chạy lại.")
    elif not READY: print("QUÁ NHIỀU SLIDE LỖI: xem last_trident_error.log.")
else: READY = False
''')

md(r"""
## 6. Kiểm tra feature
""")

code(r'''
BAGS = {}
def load_split(split, folder):
    rows = SLIDES[(SLIDES.split == split) & SLIDES.key.map(lambda k: (folder / f"{k}.h5").is_file())]
    for k in rows.key:
        x, rc, total = read_bag(folder / f"{k}.h5"); BAGS[k] = (torch.from_numpy(x).half(), torch.from_numpy(rc), total)
    assert set(rows.label) == set(CLASSES), f"{split} thiếu một lớp"
    return rows.reset_index(drop=True)

if READY:
    TRAIN_SET, VAL_SET = load_split("train", FEATURES), load_split("validation", FEATURES)
    both = pd.concat([TRAIN_SET, VAL_SET])
    assert not set(TRAIN_SET.patient) & set(VAL_SET.patient) and not set(TRAIN_SET.hospital) & set(VAL_SET.hospital)
    used = np.array([len(BAGS[k][0]) for k in both.key]); total = np.array([BAGS[k][2] for k in both.key])
    assert used.max() <= MODEL["max_full_bag"], "Slide có quá nhiều patch: tăng max_full_bag"
    display(both.groupby(["split", "label"]).size().rename("slides").to_frame())
    print(f"Patch dùng mỗi slide: trung vị {int(np.median(used)):,}, nhỏ nhất {used.min():,}, lớn nhất {used.max():,}")
    print(f"Tỷ lệ mô được dùng: trung vị {np.median(used / total):.0%}, thấp nhất {(used / total).min():.0%}")
    if used.min() < 100: print("CẢNH BÁO: có slide dưới 100 patch, hãy xem ảnh trong contours.zip")
''')

md(r"""
## 7. Huấn luyện

Mỗi bước học một slide. Epoch tốt nhất được chọn theo **validation loss**; tập test không được đọc ở đây.
""")

code(r'''
from sklearn.metrics import roc_auc_score, confusion_matrix, f1_score, balanced_accuracy_score, roc_curve

def metrics(y, p):
    """p = xác suất LUSC."""
    y, p = np.asarray(y), np.asarray(p); pred = (p >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {"n": len(y), "roc_auc": float(roc_auc_score(y, p)) if len(set(y)) == 2 else None, "accuracy": float((pred == y).mean()),
            "balanced_accuracy": float(balanced_accuracy_score(y, pred)), "macro_f1": float(f1_score(y, pred, labels=[0, 1], average="macro", zero_division=0)),
            "LUAD_recall": float(tn / max(tn + fp, 1)), "LUSC_recall": float(tp / max(tp + fn, 1)),
            "brier": float(np.mean((p - y) ** 2)), "confusion": [[int(tn), int(fp)], [int(fn), int(tp)]]}

def predict(model, rows):
    model.eval(); out = []
    with torch.no_grad():
        for k, label in zip(rows.key, rows.label):
            x, rc, _ = BAGS[k]; logits, _ = model(x.to(DEVICE).float(), rc.to(DEVICE)); y = CLASSES.index(label)
            out.append((k, y, float(logits.softmax(0)[1]), float(F.cross_entropy(logits[None], torch.tensor([y], device=DEVICE)))))
    return pd.DataFrame(out, columns=["key", "y", "p_LUSC", "loss"])

def train_model():
    c = TRAIN; seed_all(c["seed"]); model = build_model()
    plain = lambda n, p: n.endswith(("A_log", ".D", ".bias")) or p.ndim < 2      # không áp weight decay
    groups = [{"params": [p for n, p in model.named_parameters() if not plain(n, p)], "weight_decay": c["weight_decay"]},
              {"params": [p for n, p in model.named_parameters() if plain(n, p)], "weight_decay": 0.0}]
    opt = torch.optim.AdamW(groups, lr=c["lr"])
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=c["scheduler_factor"], patience=c["scheduler_patience"], min_lr=c["min_lr"])
    y_train = np.array([CLASSES.index(v) for v in TRAIN_SET.label]); counts = np.bincount(y_train, minlength=2)
    weights = torch.tensor(len(y_train) / (2 * counts), dtype=torch.float32, device=DEVICE)
    history, best, best_epoch = [], float("inf"), 0
    for epoch in range(1, (2 if PILOT else c["epochs"]) + 1):
        t = time.time(); model.train(); rng = np.random.default_rng([c["seed"], epoch]); total = 0.0; lr = opt.param_groups[0]["lr"]
        for i in rng.permutation(len(TRAIN_SET)):
            x, rc, _ = BAGS[TRAIN_SET.key[i]]
            if len(x) > c["max_train_patches"]:
                take = torch.from_numpy(rng.choice(len(x), c["max_train_patches"], replace=False)); x, rc = x[take], rc[take]
            y = int(y_train[i]); opt.zero_grad(set_to_none=True)
            loss = weights[y] * F.cross_entropy(model(x.to(DEVICE).float(), rc.to(DEVICE))[0][None], torch.tensor([y], device=DEVICE))
            loss.backward(); nn.utils.clip_grad_norm_(model.parameters(), c["clip_norm"], error_if_nonfinite=True); opt.step()
            total += float(loss.detach())
        val = predict(model, VAL_SET); m = metrics(val.y, val.p_LUSC); val_loss = float(val.loss.mean()); sched.step(val_loss)
        history.append({"epoch": epoch, "lr": lr, "train_loss": total / len(TRAIN_SET), "val_loss": val_loss,
                        "val_auc": m["roc_auc"], "val_accuracy": m["accuracy"], "seconds": time.time() - t})
        if val_loss < best:
            best, best_epoch = val_loss, epoch
            torch.save({"model": model.state_dict(), "config": MODEL, "classes": CLASSES, "epoch": epoch, "extraction_id": EXTRACTION_ID}, OUT / "model" / "best.pt")
        print(f"epoch {epoch:3d} | train {history[-1]['train_loss']:.4f} | val {val_loss:.4f} | val AUC {m['roc_auc']:.3f} | "
              f"val acc {m['accuracy']:.3f} | {history[-1]['seconds']:.1f}s{'  *' if best_epoch == epoch else ''}", flush=True)
        if epoch - best_epoch >= c["early_stop_patience"]: print(f"Dừng sớm; epoch tốt nhất: {best_epoch}"); break
    return pd.DataFrame(history), best_epoch

def load_model(folder):
    ck = torch.load(folder / "model" / "best.pt", map_location=DEVICE, weights_only=True)
    assert ck["config"] == MODEL and ck["classes"] == CLASSES and ck["extraction_id"] == EXTRACTION_ID, "Model không khớp cấu hình hiện tại"
    model = build_model(); model.load_state_dict(ck["model"]); return model.eval()

if READY:
    t = time.time(); HISTORY, BEST_EPOCH = train_model(); HISTORY.to_csv(OUT / "model" / "history.csv", index=False)
    banner("TRAINING DONE", best_epoch=BEST_EPOCH, epochs=len(HISTORY), minutes=round((time.time() - t) / 60, 1))
''')

md(r"""
## 8. Kết quả validation

Validation cũng được dùng để chọn epoch, nên các số này **hơi lạc quan** và không thay cho kết quả test.
""")

code(r'''
def show_results(pred, title, stem):
    m = metrics(pred.y, pred.p_LUSC); fig, ax = plt.subplots(1, 2, figsize=(9, 3.8)); cm = np.array(m["confusion"])
    ax[0].imshow(cm, cmap="Blues", vmin=0)
    for i in range(2):
        for j in range(2): ax[0].text(j, i, cm[i, j], ha="center", va="center", fontsize=14, color="white" if cm[i, j] > cm.max() * 0.55 else "black")
    ax[0].set(xticks=[0, 1], yticks=[0, 1], xticklabels=CLASSES, yticklabels=CLASSES, xlabel="Dự đoán", ylabel="Thật", title="Confusion matrix")
    fpr, tpr, _ = roc_curve(pred.y, pred.p_LUSC); ax[1].plot(fpr, tpr, label=f"AUC = {m['roc_auc']:.3f}"); ax[1].plot([0, 1], [0, 1], "k--", lw=0.8)
    ax[1].set(xlabel="False positive rate", ylabel="True positive rate", title="ROC (LUSC)"); ax[1].legend()
    fig.suptitle(title); fig.tight_layout(); fig.savefig(OUT / "figures" / f"{stem}.png", dpi=140); plt.show(); plt.close(fig)
    display(pd.Series({k: v for k, v in m.items() if k != "confusion"}, name=title).to_frame().round(4))
    by = pd.DataFrame([{"hospital": h, **{k: metrics(g.y, g.p_LUSC)[k] for k in ("n", "roc_auc", "accuracy")}} for h, g in pred.groupby("hospital")])
    display(by.round(3)); return m, by

if READY:
    model = load_model(OUT)
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.5))
    ax[0].plot(HISTORY.epoch, HISTORY.train_loss, "o-", label="train"); ax[0].plot(HISTORY.epoch, HISTORY.val_loss, "o-", label="validation"); ax[0].set(xlabel="Epoch", title="Loss")
    ax[1].plot(HISTORY.epoch, HISTORY.val_auc, "o-", label="AUC"); ax[1].plot(HISTORY.epoch, HISTORY.val_accuracy, "o-", label="accuracy"); ax[1].set(xlabel="Epoch", title="Validation")
    for a in ax: a.axvline(BEST_EPOCH, ls=":", color="k"); a.legend()
    fig.tight_layout(); fig.savefig(OUT / "figures" / "training_curves.png", dpi=140); plt.show(); plt.close(fig)

    VAL_PRED = predict(model, VAL_SET).merge(SLIDES[["key", "patient", "hospital"]], on="key")
    VAL_PRED.to_csv(OUT / "validation_predictions.csv", index=False)
    train_pred = predict(model, TRAIN_SET)
    VAL_METRICS, by_hospital = show_results(VAL_PRED, "Validation" + (" (PILOT: không có ý nghĩa)" if PILOT else ""), "validation")
    TRAIN_AUC = metrics(train_pred.y, train_pred.p_LUSC)["roc_auc"]
    save_json({"pilot": PILOT, "extraction_id": EXTRACTION_ID, "model": MODEL, "train": TRAIN, "best_epoch": BEST_EPOCH, "parameters": N_PARAMS,
               "n_train": len(TRAIN_SET), "n_validation": len(VAL_SET), "failed_slides": FAILED, "excluded_no_resolution": SLIDES.key[~SLIDES.usable].tolist(), "train_auc": TRAIN_AUC, "validation": VAL_METRICS,
               "validation_by_hospital": json.loads(by_hospital.to_json(orient="records")), "checkpoint_sha256": sha_file(OUT / "model" / "best.pt"),
               "note": "validation cũng dùng để chọn epoch; không phải kết quả test"}, OUT / "model" / "training_report.json")
    print(f"AUC train {TRAIN_AUC:.3f} | AUC validation {VAL_METRICS['roc_auc']:.3f}")
    if not PILOT and VAL_METRICS["roc_auc"] < 0.65: print("CẢNH BÁO: gần mức đoán ngẫu nhiên. Kiểm tra contours.zip và đường học trước khi chấm test.")
''')

md(r"""
### Attention map

Màu sáng là patch model chú ý nhiều hơn. Đây là tín hiệu của model, **không phải vị trí khối u**.
""")

code(r'''
if READY:
    shown = VAL_PRED.sort_values("key").groupby("y").head(2)
    fig, axes = plt.subplots(1, len(shown), figsize=(4.4 * len(shown), 4.6), squeeze=False)
    for ax, row in zip(axes[0], shown.itertuples()):
        x, rc, _ = BAGS[row.key]
        with torch.no_grad(): att = model(x.to(DEVICE).float(), rc.to(DEVICE))[1].cpu().numpy()
        k = int(row.p_LUSC >= 0.5); rank = att[:, k].argsort().argsort() / max(len(att) - 1, 1)
        ax.scatter(rc[:, 1], rc[:, 0], c=rank, s=5, cmap="inferno"); ax.invert_yaxis(); ax.set_aspect("equal"); ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(f"{row.key} | thật {CLASSES[row.y]}\ndự đoán {CLASSES[k]} (p LUSC = {row.p_LUSC:.2f})", fontsize=10)
    fig.suptitle("Thứ hạng attention trong từng slide"); fig.tight_layout(); fig.savefig(OUT / "figures" / "attention.png", dpi=140); plt.show(); plt.close(fig)
''')

md(r"""
## 9. Chấm test — một lần duy nhất

Chỉ chạy khi `RUN_TEST = True`. Dùng model đã lưu, không train lại. Sau khi xem kết quả này, **không** chỉnh model rồi chấm lại.
""")

code(r'''
if RUN_TEST:
    report = json.loads((SOURCE / "model" / "training_report.json").read_text())
    assert sha_file(SOURCE / "model" / "best.pt") == report["checkpoint_sha256"], "File model đã bị thay đổi"
    model = load_model(SOURCE); expected = SLIDES[(SLIDES.split == "test") & SLIDES.usable]
    TEST_SET = load_split("test", SOURCE / "features")
    absent = sorted(set(expected.key) - set(TEST_SET.key)); assert len(absent) <= MAX_FAILED_SLIDES, f"Thiếu feature của {len(absent)} slide test"
    TEST_PRED = predict(model, TEST_SET).merge(SLIDES[["key", "patient", "hospital"]], on="key")
    TEST_METRICS, by_hospital = show_results(TEST_PRED, "Test (chấm một lần)", "test")
    # Khoảng tin cậy 95%: bootstrap theo bệnh nhân trong từng lớp (mỗi bệnh nhân có một slide).
    assert TEST_PRED.patient.is_unique
    rng = np.random.default_rng(TRAIN["seed"]); groups = [np.flatnonzero(TEST_PRED.y == c) for c in (0, 1)]; boot = []
    for _ in range(2000):
        g = TEST_PRED.iloc[np.concatenate([rng.choice(i, len(i)) for i in groups])]; m = metrics(g.y, g.p_LUSC)
        boot.append([m["roc_auc"], m["accuracy"], m["macro_f1"]])
    low, high = np.percentile(boot, [2.5, 97.5], axis=0); names = ["roc_auc", "accuracy", "macro_f1"]
    CI = {n: [float(a), float(b)] for n, a, b in zip(names, low, high)}
    TEST_PRED.to_csv(OUT / "test_predictions.csv", index=False)
    save_json({"test": TEST_METRICS, "ci95": CI, "by_hospital": json.loads(by_hospital.to_json(orient="records")), "missing_slides": absent,
               "excluded_no_resolution": SLIDES.key[(SLIDES.split == "test") & ~SLIDES.usable].tolist(),
               "checkpoint_sha256": report["checkpoint_sha256"], "limits": f"{TEST_PRED.hospital.nunique()} bệnh viện; CI không phản ánh khác biệt giữa bệnh viện"}, OUT / "test_results.json")
    shutil.copytree(SOURCE / "model", OUT / "model", dirs_exist_ok=True)
    banner("TEST RESULT", **{n: f"{TEST_METRICS[n]:.3f}  (95% CI {CI[n][0]:.3f}-{CI[n][1]:.3f})" for n in names}, slides=len(TEST_PRED), missing=len(absent))
''')

md(r"""
## 10. Kết thúc
""")

code(r'''
shutil.rmtree(TMP, ignore_errors=True)
if any((OUT / "contours").iterdir()): shutil.make_archive(str(OUT / "contours"), "zip", OUT / "contours")   # một file thay vì hàng trăm
shutil.rmtree(OUT / "contours")
leaks = [p.name for p in OUT.rglob("*") if p.is_file() and ("TCGA-" in p.name or (p.suffix != ".h5" and b"TCGA-" in p.read_bytes()))]
for p in OUT.rglob("*.log"):
    if p.name in leaks: p.unlink(); leaks.remove(p.name)
assert not leaks, f"Barcode TCGA có trong output: {leaks}"
size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file()) / 1e9
if RUN_TEST: nxt = "Xong. Ghi kết quả test vào báo cáo; không chấm lại."
elif not READY: nxt = "Lưu version này, attach output của nó, rồi chạy lại để tiếp tục."
elif PILOT: nxt = "Chạy thử thành công. Đặt PILOT = False, attach output này, rồi Save & Run All."
else: nxt = "Xem kết quả validation. Khi đã chốt model: RUN_TEST = True, attach output này, chạy đúng một lần."
banner("FINISHED", mode=MODE, hours=round(hours(), 2), output_gb=round(size, 2), output=OUT, next=nxt)
''')


def build():
    cells = []
    for i, (kind, text) in enumerate(CELLS, start=1):
        cell = {"cell_type": kind, "id": f"se374-{i:02d}", "metadata": {}, "source": text.splitlines(keepends=True)}
        if kind == "code":
            compile(text, f"cell {i}", "exec")
            cell |= {"execution_count": None, "outputs": []}
        cells.append(cell)
    return {"cells": cells, "nbformat": 4, "nbformat_minor": 5, "metadata": {
        "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
        "language_info": {"name": "python", "version": "3.13"}}}


if __name__ == "__main__":
    target = HERE / "se374_m1.ipynb"
    target.write_text(json.dumps(build(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", target.name, len(CELLS), "cells")
