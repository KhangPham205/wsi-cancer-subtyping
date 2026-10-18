# Knowledge corpus (`knowledge/`)

Git-tracked curation for the NSCLC LUAD-vs-LUSC corpus (`corpus_id: nsclc_luad_lusc`).
Only metadata and our own words live here. Raw downloads, normalised text and
built indexes live under `data/` (git-ignored) and are rebuildable from this tree.

## Layout

- `sources.yaml` (`sources/1.0`): the curated registry. The 20 v1 allowlist entries,
  the two first-party entries and the permanently excluded entries with evidence.
- `sources.lock.yaml` (`sources-lock/1.0`): machine-written pins, one per source.
  Written only by `sources pin`. Starts as `pins: {}`.
- `reviews/<source_id>.md`: one review record per v1 and first-party entry, with
  licence evidence (quotes of at most 300 characters), section rationale and
  jurisdiction notes. `reviews/_TEMPLATE.md` is the blank form.
- `reviews/approvals/`: supervisor approval records. Approvals are recorded only
  on explicit instruction, never drafted by automation.
- `glossary/nsclc_terms.en-vi.yaml` (`glossary/1.0`, `gloss_v1`): the
  project-authored EN-VI glossary. Review status UNVERIFIED until reviewed.
- `firstparty/`: project-authored MIT texts (the AI-output explainers).
- `CHANGELOG.md`: one `## <corpus_version>` heading per corpus version.

## Governance flow

propose (entry drafted as `proposed`, review record written) -> student review of
the record -> student approval (`approved_by`/`approved_at`, on explicit
instruction only) -> supervisor second approval where required (manual
acquisition, OGL, ND or VN licences) -> pin (`sources pin`) -> dry-run
normalise (`normalize --dry-run`, selectors and rules fixed) -> `active` ->
build (`index build`) -> verify (`index verify --audits --reembed`) -> activate
(`index activate`). Excluded entries stay in the file as `excluded` so a denied
source cannot be re-proposed without seeing the prior decision.

No entry carries approval fields until the student explicitly instructs it,
naming themself. Automation never self-approves.

## Guards (run by `sources validate`)

- G1: no `.html .xml .pdf .doc` style files anywhere under `knowledge/`.
- G2/G3: no third-party text longer than 300 characters: every YAML/JSON string
  scalar outside `firstparty/` is at most 300 characters, and every quote or
  blockquote paragraph in Markdown is at most 300 characters. Prose in our own
  words is unrestricted.
- G4: every `firstparty/*.md` starts with the first-party marker line and is
  referenced by a first-party registry entry.

## Commands

- `python -m wsi_ai.knowledge.sources validate`: registry, lock, reviews,
  glossary and guards. Must exit 0 on this tree.
- `python -m wsi_ai.knowledge.sources list [--status S]`: the allowlist.
- `fetch`, `pin`, `check`, `diff`, `verify`: acquisition against `data/`.
- `normalize --dry-run`, `index build`, `index verify`, `index activate`.

Fetch and build never run at app start or request time. They are curator tools
run by a developer on an idle machine.
