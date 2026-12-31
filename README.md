# WSI Cancer Subtyping

Đồ án nghiên cứu phân loại ung thư phổi không tế bào nhỏ từ ảnh mô bệnh học
toàn tiêu bản (**Whole-Slide Image — WSI**), với hai phân nhóm: **LUAD**
(ung thư biểu mô tuyến) và **LUSC** (ung thư biểu mô tế bào vảy).
Phiên bản v1.0 "ClinicGraphRAG-WSI" kết hợp **Multiple Instance Learning (MIL)** trên ảnh WSI với
nhánh **GraphRAG + LLM** cho phần giải thích có trích dẫn tài liệu y khoa, báo cáo PDF và đánh giá.
Hệ thống **hỗ trợ sàng lọc cho học thuật và nghiên cứu, không phải công cụ chẩn đoán**, và chưa
được thẩm định cho sử dụng lâm sàng.

## What this is

A research and course project (SE374) that reads whole-slide images of non-small cell lung cancer
(**LUAD** adenocarcinoma, **LUSC** squamous cell carcinoma), shows a slide-level prediction with an
attention heatmap and the most attended patches, and adds a knowledge-grounded assistant (an insight,
follow-up Q&A and a PDF report) built on a curated corpus, a knowledge graph and a local LLM.
It re-implements the ClinicGraphRAG idea of the reference paper (see "Reference paper" below) on WSI data.

**This is screening support for research and teaching. It is not a diagnostic tool, it does not diagnose,
and it has not been clinically validated.** The heatmap is the model's attention, an association and not
a localisation of tumour; model confidence is not severity or stage; the assistant never gives treatment or
dosage advice. Every Vietnamese string is an UNVERIFIED draft until a medical translator signs it off.

## v1.0 status

Levels are the ones reached, taken from the owning phase evidence in [`docs/TODO.md`](docs/TODO.md)
(section "v1.0 status", one row per requirement group); nothing is rounded up. The legend is the next section.

| Capability | Levels reached | Notes |
|------------|----------------|-------|
| Slide viewer (DeepZoom tiles, level-0 coordinates) | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 1; tile latency was measured on synthetic tiles, behaviour of very large real slides under sustained load is unverified |
| Tissue detection, ROI selection, patch extraction | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 2; no tissue-detection accuracy claim (no annotated ground truth) |
| Frozen image encoders (ResNet-50, ConvNeXt V2-T, Swin-T) and feature caches for the 150-slide cohort | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phases 3 and 8; ImageNet encoders, none is a pathology foundation model |
| MIL classifiers: ABMIL baseline V0 and dual-path V1-V5 (V4 is the model of the v1.0 release, by pre-registration) | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED, TRAINED-ON-REAL | Phases 7 and 9; cross-validation values are model-selection estimates on the 120-slide development set |
| Held-out vision evaluation | TRAINED-ON-REAL | Phase 16; the site-disjoint test (30 patients, 5 institutions) was accessed once; V4 ROC-AUC 0.8267 (95 % CI 0.6533-0.9600), descriptive only, it cannot rank the variants |
| Attention heatmap, top-k patch gallery, Screening tab (EN and VI) | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 10; real-slide checks are alignment and plumbing, not model performance; the tile-latency criterion XAI-03 is NOT met (deferred) |
| Knowledge base, corpus and knowledge graph (21 active sources, KG v1, real index) | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 11; English-only corpus in v1; the VI wording is student-reviewed, not clinician-validated |
| GraphRAG retrieval | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 12; mechanics verified on the real index; the gold set is AI-assisted and "not clinician-validated" |
| Grounded generation and safety engine (local Qwen2.5-7B, EN and VI) | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 13; REAL-VERIFIED only for the English live-generation mechanics; the safety rules are tested on fixtures; one demo question ends in the safety fallback |
| Assistant service, AI Insight, follow-up Q&A and PDF report | IMPLEMENTED, SYNTHETIC-TESTED | Phases 14 and 15; the live checks of the service requirements stay open; the 18-27 demo rehearsal exercised the real app (mechanics only) |
| Vietnamese medical review of UI and report texts | BLOCKED | UI-05: no native medical reviewer; all Vietnamese strings stay UNVERIFIED |
| RAG, safety and systems evaluation | IMPLEMENTED | Phase 17, development split only; relevance and safety labels are AI/script-made, not human; held-out campaigns deferred; EVR-01..EVR-06 stay open |
| Release freeze, packaging and demo rehearsal | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 18; frozen tree in `experiments/configs/release_v1.yaml` (ADR-72); the demo rehearsal record is mechanics only |
| Documentation and test record (DOC-01..DOC-04) | IMPLEMENTED | Phase 18 final levels: DOC-01 I (R not reached: the scripted reproduction and the profiling were deferred on 2026-10-28, and the optional fresh-venv bootstrap was skipped by the user), DOC-02 I, DOC-03 I (the Vietnamese report passes its checker; the user's review U-9 is pending), DOC-04 I,S (every gating suite 0 failed and 0 errors in `docs/test-counts.json`; the two split-pin tests pass through the recomputed proof of ADR-73; the final `--check` is 18-38, see `docs/TODO.md`) |

The documentation requirements reached their final v1 levels in plan 18-32 and none is rounded up: DOC-01 is at I (setup scripted with the
bootstrap script and the doctor; R is not claimed), DOC-02 and DOC-03 are at I, and DOC-04 is at I,S because every gating suite
shows 0 failed and 0 errors in the record (the counts are in `docs/test-counts.json`; the two split-pin tests that failed earlier now pass through
the recomputed proof of ADR-73; the ruff gate stays non-gating and the final `--check` is plan 18-38; the evidence pointers are in
[`docs/TODO.md`](docs/TODO.md) and in Appendix B of the report). The clean-venv install from the constraints file has not been proven on a
clean machine (the optional fresh-venv bootstrap was skipped), and the scripted clean-checkout reproduction is deferred. UI-05 stays
BLOCKED (no native Vietnamese medical reviewer).

## After v1.0

The table above describes the frozen v1.0 release (October 2026). Since then (Phases 19 to 24, December 2026):

| Change | Levels reached | Notes |
|--------|----------------|-------|
| Pathology encoder Phikon-v2 and context models (TransMIL, Bi-Mamba) | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED, TRAINED-ON-REAL | Phases 19 and 20; [report](docs/phase19-20-report.md); Bi-Mamba (M1) can be chosen in the app, marked experimental |
| **P1, gated ABMIL on Phikon-v2, is the app's default model** | REAL-VERIFIED, TRAINED-ON-REAL | Phase 24; ROC-AUC 0.984 (95 % CI 0.960-1.000) on 80 test slides from 2 institutions, from one training run and possibly optimistic, because Phikon-v2 was pre-trained on TCGA; 0.930 (0.874-0.975) on 93 development slides with patches cut by the app; [evidence and limits](docs/phase24-abmil-p1.md) |
| Web app: slide library, an address for every screen, one-click analysis | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 22; the step-by-step controls are in the Advanced tab |
| Slide upload and delete, optional sign-in, HTTPS and Docker | IMPLEMENTED, SYNTHETIC-TESTED, REAL-VERIFIED | Phase 23; [`deploy/README.md`](deploy/README.md); the all-in-Docker setup with a GPU has not been run |

V4 stays selectable. Open items are in [`docs/TODO.md`](docs/TODO.md) ("Phases 22-24").

## Honesty levels

| Level | Meaning |
|-------|---------|
| **IMPLEMENTED** | The code exists and its unit tests pass; nothing is claimed about real data |
| **SYNTHETIC-TESTED** | Exercised end to end on synthetic fixtures only; it verifies software behaviour, never performance |
| **REAL-VERIFIED** | Run against real data or real hardware (a real slide, the real index, a local LLM); it verifies mechanics, not clinical quality |
| **TRAINED-ON-REAL** | Trained or evaluated on the real labelled cohort; a number is reported with its interval and its protocol |
| **BLOCKED** | Cannot be established until something outside the code happens (a reviewer, a human label set, an approval) |

## Quick start

Linux with Python 3.12, Node 18 or newer, libopenslide, an NVIDIA GPU and a local Ollama (details and the
other platforms: [`docs/DEV_GUIDE.md`](docs/DEV_GUIDE.md)). From the repository root:

```bash
bash scripts/bootstrap.sh --python <path to python3.12> --with-frontend   # venv, editable installs under the constraints file, npm ci
src/backend/.venv/bin/python src/backend/scripts/doctor.py --scope runtime # checks the runtime; the launcher refuses to start unless it exits 0
bash scripts/run_demo.sh                                                   # API on 127.0.0.1:8000, UI on 127.0.0.1:4173
```

The scripts install packages only. Data, encoder weights, the two Ollama models, the knowledge index and the registered
model are user actions, listed with their checks in [`docs/DEV_GUIDE.md`](docs/DEV_GUIDE.md) section 14; nothing is
downloaded automatically. Open **http://127.0.0.1:4173**; the API documentation is at **http://127.0.0.1:8000/docs**.
Flow: open a slide from the library, or upload one, press **Analyze slide**, then read
the Results tab (summary, heatmap, assistant, report, model details). If a model is missing the app says so instead of predicting.

### Start the app with sign-in and HTTPS

The quick start above opens a local page without sign-in. The version with accounts and HTTPS (setup B in
[`deploy/README.md`](deploy/README.md)) needs its accounts and its Docker image created once; that file explains how. After that,
and again after every reboot, start its three parts from the repository root.

**Normal commands.** Ollama and the API each keep their terminal busy, so use one terminal for each:

```bash
# Terminal 1: the language model
OLLAMA_HOST=127.0.0.1:11434 ollama serve
# On the demo laptop, where Ollama is installed in ~/.local/ollama, use this line instead:
OLLAMA_MODELS=~/.local/ollama/models OLLAMA_HOST=127.0.0.1:11434 ~/.local/ollama/bin/ollama serve

# Terminal 2: the API on 127.0.0.1:8000, with sign-in on (add WSI_DATA=<folder> in front if the data is not in data/)
deploy/host-api.sh serve

# Terminal 3: the web page over HTTPS
systemctl --user start docker-desktop      # skip if Docker Desktop is already open
docker compose -f deploy/compose.host-api.yaml up -d
```

Open **https://localhost** and sign in. To stop, press Ctrl+C in terminals 1 and 2, then run
`docker compose -f deploy/compose.host-api.yaml stop`.

**Short command.** `wsi-demo` does all of this in the background, from any folder:

```bash
wsi-demo start     # start everything and wait until it responds
wsi-demo status    # show what is running
wsi-demo stop      # stop it; Docker Desktop stays open
```

`wsi-demo` is a personal script in `~/.local/bin` on the demo laptop and is not part of this repository; on any other computer use
the normal commands. Its logs are in `~/.local/state/wsi-demo/`. The demo script is [`docs/demo-run-sheet.md`](docs/demo-run-sheet.md).

## Documentation

- [Developer Guide](docs/DEV_GUIDE.md): setup, configuration, testing, benchmarks, troubleshooting
- [Architecture](docs/ARCHITECTURE.md) and [Decisions (ADRs)](docs/DECISIONS.md)
- [Experiments and training runbook](experiments/README.md)
- [Roadmap](docs/PLAN.md), [status and open items](docs/TODO.md) and the milestone plan in [`.planning/ROADMAP.md`](.planning/ROADMAP.md)
- Reports: [baseline MIL](docs/phase7-report.md), [dual-path features](docs/phase8-report.md),
  [knowledge base](docs/phase11-report.md) and [corpus](docs/corpus/corpus_report_2026.10.0.md),
  [held-out vision evaluation](docs/vision-heldout-report.md), [Phase 17 dev summary](docs/phase17-dev-summary.md)
- The final project report is [`docs/v1-report.md`](docs/v1-report.md) (Vietnamese; complete, with every number traced to its source by `experiments/check_report_sources.py`; the user's review U-9 is pending)
- Agent entry point: [`AGENTS.md`](AGENTS.md)

## Acknowledgements & data

Cohort sử dụng dữ liệu **TCGA-LUAD** và **TCGA-LUSC** qua NCI Genomic Data Commons (GDC).
Quy trình thu thập và kiểm tra chất lượng: [TCGA-NSCLC runbook](docs/dataset-tcga-nsclc.md).

> The results shown here are in whole or part based upon data generated by the TCGA Research Network: https://www.cancer.gov/tcga.

> Grossman RL et al., N Engl J Med 2016;375:1109–1112, doi:10.1056/NEJMp1607591.

> Slides: TCGA-LUAD and TCGA-LUSC diagnostic slides, NCI Genomic Data Commons, Data Release 46.0 (dbGaP phs000178).

These texts live in one place, `wsi_ai.datasets.tcga_nsclc`
(`TCGA_ACKNOWLEDGEMENT`, `GDC_CITATION`, `attribution_text`), and
`src/ai/tests/test_datasets_docs.py` fails if this README or the runbook drifts
from them. How to acquire, check and maintain the cohort:
[`docs/dataset-tcga-nsclc.md`](docs/dataset-tcga-nsclc.md).

### Reference paper

The project re-implements the ideas of Melon et al., *ClinicGraphRAG knowledge graph and LLM retrieval-augmented
generation for reliable clinical decision support summaries*, Discover Artificial Intelligence 2026, 6:833,
doi:10.1007/s44163-026-01492-w, licensed CC BY-NC-ND 4.0. A verbatim copy of the paper is tracked as
[`docs/s44163-026-01492-w.pdf`](docs/s44163-026-01492-w.pdf): that licence allows verbatim, non-commercial
redistribution with attribution, which is why the copy stays in the repository (decision U-4, 2026-10-29). The copy
is unmodified and is not part of the MIT-licensed code; for any other use, follow the licence of the paper.

## Licences

Source code: [MIT](LICENSE). Data, weights and models keep the licence of their source.
**Non-commercial notice:** the ConvNeXt V2-T weights are CC-BY-NC-4.0, and the restriction propagates to every checkpoint
trained on that encoder's features, so those checkpoints and anything derived from them are for non-commercial research
and course use only. Several corpus sources are also non-commercial (CC-BY-NC-4.0, CC-BY-NC-ND-4.0).

| Component | Licence |
|-----------|---------|
| Project code | MIT |
| ResNet-50 weights (torchvision) | BSD-3-Clause |
| ConvNeXt V2-T weights (Meta, via timm) | **CC-BY-NC-4.0, non-commercial use only** |
| Swin-T weights (Microsoft, via timm) | MIT |
| Qwen2.5-7B-Instruct (local LLM through Ollama) | Apache-2.0 |
| bge-m3 (embedding model) | MIT |
| Noto Sans fonts (vendored for the PDF report) | OFL-1.1 |
| WeasyPrint (PDF renderer, `wsi-ai[report]` extra) | BSD-3-Clause |
| `axe-core` and `@axe-core/playwright` (dev-only accessibility tests) | MPL-2.0 |
| Evaluation only: mDeBERTa NLI scorer | MIT |
| Evaluation only: Selene-1-Mini judge | licence ambiguous (model card Apache-2.0, base Llama 3.1); used for evaluation only |
| Reference paper copy | CC BY-NC-ND 4.0 |

### Model weights

Model weights are never committed to this repository; they are installed
explicitly with `python -m wsi_ai.features.weights` (see
[`docs/DEV_GUIDE.md`](docs/DEV_GUIDE.md)) and are never downloaded
automatically. The four registered image encoders carry these licences:

| Encoder id | Weights | Licence |
|------------|---------|---------|
| `resnet50_trunc_imagenet` | ResNet-50 (torchvision) | BSD-3-Clause |
| `convnextv2_tiny_in22k_imagenet` | ConvNeXt V2-T (Meta, via timm) | **CC-BY-NC-4.0, non-commercial use only** |
| `swin_tiny_in22k_imagenet` | Swin-T (Microsoft, via timm) | MIT |
| `phikon_v2` | Phikon-v2 ViT-L/16 (Owkin, via transformers; not used by the v1.0 release; the encoder of the default model P1 since Phase 24) | **Owkin Non-Commercial Licence for Phikon-v2, non-commercial use only** |

The ConvNeXt V2-T weights are installed only with `--accept-license cc-by-nc-4.0`
(or `weights accept`), which records the acceptance bound to the file digest.
The ResNet-50 baseline path does not carry the non-commercial restriction; every
dual-path model that uses ConvNeXt V2-T does. The Phikon-v2 weights (and their pinned `config.json`)
are installed only with `--accept-license owkin-phikon-v2-nc`; every checkpoint trained on Phikon-v2
features inherits the non-commercial restriction. Phikon-v2 was pre-trained on TCGA slides, so the
TCGA-NSCLC cohort is likely part of its pre-training data (recorded in the Phase 19 encoder decision draft under `.planning/`).

### Knowledge corpus

The retrieval corpus is the registry in [`knowledge/sources.yaml`](knowledge/sources.yaml); each source keeps its own
licence and attribution record. In v1 the active sources are:

- **National Cancer Institute** material (PDQ, staging, biomarker and glossary pages): free of copyright, credited to
  the National Cancer Institute; translations carry the notice that NCI does not endorse the translation.
- **CDC** lung cancer pages: public domain, credited "Source: CDC"; their use does not imply endorsement by CDC, ATSDR, HHS
  or the United States Government.
- **NHS** pages: Open Government Licence v3.0 ("Contains public sector information licensed under the Open Government
  Licence v3.0"), used for grounding only.
- Open-access articles under **CC-BY-4.0**, **CC-BY-NC-4.0** and **CC-BY-NC-ND-4.0**, adapted or translated only where the
  licence allows it, with the change noted; and two first-party **MIT** explainer texts of this project.

### Report and test-tool licences

The AI Screening Support Report (Phase 15) embeds the Noto Sans families
(OFL-1.1, vendored under `src/ai/wsi_ai/reporting/fonts/` with `OFL.txt`) and
renders through WeasyPrint 70 (BSD-3-Clause, installed via the `wsi-ai[report]`
extra with user approval). The accessibility gates use `axe-core` plus
`@axe-core/playwright` 4.13.0 (MPL-2.0, dev-only test dependencies).
