# Feasibility spikes (Phase 4)

Measurement scripts that answer "does this runtime / toolchain work on this
machine?" before later phases commit to it. They are **not product code**:
nothing under `src/` imports anything here. Results are small JSON files in
`experiments/benchmarks/` (envelope `spike-result/1.0`), consumed by ADR drafts.

## Files

| Path | Purpose |
|------|---------|
| `spikelib.py` | Torch-free shared helpers: envelope, sanitizer, path confinement, resource sampling |
| `requirements-spikes.txt` | Pins of the spike-only packages (`timm`, `qdrant-client`, `weasyprint`) |
| `constraints-spikes.txt` | Pins of the installed CUDA / numpy / pydantic stack, so pip cannot replace it |
| `ollamalib.py`, `spike_*.py`, `build_estimates_ledger.py`, `fixtures/` | Added by plans 04-03 and 04-04 |

Results (all on this machine; runtime measurements, not product evaluation):

| Script | Result JSON | Verdict |
|--------|-------------|---------|
| `spike_llm_runtime.py` (SPK-01) | `experiments/benchmarks/llm_runtime.json` | `fallback` (swap criterion only); ADR-29 accepted with D2 kept |
| `spike_embedder_runtime.py` (SPK-02) | `experiments/benchmarks/embedder_runtime.json` | `go` |
| `spike_qdrant_memory.py` (SPK-02) | `experiments/benchmarks/qdrant_memory.json` | `go` |
| `spike_timm_encoders.py` (SPK-03) | `experiments/benchmarks/timm_encoders.json` | `go` (fp16 for both encoders) |
| `spike_gdc_download.py` (SPK-04) | `experiments/benchmarks/gdc_download.json` | `direct_api` |
| `spike_weasyprint_vi.py` (SPK-05) | `experiments/benchmarks/weasyprint_vi.json` | `go` |
| `build_estimates_ledger.py` | `experiments/benchmarks/estimates_ledger.json` | 19 entries (11 measured, 3 derived, 2 analytic, 3 deferred) |

## Run rule

Always use the shared venv interpreter, from **any** working directory:

```bash
src/backend/.venv/bin/python experiments/spikes/<script>.py ...
```

* `--out` must resolve inside `experiments/benchmarks/` and end in `.json`.
* Local-only artifacts (selections holding GDC UUIDs, downloads, rendered PDFs,
  temp manifests) go under `data/spikes/<name>/` or an absolute `WSI_*`
  directory (`WSI_DATA_DIR`, `WSI_PROCESSED_DIR`, `WSI_ENCODER_WEIGHTS_DIR`).
* A relative CLI path resolves against the repository root, never the CWD. A
  relative `WSI_*` value is refused (exit code 2), because the backend would
  resolve it against its own working directory.
* The resolved absolute path is printed to stdout for the operator; it is never
  written into committed JSON.

## Script convention

Every script exposes `main(argv=None)` and keeps `argparse` inside the
`if __name__ == "__main__":` guard (RESEARCH Pitfall 3), so tests can import it
without side effects. A script puts its own directory (and `experiments/` when
it needs `prepare_features`) on `sys.path` from `Path(__file__)`. Path errors
raise `spikelib.SpikePathError` and are converted to exit code 2.

## Measurement hygiene (D-20)

Measurement sessions are serialized, in this order: SPK-01 (LLM) -> SPK-02
(embedder) -> unload everything -> SPK-03 (encoders) -> SPK-04 / SPK-05 (CPU and
network; never overlapping the GPU timing).

* No test suite, build, `pip` run or download during a measurement window.
* Preflight: a GPU spike refuses to run when non-Ollama GPU use exceeds
  1024 MiB or when MemAvailable is below 3.5 GiB; it warns below 4.5 GiB.
* A failure is recorded as `honesty_level: "BLOCKED"` with a reason, never as a
  fabricated number.

## Synthetic fixtures (D-21)

Prompt and embedding inputs are synthetic, student-written fixtures
(`"synthetic": true`). The numbers are runtime measurements only and the JSON
says so (`"content": "synthetic fixture; runtime measurement only"`). Derived
numbers carry `"derived": true` plus the formula.

## Committed JSON policy (D-04, R-43)

Committed `experiments/benchmarks/*.json` holds measurements only. It must not
contain a filesystem path, a TCGA barcode, a GDC UUID, a slide file name, a URL,
the host name or the user name. `spikelib.sanitize` enforces this at write time
and `experiments/tests/test_benchmark_json_hygiene.py` rescans every file.

R-43 additionally forbids the opaque `slide_` / `ext_` / `feat_` / `inf_` /
`job_` IDs in committed JSON: refer to CMU-1 by the role label `cmu1`, and to
the GDC slides by `A_j2k`, `B_jpeg40x`, `C_20x`. The role -> UUID map stays in
the git-ignored `data/spikes/gdc/selection.json`.

## Honesty levels

`REAL-VERIFIED` (measured on this machine) or `BLOCKED` (with a
`blocked_reason`). With mixed results each item carries its own level and the
envelope carries the weakest.

## Approvals the user must give (never assumed by an executor)

Outcome of each approval is in brackets (all dates 2026-10-11; details in
`.planning/phases/04-feasibility-spikes-repo-hygiene/04-03-SUMMARY.md`,
`04-04-SUMMARY.md` and `docs/phase4-report.md`).

1. **Installs:** dry-run `requirements-spikes.txt` with `constraints-spikes.txt`,
   review that torch, torchvision, numpy and pydantic do not change, then install.
   [approved 2026-10-11; 28 additive packages, pinned stack unchanged]
2. **Ollama pulls** (about 5.9 GB): `qwen2.5:7b-instruct-q4_K_M` and `bge-m3:567m`.
   [pulled by the user 2026-10-11; no fallback tag was pulled]
3. **Encoder weights licence:** the user types `--accept-license cc-by-nc-4.0`
   (non-commercial confirmation).
   [on the user's explicit request ("you fetch for me") the orchestrator ran the
   fetch with the flag on 2026-10-11, recorded as the user's acceptance for
   strictly non-commercial course use]
4. **TCGA downloads** (about 1-2 GB): slides A and B, plus the optional 20x slide C.
   [roles A and B approved, no slide C, `--min-slide-mib 100`; 2026-10-11]
5. **Measurement windows:** closing GPU/RAM-heavy apps and allowing the spike to
   unload models already loaded in Ollama.
6. **Q-I** (`OLLAMA_KV_CACHE_TYPE=q8_0`, needs sudo): default no.
7. Nothing blocks the repository-hygiene work (HYG-01..03).
8. **ADR drafts 28-31:** accepted or amended by the user at phase verification.
   [2026-10-11: ADR-28, 30 and 31 accepted as written; ADR-29 accepted with an
   amendment that keeps D2 (`q4_K_M`) and records the swap failure as an open
   risk to re-measure before Phase 13]

## Never-rules

* Spikes never call Ollama's `/api/pull`; the user pulls models.
* The executor never supplies `--accept-license` for the user.
  (Phase 4 exception, recorded: on 2026-10-11 the user asked the orchestrator to
  fetch the weights for them, and the orchestrator ran the fetch with the flag.
  Treat that as the user's acceptance; do not repeat it without a new request.)

## Operator rule for TCGA spike slides

While the two TCGA spike slides exist under `data/raw/tcga_nsclc/`, do not run the
backend or the UI manually against `data/raw` (the slide list would show their
display names). Playwright uses its own temporary data directory. Phase 6 D-49
redaction closes this.
