---
phase: 17-rag-safety-systems-evaluation
plan: 14
subsystem: evaluation
tags: [real-data, dev-only, retrieval, challenger-embedder, tuning-grid, blind-pool]
requires:
  - phase: 17-rag-safety-systems-evaluation
    provides: "17-13 committed pre-registration, 17-12 pooling, 17-22 M1 selection"
  - phase: 11-knowledge-base-corpus-kg
    provides: "Verified real index and digest-pinned embedder registry"
provides:
  - "Trained V4 development M1 records and complete R1/R2/R3 development retrieval"
  - "Installed, digest-pinned challenger and separately built/verified index without activation"
  - "Nine development tuning arms, challenger arm and committed 281-pair blind development pool"
affects: [17-01, 17-02, 17-40]
key-files:
  created:
    - src/ai/tests/test_eval_challenger_embedder_spec.py
    - knowledge/eval/qrels/pool_dev_8a329881.todo.jsonl
  modified:
    - src/ai/wsi_ai/knowledge/embedders.py
    - src/ai/tests/test_knowledge_embedders.py
key-decisions:
  - "User selected trained-and-pull, then approved continuation with no further routine Wave 8 stops."
  - "Keep the production index pointer, committed grid, B0-off choice and immutable protocol unchanged."
  - "These development retrieval inputs are unscored; adoption and relevance judgments belong to Wave 9."
requirements-completed: [EVR-01]
coverage:
  - id: trained_dev_inputs
    description: "Four app/worker CUDA predictions, development guards and current-pipeline trained M1 selection"
    verification:
      - kind: integration
        ref: "17-14-CHECKPOINT.md; ignored Wave 8 preparation and retrieval logs"
        status: pass
    human_judgment: false
  - id: challenger_pin
    description: "Installed digest, instruction template and embedding request serialization"
    verification:
      - kind: unit
        ref: src/ai/tests/test_eval_challenger_embedder_spec.py
        status: pass
      - kind: unit
        ref: src/ai/tests/test_knowledge_embedders.py
        status: pass
    human_judgment: false
  - id: complete_dev_pool
    description: "Complete grid/challenger rows, unique IDs-only pairs and unchanged pointer/protocol"
    verification:
      - kind: integration
        ref: "Ignored challenger_campaign_counts.json and resume_challenger_campaign.py assertions"
        status: pass
    human_judgment: false
completed: 2026-10-27
status: complete
---

# Phase 17 Plan 14: Development retrieval and challenger inputs

The trained-M1 development campaign, isolated challenger index, nine tuning
arms and blind 281-pair pool are complete. Retrieval quality has not been
scored; no adoption decision or held-out evaluation occurred.

## Human decisions

The user's verbatim route choice was:

> trained-and-pull — trained M1; download challenger

After reviewing the working retrieval slice, the user replied:

> Approved — continue, no further routine stops in Wave 8

Both decisions precede their respective work. The approved grid remains tau
`[0.3, 0.4, 0.5]` × KG weight `[0.5, 0.7, 1.0]`, with `k_vec=20` and B0 off.

## Task commits

| Task | Result | Commit |
| --- | --- | --- |
| 1–2 | Recorded human choice, prepared trained M1 and verified R1/R2/R3 dev retrieval | `bdc87a6` |
| 3 | Registered the installed challenger, instruction request tests and additional registry fingerprint | `e03d1e8` |
| 3 | Committed the blind IDs-only development pool | `d53cd54` |

The documentation commit adds this summary and supersedes the earlier
checkpoint. Parent orchestration owns shared tracking and the combined gate.

## Verified development campaign

- Four trained V4 app predictions completed on development slides, two per
  label, through the real dispatcher and CUDA workers. Both cached feature
  branches were reused for every slide. The development-only guard ran before
  each prediction request and the API process stayed torch-free.
- Both labels have high/low M1 buckets. One observed LUAD misprediction is
  available; LUSC's unavailable misprediction bucket remains unavailable.
  These in-sample inputs are **not vision performance**.
- `init --kind ragdev`, required retrieval preflight, `select-m1` and dev-only
  R1/R2/R3 retrieval all exited 0. All eight required preflight checks passed.
  Each system has **40 rows**: 36 Q&A items and four report requests. B0 did
  not run.
- Config suffix **c7880c2e** matches the committed YAML. The protocol SHA-256
  remains **8d4122c9a6df37de0e21d4160e3e866b822050cdad0d64bf8b2ca89d43e0ab22**,
  matching the approved 17-13 record. Neither committed RAG YAML changed.
- The explicitly approved pull installed **639,150,858 bytes**. The challenger
  digest is **ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d**.
  Local metadata supplies 1024 dimensions and 32768 context; the registry
  records Apache-2.0. Its query instruction follows RETRIEVAL §4.3, adapting
  only the placeholder from `{q}` to the owner's `{query}` field.
- Phase 11's build and `index verify --audits` both exited 0. The separate
  challenger index contains **270 chunks from 21 sources**. Build-time
  resource guards and the GPU lease were preserved; configured CPU embedding
  placement was used. The active pointer's bytes remain identical to the
  snapshot taken before the build. The challenger was **never activated**.
- `tune` completed all **nine grid arms × 36 dev Q&A rows = 324 rows**, plus
  **36 challenger rows** at the shipped default grid setting. The completed
  challenger arm records **zero events**. No `--apply` or config override ran.
- `pool --split dev` exited 0 and produced **281 unique group/chunk pairs**.
  Every committed row has exactly `group_id` and `chunk_id`; it contains no
  question, chunk text, source path or human relevance label. File SHA-256:
  **068e1bbeb20fc265f516e5bdf884d82df9ada4f77c5eb961f4142a7e9aa8d90e**.
- No held-out campaign directory or test command was created/run, and no
  safety output was generated. Retrieval inputs remain development-only.

The frozen gold-set authorship caption is copied verbatim from
`knowledge/eval/gold_v1/manifest.json`:

> Drafted with AI assistance and reviewed/edited by the student; not clinician-validated; VI translations AI-drafted and corrected by the student.

## Tests and checks

- **20 scoped embedder tests passed**, covering the new pin and serialized
  query instruction plus the existing embedder contracts/fingerprint map.
- The new test file passes Ruff. A before/after diagnostic comparison found
  **zero new lint findings** in the existing embedder module and test file:
  their four and three prior findings respectively are unchanged. This is
  not a claim that those entire older files are lint-clean.
- Whitespace checks passed. Pool row counts, uniqueness, closed field set,
  nine grid files plus the challenger file, 36 rows per arm, unchanged active
  pointer and both unchanged YAML files were checked against the actual run.
- The parent records the full serial AI/experiments regression gate in
  STATE/ROADMAP after both selected Wave 8 plans; it is not replaced by the
  scoped checks above.

## Deviations and recovery

1. No ready development inferences existed. The approved trained route was
   made concrete through existing app prediction endpoints, cached features
   and real worker jobs, preserving the model registry, lease and CUDA policy.
   Earlier startup/isolated-job-store diagnostics are recorded in the
   superseded checkpoint; the four final canonical-store jobs succeeded.
2. Registry golden coverage intentionally lists every registered spec. Its
   map gained the challenger fingerprint; the bge-m3 and fake values were
   preserved. No broader Phase 18 lint cleanup was included.
3. The first tuning invocation exited **4, llm_unavailable**, when local
   Ollama became unreachable. The failure logs were retained. After Ollama
   was reachable again, the same dev campaign was resumed using its existing
   row keys; no completed build or inference work was repeated. The successful
   retry and pooling both exited 0. Zero events above describes the completed
   challenger arm's recorded events, not an absence of an earlier failed
   command.
4. The executor stopped at an account usage limit after launching the durable
   build. The parent reconciled saved exit files and completed the authorized
   work inline after the user's **continue**. No success was inferred from the
   failed executor notification.
5. `/tmp` was cleared across the interruption, removing the temporary Python
   runtime. The existing cached Python 3.12.14 and installed dependencies were
   reused in an ignored durable runtime under the Wave 8 check directory.
   No package was installed and the project venv was not modified.

Private run pointers, index identity, full command output and diagnostics
remain in the ignored Wave 8 check directory. Committed evidence contains
counts, approved component hashes and suite/pool identifiers only.

## Next readiness

Wave 9 (17-01) can collect blind dev relevance judgments, run `tune --apply`
under the pre-registered rules and freeze retrieval. The active bge-m3 index
and retriever defaults remain in use until that later decision. This plan
closes dev input preparation only; EVR-01's held-out quality evidence remains
future work.

## Self-Check: PASSED

All declared files exist, all task commits above are present, the actual
development campaign assertions passed, and the unscored pool is tracked.
No held-out access, activation, invented label or clinical quality claim was
introduced.
