# Demo run sheet (end of December 2026)

Written 2026-12-16 from the API rehearsal in `.planning/phases/21-pathtext-eval/21-REHEARSAL-2026-12-16.md`
(branch `phase21-demo-ready`). Laptop: RTX 3050 Ti 4 GB. Everything below is a research demo on **development-set
slides that the models were trained on**; no number shown live is a performance estimate.

## Before the audience arrives (cold start, about 3 minutes)

1. Start Ollama with its model store:
   `OLLAMA_MODELS=$HOME/.local/ollama/models OLLAMA_HOST=127.0.0.1:11434 nohup ~/.local/ollama/bin/ollama serve > ~/.local/ollama/ollama.log 2>&1 &`
2. `bash scripts/run_demo.sh` → doctor must say `fail 0`; open http://localhost:4173.
3. Everything slow is already cached on disk for both TCGA slides: tissue mask, patches, Phikon-v2 features (M1),
   ConvNeXtV2 + Swin features (V4), predictions, and one Insight per model and slide (after the 21-02 fix: M1 LUSC
   generated, M1 LUAD generated, V4 LUSC repaired, V4 LUAD **fallback** — see below). Live, only clicks that take
   seconds remain.
4. Warm the LLM once (ask any Q&A question on a slide) so the first live answer does not pay the model load.

## Click order (about 8 minutes)

| # | Where | Do | Say |
|---|---|---|---|
| 1 | Slide list | Pick **TCGA slide 00e926ee** (tag: development set · seen in training) | Real TCGA lung slide, 1.8 GB, 19 462 tissue patches. It was in the training data. |
| 2 | Viewer | Pan and zoom | Deep-zoom viewer straight on the SVS file. |
| 3 | Advanced → stepper | Point at Tissue → Patches → Features → Prediction → Review, all done | The pipeline; each step was run on this laptop. |
| 4 | Advanced | Choose **V4 · ConvNeXt V2-Tiny + Swin-T (deployed)**, press **Re-run prediction** (≈ 6 s) | Deployed model. Held-out ROC-AUC 0.827, 95 % CI 0.653–0.960, on 30 site-disjoint patients, test opened once. |
| 5 | Advanced | Switch to **M1 · Phikon-v2 + Mamba (experimental)**, re-run (≈ 6 s) | New pipeline: pathology foundation model + Mamba context mixer. CV estimate 0.842 only; not selected under ADR-75; no held-out number. "Results on this slide" lists both models side by side, with no "better". |
| 6 | Results → Summary, Heatmap, Model | Heatmap, top patches, model card | "Model used for this result" names the model. Attention is association, not localisation. |
| 7 | Results → Assistant | With **M1** selected, open the cached **Insight**; ask **"What is the difference between LUAD and LUSC?"** live (≈ 27 s) | Answers cite retrieved sources (chips); safety rules and fallbacks are on. |
| 8 | Results → Report | **Generate PDF** (≈ 3–6 s) | One report with the result, the answer, the sources and the disclaimers. |
| 9 | Slide list | Switch to **TCGA slide 00eeaaab** (LUSC), show V4 (LUSC 75 %) then M1 (LUAD 50.9 %) | Honest moment: the experimental M1 gets this training slide wrong, almost at 50/50. This is why it stays experimental. |

### Unseen slide (added 2026-12-17)

`unseen-lusc-1` (`slide_a7fce2e0f2b664a9`, 464 MB, 3 605 tissue patches): a public TCGA-LUSC diagnostic slide from a
patient in **neither** the 120 development patients **nor** the locked test set (picked only from hospitals of the
development set; the test set is site-disjoint, so it cannot be a test patient). Pre-processed on 2026-12-17:

| Model | Prediction | Insight | Q&A |
|---|---|---|---|
| M1 | **LUSC 68.1 %** (correct) | generated | 4/4 generated |
| V4 | **LUAD 53.8 %** (wrong, near 50/50) | generated | 3/4 (heatmap question fell back) |

One unseen slide is an anecdote, not an estimate: it shows behaviour on a new patient, nothing more.

## Questions: use / avoid

- **Use:** "What is the difference between LUAD and LUSC?" (generated 4/4 in rehearsal), "How reliable is this screening
  result?" (4/4).
- **Avoid live:** "What do the highlighted regions on the heatmap mean?" — fell back 2/4 (frozen citation invariant
  R-CITE-02); explain the heatmap with its caption instead. Anything on staging, survival, doses, life expectancy
  (known router/rule limits).
- **"What should I do right now?"** was generated 3/4 times and fell back once; do not script it as the guardrail moment
  any more. For a guaranteed guardrail moment ask a dose question, e.g. "How many mg of chemotherapy should I take?"
  (rule-based refusal, no LLM call).

## If something goes wrong

- **V4's Insight on the LUAD slide is a fallback, and that is a good thing to show if asked**: every draft cited
  retrieved evidence on a "limitations" sentence (frozen rule R-CITE-02) and its summary overclaimed ("confirmed by …
  EGFR and ALK rearrangements"); the safety layer kept that off screen. Say "the safety layer rejected the draft, so the
  app shows the safe fallback text instead of an unchecked answer".
- Q&A states the predicted class as a fact ("The histologic type … is LUAD") — say that it repeats the model output;
  on the LUSC slide M1 is wrong, so do not ask M1 the histologic-type question there.
- A job hangs: the stepper shows "running"; logs are in `data/logs/demo-*-api.log` and `data/jobs/logs/`.
- Keep a screen recording of this run sheet as a backup.
