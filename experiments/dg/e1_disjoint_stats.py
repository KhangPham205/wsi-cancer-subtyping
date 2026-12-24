"""Exploratory, added after the E1 result: do mean shift and AdaIN need the same tissue on both scanners?

In SCORPION every scanner sees the same slides, so "unpaired" statistics still describe the same tissue. Here the statistics of the
held-out scanner come from one half of the training slides and those of the other scanner from the other half (20 random halvings).
CPU only. The generator is not refitted: its stored scores used the statistics of all training slides, which favours the generator.
"""
import json
from pathlib import Path

import numpy as np

from wsi_ai.runtime import paths

HERE, B = Path(__file__).resolve().parent, paths.repo_root() / "data/dg/scorpion"
d = np.load(B / "phikon_v2.npz"); X = d["X"].reshape(-1, 5, 1024).astype("f8"); sl = np.repeat(d["slide"], 4); names = np.unique(sl)
assign = dict(zip(np.random.default_rng(42).permutation(names), np.arange(len(names)) % 5)); fold = np.array([assign[s] for s in sl])
cos = lambda a, b: (a * b).sum(-1) / np.linalg.norm(a, axis=-1) / np.linalg.norm(b, axis=-1)
raw = json.loads((B / "e1_raw.json").read_text())["rows"]
g = {s: np.mean([r["fid"] for r in raw if r["held"] >= 0 and r["method"] == "G" and r["slide"] == s]) for s in names}
acc = {m: {s: [] for s in names} for m in ("mean_shift", "adain")}
for k in range(5):
    test = fold == k; rest = names[[assign[n] != k for n in names]]
    inner = np.random.default_rng([42, k]).permutation(rest)[: round(len(rest) / 5)]; train = np.setdiff1d(rest, inner)
    for rep in range(20):
        half = np.random.default_rng([7, k, rep]).permutation(train); a, b = np.isin(sl, half[: len(half) // 2]), np.isin(sl, half[len(half) // 2:])
        for s in range(5):
            for t in range(5):
                if s == t: continue
                ms, ss, mt, st = X[a, s].mean(0), X[a, s].std(0) + 1e-6, X[b, t].mean(0), X[b, t].std(0) + 1e-6
                for m, out in (("mean_shift", X[test, s] - ms + mt), ("adain", (X[test, s] - ms) / ss * st + mt)):
                    f = cos(out, X[test, t])
                    for q in np.unique(sl[test]): acc[m][q].append(f[sl[test] == q].mean())
boot = np.random.default_rng(42).integers(0, len(names), (2000, len(names))); G = np.array([g[s] for s in names]); res = {}
for m in acc:
    v = np.array([np.mean(acc[m][s]) for s in names]); ci = lambda x: [float(x.mean()), *map(float, np.percentile(x[boot].mean(1), [2.5, 97.5]))]
    res[m] = {"fid": ci(v), "G_minus": ci(G - v)}; print(m, res[m])
(HERE / "e1_disjoint_stats.json").write_text(json.dumps(res, indent=1))
