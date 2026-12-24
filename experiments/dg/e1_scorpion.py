"""E1: learned scanner-shift generator vs affine maps on SCORPION. Rules: PROTOCOL-E1.md.

    python e1_scorpion.py extract --zip data/dg/scorpion/zip/SCORPION_dataset.zip
    python e1_scorpion.py run                       # all folds and held-out scanners -> raw per-slide results
    python e1_scorpion.py report                    # tables, bootstrap intervals, go/no-go
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from wsi_ai.runtime import paths as wsi_paths

HERE = Path(__file__).resolve().parent
SEED, FOLDS = 42, 5
TILES = {224: (144, 656), 512: (0, 512)}      # tile size: left/top offsets inside the 1024 px (800 um) patch
LAMBDAS = (1.0, 10.0, 100.0, 1e3, 1e4)      # ridge grid, chosen on inner validation
LRS = (3e-4, 1e-3)                          # generator grid, chosen on inner validation
MAX_STEPS, EVAL_EVERY, PATIENCE, BATCH = 2000, 100, 5, 128
W_ID, W_COS = 0.5, 1.0
METHODS = ("identity", "mean_shift", "adain", "paired_affine", "cond_affine", "G")


# ---------------------------------------------------------------- features
def extract(zip_path: Path, out: Path, batch: int, tile: int) -> None:
    from PIL import Image

    from scorpion_index import index_archive
    from wsi_ai.features.encoder import EncoderConfig, load_encoder

    md5 = hashlib.md5(zip_path.read_bytes()).hexdigest()
    assert md5 == "21e4c586c76a42f3a69b6a5361882a01", "SCORPION checksum mismatch"
    enc = load_encoder(EncoderConfig("phikon_v2", wsi_paths.repo_root() / "data/models/encoders"), "cuda")
    with zipfile.ZipFile(zip_path) as z:
        rows = index_archive(z)              # (member, slide, region, scanner)
        scanners = sorted({r[3] for r in rows}); keys = sorted({(r[1], r[2]) for r in rows})
        assert len(scanners) == 5 and len(rows) == len(keys) * 5, (scanners, len(rows), len(keys))
        X = np.zeros((len(keys), 4, 5, 1024), "f4"); buf, where = [], []
        t = time.time()

        def flush() -> None:
            with torch.inference_mode():
                f = enc.encode_batch(torch.stack(buf)).cpu().numpy()      # full precision; module.half() corrupts the output
            for v, (a, b, c) in zip(f, where): X[a, b, c] = v
            buf.clear(); where.clear()

        pos = {k: i for i, k in enumerate(keys)}
        for n, (member, slide, region, scanner) in enumerate(rows, 1):
            im = Image.open(io.BytesIO(z.read(member))).convert("RGB")
            assert im.size == (1024, 1024), im.size
            for j in range(4):
                x, y = TILES[tile][j % 2], TILES[tile][j // 2]
                buf.append(enc.preprocess_patch(im.crop((x, y, x + tile, y + tile))))
                where.append((pos[slide, region], j, scanners.index(scanner)))
                if len(buf) == batch: flush()
            if n % 400 == 0: print(f"{n}/{len(rows)} patches, {time.time() - t:.0f} s", flush=True)
        if buf: flush()
    assert np.isfinite(X).all() and (np.abs(X).sum(-1) > 0).all()
    # Independent check: re-encode random tiles on the CPU and compare with what will be saved.
    enc.module.cpu(); worst = 1.0
    with zipfile.ZipFile(zip_path) as z, torch.inference_mode():
        for n in np.random.default_rng(SEED).choice(len(rows), 24, replace=False):
            member, slide, region, scanner = rows[n]; im = Image.open(io.BytesIO(z.read(member))).convert("RGB")
            f = enc.module(enc.preprocess_patch(im.crop((TILES[tile][0], TILES[tile][0], TILES[tile][0] + tile, TILES[tile][0] + tile)))[None])[0]
            worst = min(worst, float(F.cosine_similarity(f, torch.tensor(X[pos[slide, region], 0, scanners.index(scanner)]), dim=0)))
    print("lowest cosine against the CPU:", worst); assert worst > 0.999, "GPU features do not match the CPU"
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez(out, X=X, slide=np.array([k[0] for k in keys]), scanners=np.array(scanners), encoder=enc.weights_sha256, tile=tile)
    print("features", X.shape, scanners, "slides", len({k[0] for k in keys}))


# ---------------------------------------------------------------- methods
class Space:
    """Everything estimated from training slides: scaling, scanner statistics and descriptors."""

    def __init__(self, X: torch.Tensor, train_scanners: list[int]) -> None:      # X: tiles x scanners x dim
        pool = X[:, train_scanners].reshape(-1, X.shape[-1])
        self.mu, self.sd = pool.mean(0), pool.std(0) + 1e-6
        self.mean, self.std = X.mean(0), X.std(0) + 1e-6                         # per scanner, unpaired
        d = torch.cat([(self.mean - self.mu) / self.sd, (self.std / self.sd).log()], -1)
        self.centre = d[train_scanners].mean(0); u = d - self.centre
        _, s, vh = torch.linalg.svd(u[train_scanners], full_matrices=False)
        k = len(train_scanners) - 1
        self.c = u @ vh[:k].T / (s[0] / len(train_scanners) ** 0.5)

    def z(self, h: torch.Tensor) -> torch.Tensor: return (h - self.mu) / self.sd
    def raw(self, z: torch.Tensor) -> torch.Tensor: return z * self.sd + self.mu


class Block(nn.Module):
    def __init__(self, d: int, heads: int, p: float) -> None:
        super().__init__()
        self.n1, self.n2, self.n3 = nn.LayerNorm(d), nn.LayerNorm(d), nn.LayerNorm(d)
        self.cross = nn.MultiheadAttention(d, heads, dropout=p, batch_first=True)
        self.self_ = nn.MultiheadAttention(d, heads, dropout=p, batch_first=True)
        self.ff = nn.Sequential(nn.Linear(d, 2 * d), nn.GELU(), nn.Dropout(p), nn.Linear(2 * d, d))

    def forward(self, x, c):
        x = x + self.cross(self.n1(x), c, c, need_weights=False)[0]
        y = self.n2(x); x = x + self.self_(y, y, y, need_weights=False)[0]
        return x + self.ff(self.n3(x))


class Generator(nn.Module):
    """Chunk tokens of h attend to condition tokens made from the target scanner's descriptor (HistAug-style)."""

    def __init__(self, dim: int, cond: int, chunks: int = 32, d: int = 128, depth: int = 3, heads: int = 4, tokens: int = 4, p: float = 0.1) -> None:
        super().__init__()
        self.chunks, self.tokens, self.d = chunks, tokens, d
        self.inp = nn.Linear(dim // chunks, d); self.pos = nn.Parameter(torch.randn(1, chunks, d) * 0.02)
        self.cond = nn.Sequential(nn.Linear(cond, d), nn.GELU(), nn.Linear(d, tokens * d))
        self.blocks = nn.ModuleList(Block(d, heads, p) for _ in range(depth))
        self.head = nn.Sequential(nn.LayerNorm(d * chunks), nn.Dropout(p), nn.Linear(d * chunks, dim))
        nn.init.zeros_(self.head[-1].weight); nn.init.zeros_(self.head[-1].bias)      # starts as identity

    def forward(self, z, c):
        x = self.inp(z.view(len(z), self.chunks, -1)) + self.pos; c = self.cond(c).view(len(c), self.tokens, self.d)
        for b in self.blocks: x = b(x, c)
        return z + self.head(x.flatten(1))


def pairs(scanners): return [(s, t) for s in scanners for t in scanners if s != t]
def fid(a, b): return F.cosine_similarity(a, b, dim=-1)


def ridge(A, B, lam, dev=None):
    """Ridge with an unpenalised intercept; A, B: rows x columns. Solved on the CPU (the laptop GPU is shared)."""
    dev = dev or A.device; A, B = A.cpu(), B.cpu()
    ma, mb = A.mean(0), B.mean(0); A0, B0 = (A - ma).double(), (B - mb).double()
    W = torch.linalg.solve(A0.T @ A0 + lam * torch.eye(A.shape[1], dtype=torch.float64), A0.T @ B0).float()
    ma, mb, W = ma.to(dev), mb.to(dev), W.to(dev)
    return lambda x: (x - ma) @ W + mb


def pick(fits, score):
    best = max(fits, key=lambda f: score(f[1])); return best


def fit_generator(sp, Xt, Xv, scanners, seed):
    """Best learning rate and step on the inner validation slides."""
    dev = Xt.device; val = pairs(scanners); best = (-1.0, None, None)
    for lr in LRS:
        torch.manual_seed(seed); g = torch.Generator(device="cpu").manual_seed(seed)
        net = Generator(Xt.shape[-1], sp.c.shape[1]).to(dev)
        opt = torch.optim.AdamW(net.parameters(), lr=lr, weight_decay=0.05); sc = torch.tensor(scanners); local, stale = -1.0, 0
        for step in range(1, MAX_STEPS + 1):
            net.train(); i = torch.randint(len(Xt), (BATCH,), generator=g)
            a = torch.randint(len(sc), (BATCH,), generator=g); b = (a + torch.randint(1, len(sc), (BATCH,), generator=g)) % len(sc)
            s, t = sc[a], sc[b]; hs, ht = Xt[i.to(dev), s.to(dev)], Xt[i.to(dev), t.to(dev)]; zs = sp.z(hs)
            both = net(torch.cat([zs, zs]), torch.cat([sp.c[t.to(dev)], sp.c[s.to(dev)]]))
            out, same = both.chunk(2)      # full precision: bfloat16 gave NaN gradients on the RTX 3050 Ti
            loss = F.mse_loss(out, sp.z(ht)) + W_ID * F.mse_loss(same, zs) + W_COS * (1 - fid(sp.raw(out), ht)).mean()
            opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(net.parameters(), 1.0, error_if_nonfinite=True); opt.step()
            if step % EVAL_EVERY == 0:
                net.eval()
                with torch.no_grad(): v = float(torch.stack([fid(apply_g(net, sp, Xv[:, s], t), Xv[:, t]).mean() for s, t in val]).mean())
                assert np.isfinite(v), "non-finite validation score"
                if v > best[0]: best = (v, {k: p.detach().clone() for k, p in net.state_dict().items()}, {"lr": lr, "step": step})
                if v > local + 1e-5: local, stale = v, 0
                else: stale += 1
                if stale >= PATIENCE: break
    net.load_state_dict(best[1]); return net.eval(), {"val_fid": best[0], **best[2]}


def apply_g(net, sp, h, t):
    return sp.raw(net(sp.z(h), sp.c[t].expand(len(h), -1)))


def fit_all(Xt, Xv, scanners, seed, paired):
    sp = Space(Xt, scanners); P = pairs(scanners); info = {}
    val = lambda m: float(torch.stack([fid(m(Xv[:, s], s, t), Xv[:, t]).mean() for s, t in P]).mean())
    maps = {"identity": lambda h, s, t: h, "mean_shift": lambda h, s, t: h - sp.mean[s] + sp.mean[t],
            "adain": lambda h, s, t: (h - sp.mean[s]) / sp.std[s] * sp.std[t] + sp.mean[t]}
    # conditional affine: residual ridge on [z, c_s, c_t]
    # Descriptors are scaled up so that the penalty acts on the feature part, not on the few scanner columns.
    feat = lambda h, s, t: torch.cat([sp.z(h), 30 * sp.c[s].expand(len(h), -1), 30 * sp.c[t].expand(len(h), -1)], -1)
    A = torch.cat([feat(Xt[:, s], s, t).cpu() for s, t in P]); B = torch.cat([(sp.z(Xt[:, t]) - sp.z(Xt[:, s])).cpu() for s, t in P])
    cand = []
    for lam in LAMBDAS:
        r = ridge(A, B, lam * len(P), Xt.device); cand.append((lam, lambda h, s, t, r=r: sp.raw(sp.z(h) + r(feat(h, s, t)))))
    lam, maps["cond_affine"] = pick(cand, val); info["cond_affine_lambda"] = lam
    if paired:
        table = {}
        for s, t in P:
            c = [(lam, ridge(sp.z(Xt[:, s]), sp.z(Xt[:, t]) - sp.z(Xt[:, s]), lam)) for lam in LAMBDAS]
            table[s, t] = pick(c, lambda r: float(fid(sp.raw(sp.z(Xv[:, s]) + r(sp.z(Xv[:, s]))), Xv[:, t]).mean()))[1]
        maps["paired_affine"] = lambda h, s, t: sp.raw(sp.z(h) + table[s, t](sp.z(h)))
    net, info["G"] = fit_generator(sp, Xt, Xv, scanners, seed)
    maps["G"] = lambda h, s, t: apply_g(net, sp, h, t)
    return maps, sp, info


# ---------------------------------------------------------------- metrics
def auc(score, y):
    r = torch.argsort(torch.argsort(score)).double() + 1; p = y.sum(); n = len(y) - p
    return float((r[y].sum() - p * (p + 1) / 2) / (p * n))


def probe_auc(a, b, slides):
    """Logistic regression separating mapped (a) from real (b) features, two-fold by slide."""
    names = np.unique(slides); out = []
    for half in (names[::2], names[1::2]):
        tr = torch.tensor(~np.isin(slides, half), device=a.device); te = ~tr
        X = torch.cat([a[tr], b[tr]]); y = torch.cat([torch.ones(int(tr.sum())), torch.zeros(int(tr.sum()))]).to(a.device)
        m, s = X.mean(0), X.std(0) + 1e-6; X = (X - m) / s; w = torch.zeros(X.shape[1] + 1, device=a.device, requires_grad=True)
        opt = torch.optim.LBFGS([w], max_iter=60, line_search_fn="strong_wolfe")
        def closure():
            opt.zero_grad(); l = F.binary_cross_entropy_with_logits(X @ w[:-1] + w[-1], y) + 0.01 * (w[:-1] ** 2).sum(); l.backward(); return l
        opt.step(closure)
        with torch.no_grad():
            T = (torch.cat([a[te], b[te]]) - m) / s; lab = torch.cat([torch.ones(int(te.sum())), torch.zeros(int(te.sum()))]).bool().to(a.device)
            out.append(auc(T @ w[:-1], lab))
    return float(np.mean(out))


def scanner_accuracy(X, slides, folds):
    """How well a linear model names the scanner of a tile from an unseen slide (chance = 1 / scanners)."""
    hits = []
    for k in range(FOLDS):
        tr = torch.tensor(folds != k, device=X.device); S = X.shape[1]; eye = torch.eye(S, device=X.device)
        A = X[tr].reshape(-1, X.shape[-1]); m, s = A.mean(0), A.std(0) + 1e-6
        r = ridge((A - m) / s, eye.repeat(int(tr.sum()), 1), 1e3)
        T = (X[~tr].reshape(-1, X.shape[-1]) - m) / s; hits.append((r(T).argmax(1) == torch.arange(S, device=X.device).repeat(int((~tr).sum()))).float().mean())
    return float(torch.stack(hits).mean())


def evaluate(maps, sp, X, slides, P):
    rows = []
    for s, t in P:
        for name, m in maps.items():
            with torch.no_grad(): out = m(X[:, s], s, t); tgt = X[:, t]
            f, c = fid(out, tgt).cpu().numpy(), fid(out - sp.mu, tgt - sp.mu).cpu().numpy()
            top = ((F.normalize(out, dim=-1) @ F.normalize(tgt, dim=-1).T).argmax(1).cpu().numpy() == np.arange(len(out))).astype(float)
            p = probe_auc(out, tgt, slides)
            for sl in np.unique(slides):
                q = slides == sl; rows.append({"s": s, "t": t, "method": name, "slide": str(sl), "fid": float(f[q].mean()),
                                               "cfid": float(c[q].mean()), "top1": float(top[q].mean()), "probe": p})
    return rows


def load(path):
    d = np.load(path, allow_pickle=False); X = d["X"]; n = len(X)
    return X.reshape(n * 4, 5, -1), np.repeat(d["slide"], 4), [str(s) for s in d["scanners"]]


def run(path: Path, out: Path, folds: int, held: list[int] | None) -> None:
    X, slides, scanners = load(path); names = np.unique(slides); rng = np.random.default_rng(SEED)
    assign = dict(zip(rng.permutation(names), np.arange(len(names)) % FOLDS)); fold = np.array([assign[s] for s in slides])
    X = torch.tensor(X, device="cuda"); S = len(scanners); rows, infos, t0 = [], [], time.time()
    acc = scanner_accuracy(X, slides, fold)
    for k in range(folds):
        test, rest = fold == k, names[[assign[n] != k for n in names]]
        inner = np.random.default_rng([SEED, k]).permutation(rest)[: round(len(rest) / 5)]; val = np.isin(slides, inner); tr = ~test & ~val
        assert not set(slides[test]) & set(slides[tr | val]) and not set(slides[tr]) & set(slides[val])
        Xt, Xv, Xs = (X[torch.tensor(q, device="cuda")] for q in (tr, val, test))
        for u in ([None] + list(range(S)) if held is None else held):
            use = [s for s in range(S) if s != u]
            maps, sp, info = fit_all(Xt, Xv, use, SEED + k, paired=u is None)
            P = pairs(use) if u is None else [(u, t) for t in use] + [(s, u) for s in use]
            new = evaluate(maps, sp, Xs, slides[test], P)
            for r in new: r.update(fold=k, held=-1 if u is None else u)
            rows += new; infos.append({"fold": k, "held": -1 if u is None else u, **info})
            print(f"fold {k} held-out {'none' if u is None else scanners[u]}: " + "  ".join(f"{m} {np.mean([r['fid'] for r in new if r['method'] == m]):.4f}" for m in maps)
                  + f"  | {info['G']} | {time.time() - t0:.0f} s", flush=True)
    out.write_text(json.dumps({"scanners": scanners, "scanner_accuracy": acc, "slides": len(names), "tiles": len(X), "rows": rows, "fits": infos}))


# ---------------------------------------------------------------- report
def report(raw: Path, out: Path) -> None:
    d = json.loads(raw.read_text()); names = d["scanners"]; R = d["rows"]; slides = sorted({r["slide"] for r in R})
    boot = np.random.default_rng(SEED).integers(0, len(slides), (2000, len(slides)))
    def per_slide(metric, method, keep):
        """slides-long vector; every scanner pair weighs the same inside a slide"""
        acc = {s: [] for s in slides}
        for r in R:
            if r["method"] == method and keep(r): acc[r["slide"]].append(r[metric])
        return np.array([np.mean(acc[s]) for s in slides])
    def ci(v): return [float(v.mean()), *map(float, np.percentile(v[boot].mean(1), [2.5, 97.5]))]
    settings = {"seen": lambda r: r["held"] < 0, "heldout": lambda r: r["held"] >= 0,
                "heldout_as_source": lambda r: r["held"] >= 0 and r["s"] == r["held"], "heldout_as_target": lambda r: r["held"] >= 0 and r["t"] == r["held"]}
    for i, n in enumerate(names): settings[f"heldout_{n}"] = lambda r, i=i: r["held"] == i
    res = {"scanners": names, "slides": len(slides), "scanner_accuracy": d["scanner_accuracy"], "settings": {}}
    for key, keep in settings.items():
        if not any(keep(r) for r in R): continue
        ms = [m for m in METHODS if any(r["method"] == m and keep(r) for r in R)]; F_ = {m: per_slide("fid", m, keep) for m in ms}; base = F_["identity"]; tab = {}
        for m in ms:
            gain = (F_[m][boot].mean(1) - base[boot].mean(1)) / (1 - base[boot].mean(1))
            tab[m] = {"fid": ci(F_[m]), "gain": [float((F_[m].mean() - base.mean()) / (1 - base.mean())), *map(float, np.percentile(gain, [2.5, 97.5]))],
                      "cfid": ci(per_slide("cfid", m, keep)), "top1": ci(per_slide("top1", m, keep)), "probe": float(np.mean([r["probe"] for r in R if r["method"] == m and keep(r)]))}
        affine = max((m for m in ms if m not in ("identity", "G")), key=lambda m: F_[m].mean())
        res["settings"][key] = {"methods": tab, "best_affine": affine, "G_minus_best_affine": ci(F_["G"] - F_[affine]),
                                "G_minus_each": {m: ci(F_["G"] - F_[m]) for m in ms if m != "G"}}
    p = res["settings"]["heldout"]["G_minus_best_affine"]; res["decision"] = "GO" if p[1] > 0 else "NO-GO"
    out.write_text(json.dumps(res, indent=1))
    for key, s in res["settings"].items():
        print(f"\n[{key}] best affine: {s['best_affine']}; G - best affine = {s['G_minus_best_affine'][0]:+.4f} [{s['G_minus_best_affine'][1]:+.4f}, {s['G_minus_best_affine'][2]:+.4f}]")
        for m, v in s["methods"].items():
            print(f"  {m:14s} Fid {v['fid'][0]:.4f} [{v['fid'][1]:.4f}, {v['fid'][2]:.4f}]  Gain {v['gain'][0]:+.3f}  centred {v['cfid'][0]:.3f}  top-1 {v['top1'][0]:.3f}  probe AUC {v['probe']:.3f}")
    print(f"\nscanner named correctly from Phikon-v2 features: {res['scanner_accuracy']:.3f} (chance {1 / len(names):.2f})\nDECISION: {res['decision']}")


def main() -> None:
    base = wsi_paths.repo_root() / "data/dg/scorpion"; ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=("extract", "run", "report"))
    ap.add_argument("--zip", type=Path, default=base / "zip/SCORPION_dataset.zip"); ap.add_argument("--features", type=Path, default=base / "phikon_v2.npz")
    ap.add_argument("--raw", type=Path, default=base / "e1_raw.json"); ap.add_argument("--out", type=Path, default=HERE / "e1_results.json")
    ap.add_argument("--tile", type=int, default=224, choices=tuple(TILES)); ap.add_argument("--batch", type=int, default=16); ap.add_argument("--folds", type=int, default=FOLDS); ap.add_argument("--held", type=int, nargs="*")
    a = ap.parse_args()
    if a.cmd == "extract": extract(a.zip, a.features, a.batch, a.tile)
    elif a.cmd == "run": run(a.features, a.raw, a.folds, a.held)
    else: report(a.raw, a.out)


if __name__ == "__main__": main()
