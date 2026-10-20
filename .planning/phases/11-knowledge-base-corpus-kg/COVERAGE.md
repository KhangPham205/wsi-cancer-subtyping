# API Coverage — Phase 11 external services (NCBI E-utilities, NCI Glossary API, Europe PMC, NCI EVS, Ollama, public source sites)

> Full coverage by default. Opt-outs are explicit, reasoned decisions.

| capability | decision | reason |
|---|---|---|
| ncbi-eutilities.efetch-pmc-jats | INTEGRATE | |
| ncbi-eutilities.esearch | OPT-OUT | explicitly out of scope — sources are a curated allowlist with known PMCIDs; no search-based discovery (D-16) |
| ncbi-eutilities.esummary | OPT-OUT | not needed — metadata comes from the curated registry and the JATS article itself |
| ncbi-eutilities.elink | OPT-OUT | not needed — related-article discovery is outside the allowlist governance |
| ncbi-eutilities.api-key-and-tool-identification | INTEGRATE | |
| nci-glossary.terms-search | INTEGRATE | |
| nci-glossary.term-by-id | INTEGRATE | |
| nci-glossary.autosuggest | OPT-OUT | not needed — the term list is curated in sources.yaml (CORPUS §3.2) |
| nci-glossary.expand | OPT-OUT | not needed — no browsing of the dictionary |
| nci-glossary.audio-media-other-languages | OPT-OUT | explicitly out of scope — only definition.text is kept (D-18); media is not corpus text |
| europe-pmc.search-pubtype-and-comment-corrections | INTEGRATE | |
| europe-pmc.full-text-and-annotations | OPT-OUT | not needed — full text comes from PMC efetch; Europe PMC is used only for retraction/correction status (D-20) |
| nci-evs.concept-minimal-by-code | INTEGRATE | |
| nci-evs.terminology-metadata-version | INTEGRATE | |
| nci-evs.search-and-hierarchy | OPT-OUT | not needed — codes are verified one by one at curation, no ontology traversal (D-33) |
| ollama.api-tags | INTEGRATE | |
| ollama.api-embed | INTEGRATE | |
| ollama.unload-via-gpu-lease | INTEGRATE | |
| ollama.api-pull | OPT-OUT | explicitly out of scope — models are never pulled by code; the operator pulls bge-m3:567m by hand and the digest is verified (ADR-30, D-34) |
| ollama.api-chat-generate | OPT-OUT | explicitly out of scope — generation belongs to Phase 13; the embedder allowlist forbids these paths |
| ollama.api-show-ps-version | OPT-OUT | not needed — /api/tags provides model and digest; Phase 5 owns /api/ps use in the lease |
| source-sites.http-get-conditional | INTEGRATE | |
| source-sites.robots-sitemaps-crawling | OPT-OUT | explicitly out of scope — only registry URLs are fetched, never crawled |
