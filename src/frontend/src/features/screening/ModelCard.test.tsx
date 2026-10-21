import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { en, formatDateTime, I18nProvider, LANG_STORAGE_KEY, vi as viCatalogue } from "../../i18n";
import type { Lang } from "../../i18n";
import { findForbidden } from "../../test/safetyTerms";
import { HELD_OUT_BANNED_PATTERNS } from "./heldOut";
import { ModelCard } from "./ModelCard";
import type { ModelCardProps } from "./ModelCard";
import { ApiError } from "../../services/api";
import type { HeldOutAttentionChecks, HeldOutMetricEntry, HeldOutTestView, ModelCardView } from "../../services/api";
import { evaluatedCardView, ncEncoderCardView, safetyTextsFor, v0CardView } from "./fixtures";

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

function renderCard(props: Partial<ModelCardProps> = {}, lang: Lang = "en") {
  window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  const all: ModelCardProps = {
    card: v0CardView(),
    status: "ok",
    errorDetail: null,
    texts: safetyTextsFor(lang),
    ...props,
  };
  return render(
    <I18nProvider>
      <ModelCard {...all} />
    </I18nProvider>,
  );
}

/** The rendered text with the nested label_source subtree removed (research F4: GDC field names stay outside the scan). */
function textWithoutLabelSource(container: HTMLElement): string {
  const clone = container.cloneNode(true) as HTMLElement;
  clone.querySelectorAll('[data-testid="modelcard-label-source"]').forEach((node) => node.remove());
  return clone.textContent ?? "";
}

describe("ModelCard tracer", () => {
  it("held-out not yet evaluated: the card text verbatim in the emphasised row with a neutral badge", () => {
    renderCard();

    const row = screen.getByTestId("modelcard-held-out");
    expect(row).toHaveTextContent("Held-out test: not yet evaluated");
    expect(row).toHaveClass("modelcard__emphasis");
    expect(within(row).getByTestId("modelcard-held-out-badge")).toHaveTextContent(en["modelcard.held_out.not_evaluated"]);
    expect(screen.getByText(en["modelcard.row.held_out_test"])).toBeInTheDocument();
    // Only this row carries the emphasis class.
    expect(document.querySelectorAll(".modelcard__emphasis").length).toBeGreaterThan(0);
    expect(document.querySelectorAll(".modelcard__emphasis:not(dt):not(dd)").length).toBe(0);
  });

  it("honesty badge: TRAINED-ON-REAL is neutral, SYNTHETIC-TESTED carries the error-border class", () => {
    const { unmount } = renderCard();
    const trained = screen.getByTestId("modelcard-honesty-badge");
    expect(trained).toHaveTextContent("TRAINED-ON-REAL");
    expect(trained).toHaveClass("screening-badge--trained");
    expect(screen.getByTestId("modelcard-honesty-meaning")).toHaveTextContent(en["screening.honesty_meaning.trained"]);
    unmount();

    renderCard({ card: v0CardView({ honesty_level: "SYNTHETIC-TESTED" }) });
    const synthetic = screen.getByTestId("modelcard-honesty-badge");
    expect(synthetic).toHaveTextContent("SYNTHETIC-TESTED");
    expect(synthetic).toHaveClass("screening-badge--synthetic");
    expect(screen.getByTestId("modelcard-honesty-meaning")).toHaveTextContent(en["screening.honesty_meaning.synthetic"]);
  });

  it("sha prefix only: 12 characters shown and no 64-hex string anywhere in the DOM", () => {
    const { container, unmount } = renderCard();
    const prefix = screen.getByTestId("modelcard-sha-prefix");
    expect(prefix.textContent).toHaveLength(12);
    expect(container.textContent).not.toMatch(/[0-9a-f]{64}/i);
    unmount();

    // Even if a full digest slipped into the projection, only its 12-character prefix and no 64-hex run may render.
    const full = "0123456789abcdef".repeat(4);
    const leaky = v0CardView({
      weights_sha256_prefix: full,
      protocol: { digest: full, name: "v3" },
      provenance: { git_commit: null, git_dirty: false, cv_run_id: full, refit_run_id: null, task_config_sha256: full },
    });
    const second = renderCard({ card: leaky });
    expect(screen.getByTestId("modelcard-sha-prefix").textContent).toBe(full.slice(0, 12));
    expect(second.container.textContent).not.toMatch(/[0-9a-f]{64}/i);
  });

  it("NC licence badge: shown for a CC-BY-NC encoder, absent for BSD and MIT", () => {
    const { unmount } = renderCard({ card: ncEncoderCardView() });
    const badges = screen.getAllByTestId("modelcard-license-nc");
    expect(badges).toHaveLength(1);
    expect(badges[0]).toHaveTextContent("Non-commercial licence: CC-BY-NC-4.0");
    unmount();

    renderCard();
    expect(screen.queryByTestId("modelcard-license-nc")).toBeNull();
  });

  it("ImageNet encoders show the backend encoder_note_imagenet safety text", () => {
    const texts = safetyTextsFor("en");
    renderCard({ texts });
    expect(screen.getByTestId("modelcard-encoder-note")).toHaveTextContent(texts.texts.encoder_note_imagenet);
  });

  it("card scope statement appears only inside modelcard-card-statement", () => {
    const { container } = renderCard();
    const statement = "CARD-ONLY scope statement: H&E diagnostic slides of one cohort.";
    const block = screen.getByTestId("modelcard-card-statement");
    expect(block).toHaveTextContent(statement);
    expect(within(block).getByText(en["modelcard.card_statement"])).toBeInTheDocument();
    expect(container.textContent?.split(statement).length).toBe(2);
    expect(block.className).not.toContain("screening-scope");
  });

  it("null renders n/a and never 0; the patient dict renders per-class counts with formatInteger", () => {
    renderCard({
      card: v0CardView({
        training_data: {
          dataset: "TCGA-NSCLC",
          source: "GDC",
          gdc_data_release: null,
          label_source: null,
          n_patients: { LUAD: 1234, LUSC: 60 },
          n_slides: null,
          n_institutions: null,
        },
      }),
    });
    expect(screen.getByTestId("modelcard-row-slides")).toHaveTextContent(en["modelcard.na"]);
    expect(screen.getByTestId("modelcard-row-slides").textContent).not.toMatch(/\b0\b/);
    expect(screen.getByTestId("modelcard-row-institutions")).toHaveTextContent(en["modelcard.na"]);
    expect(screen.getByTestId("modelcard-row-patients")).toHaveTextContent("LUAD 1,234 · LUSC 60");
  });

  it("CV ROC-AUC shows mean, 95% CI and the card's label verbatim", () => {
    renderCard();
    const cv = screen.getByTestId("modelcard-row-cv");
    expect(cv).toHaveTextContent("0.739 (95% CI 0.624–0.855) · model-selection estimate");
    expect(within(cv).getByTestId("modelcard-cv-label")).toHaveAttribute("lang", "en");
  });

  it("calibration caveats render verbatim with lang=en when present and are absent when missing", () => {
    const { unmount } = renderCard({
      card: v0CardView({
        calibration: {
          method: "temperature",
          temperature: 1.3,
          qualification: "QUALIFICATION sentence.",
          note: "NOTE sentence.",
          transfer_note: "TRANSFER sentence.",
        },
      }),
    });
    expect(screen.getByTestId("modelcard-row-calibration")).toHaveTextContent("temperature-calibrated (T = 1.3)");
    for (const [id, text] of [
      ["modelcard-calibration-qualification", "QUALIFICATION sentence."],
      ["modelcard-calibration-note", "NOTE sentence."],
      ["modelcard-calibration-transfer-note", "TRANSFER sentence."],
    ] as const) {
      const node = screen.getByTestId(id);
      expect(node).toHaveTextContent(text);
      expect(node).toHaveAttribute("lang", "en");
    }
    unmount();

    renderCard();
    expect(screen.getByTestId("modelcard-calibration-qualification")).toBeInTheDocument();
    expect(screen.queryByTestId("modelcard-calibration-note")).toBeNull();
    expect(screen.queryByTestId("modelcard-calibration-transfer-note")).toBeNull();
  });

  it("label_source sits in a nested collapsed details with lang=en", () => {
    renderCard();
    const nested = screen.getByTestId("modelcard-label-source");
    expect(nested.tagName).toBe("DETAILS");
    expect(nested).toHaveAttribute("lang", "en");
    expect(nested).not.toHaveAttribute("open");
    expect(nested).toHaveTextContent("Project-level diagnosis label of the cohort");
    expect(screen.getByTestId("modelcard")).not.toHaveAttribute("open");
  });

  it("limitations render the card strings, or n/a when the card has none", () => {
    const { unmount } = renderCard({ card: v0CardView({ limitations: ["Single cohort.", "Small sample."] }) });
    const list = screen.getByTestId("modelcard-limitations");
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
    expect(list).toHaveAttribute("lang", "en");
    unmount();

    renderCard({ card: v0CardView({ limitations: [] }) });
    expect(screen.queryByTestId("modelcard-limitations")).toBeNull();
    expect(screen.getByTestId("modelcard-row-limitations")).toHaveTextContent(en["modelcard.na"]);
  });

  it.each<Lang>(["en", "vi"])("rendered card passes the forbidden-term rule in %s", (lang) => {
    const { container } = renderCard({ card: ncEncoderCardView() }, lang);
    const text = textWithoutLabelSource(container);
    expect(text.length).toBeGreaterThan(100);
    expect(findForbidden(text, lang, { dataTerms: true })).toEqual([]);
  });

  it("uses the Vietnamese catalogue for its own labels when the language is VI", () => {
    renderCard({}, "vi");
    expect(screen.getByText(viCatalogue["modelcard.title"])).toBeInTheDocument();
    expect(screen.getByTestId("modelcard-held-out-badge")).toHaveTextContent(viCatalogue["modelcard.held_out.not_evaluated"]);
  });
});

describe("ModelCard states", () => {
  it("missing card box: card_missing in .analysis-unavailable and an UNKNOWN badge, no card body", () => {
    renderCard({ card: null, status: "missing", errorDetail: new ApiError("none", "model_card_not_found", 404) });

    const box = screen.getByTestId("modelcard-missing");
    expect(box).toHaveTextContent(en["screening.card_missing"]);
    expect(box).toHaveClass("analysis-unavailable");
    const badge = screen.getByTestId("modelcard-honesty-badge");
    expect(badge).toHaveTextContent(en["screening.honesty_unknown"]);
    expect(badge).toHaveClass("screening-badge--unknown");
    expect(screen.queryByTestId("modelcard-held-out")).toBeNull();
    expect(screen.queryByTestId("modelcard-label-source")).toBeNull();
  });

  it("a missing status never lends a synthetic or trained badge to a leftover card", () => {
    renderCard({ card: v0CardView(), status: "missing" });
    expect(screen.getByTestId("modelcard-honesty-badge")).toHaveTextContent(en["screening.honesty_unknown"]);
    expect(screen.queryByTestId("modelcard-held-out")).toBeNull();
  });

  it("invalid card messages: three mono lines with lang=en in an error-bordered box and an UNKNOWN badge", () => {
    renderCard({
      card: null,
      status: "invalid",
      errorDetail: new ApiError("a | b | c | d", "model_card_invalid", 409),
    });

    const box = screen.getByTestId("modelcard-invalid");
    expect(box).toHaveClass("modelcard__invalid");
    expect(box).toHaveClass("analysis-unavailable");
    expect(box).toHaveTextContent(en["screening.card_invalid"]);
    const lines = screen.getAllByTestId("modelcard-invalid-message");
    expect(lines.map((line) => line.textContent)).toEqual(["a", "b", "c"]);
    for (const line of lines) {
      expect(line).toHaveAttribute("lang", "en");
      expect(line).toHaveClass("modelcard__mono");
    }
    expect(screen.getByTestId("modelcard-honesty-badge")).toHaveTextContent(en["screening.honesty_unknown"]);
  });

  it("invalid card also accepts newline-separated messages and tolerates an error without detail", () => {
    const { unmount } = renderCard({
      card: null,
      status: "invalid",
      errorDetail: new ApiError("one\n\ntwo", "model_card_invalid", 409),
    });
    expect(screen.getAllByTestId("modelcard-invalid-message").map((line) => line.textContent)).toEqual(["one", "two"]);
    unmount();

    renderCard({ card: null, status: "invalid", errorDetail: null });
    expect(screen.queryAllByTestId("modelcard-invalid-message")).toHaveLength(0);
    expect(screen.getByTestId("modelcard-invalid")).toHaveTextContent(en["screening.card_invalid"]);
  });

  it("loading: a status line, the UNKNOWN badge and no card body", () => {
    renderCard({ card: null, status: "loading" });
    expect(screen.getByTestId("modelcard-loading")).toHaveTextContent(en["modelcard.loading"]);
    expect(screen.getByTestId("modelcard-honesty-badge")).toHaveTextContent(en["screening.honesty_unknown"]);
    expect(screen.queryByTestId("modelcard-held-out")).toBeNull();
  });

  it("evaluated metrics render generically: two rows, entries without ci95 skipped, evaluated badge", () => {
    renderCard({ card: evaluatedCardView() });

    const table = screen.getByTestId("modelcard-metrics-table");
    const rows = within(table).getAllByTestId("modelcard-metric-row");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("roc_auc");
    expect(rows[0]).toHaveTextContent("0.812");
    expect(rows[0]).toHaveTextContent("0.703–0.900");
    expect(rows[1]).toHaveTextContent("balanced_accuracy");
    expect(rows[1]).toHaveTextContent("0.745");
    expect(rows[1]).toHaveTextContent("0.600–0.850");
    expect(table).not.toHaveTextContent("sensitivity");
    expect(within(table).getByText(en["modelcard.ci95"])).toBeInTheDocument();
    expect(screen.getByTestId("modelcard-held-out-badge")).toHaveTextContent(en["modelcard.held_out.evaluated"]);
    expect(screen.getByTestId("modelcard-held-out-note")).toHaveTextContent("x");
  });

  it("metrics table numbers use the VI decimal comma", () => {
    renderCard({ card: evaluatedCardView() }, "vi");
    expect(within(screen.getByTestId("modelcard-metrics-table")).getAllByTestId("modelcard-metric-row")[0]).toHaveTextContent(
      "0,812",
    );
  });

  it("zero-one-many: the metrics table renders only when an evaluated entry carries a ci95", () => {
    const { unmount } = renderCard();
    expect(screen.queryByTestId("modelcard-metrics-table")).toBeNull();
    unmount();

    const none = evaluatedCardView();
    renderCard({
      card: {
        ...none,
        metrics: {
          cv: null,
          held_out_test: {
            status: "evaluated",
            text: "Held-out test: evaluated",
            test_access_count: 1,
            roc_auc: { value: 0.8 },
            weird: { value: Number.NaN, ci95: [0.1, 0.2] },
            bad_ci: { value: 0.8, ci95: [0.1, null] },
          },
        },
      },
    });
    expect(screen.queryByTestId("modelcard-metrics-table")).toBeNull();
  });

  it("a mean-keyed entry with a ci95 is a metrics row too", () => {
    const view = evaluatedCardView();
    renderCard({
      card: {
        ...view,
        metrics: {
          cv: null,
          held_out_test: { status: "evaluated", text: "t", test_access_count: 1, f1: { mean: 0.5, ci95: [0.4, 0.6] } },
        },
      },
    });
    expect(screen.getAllByTestId("modelcard-metric-row")).toHaveLength(1);
    expect(screen.getByTestId("modelcard-metric-row")).toHaveTextContent("0.500");
  });

  it("partial card: null sections render n/a and the card text blocks stay absent", () => {
    renderCard({
      card: v0CardView({
        architecture: null,
        cv_estimate: null,
        calibration: null,
        protocol: null,
        provenance: null,
        training_data: null,
        metrics: null,
        weights_sha256_prefix: null,
        task: null,
        encoders: [],
        limitations: [],
      }),
    });
    for (const id of [
      "modelcard-row-architecture",
      "modelcard-row-cv",
      "modelcard-row-calibration",
      "modelcard-row-protocol",
      "modelcard-row-provenance",
      "modelcard-row-encoders",
      "modelcard-row-patients",
      "modelcard-row-slides",
      "modelcard-held-out",
      "modelcard-sha-prefix-row",
    ]) {
      expect(screen.getByTestId(id)).toHaveTextContent(en["modelcard.na"]);
    }
    expect(screen.queryByTestId("modelcard-card-statement")).toBeNull();
    expect(screen.queryByTestId("modelcard-held-out-badge")).toBeNull();
  });
});

// ---- Phase 16 held-out block (16-18; illustrative numbers only, no identifier of any kind) -------------------------------------

const WEIGHTS_PREFIX = "0123456789ab";
/** The D-01 `held_out_label` output for 30 patients, 5 institutions and one access (pinned byte for byte). */
const D01_LABEL = "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 1 time(s))";
const BOOTSTRAP = "patient-cluster stratified bootstrap, B=10000, percentile";

function entry(value: number, lo: number, hi: number, ci_method = BOOTSTRAP): HeldOutMetricEntry {
  return { value, ci95: [lo, hi], ci_method };
}

/** An evaluated block as the 16-14 backend serves it (flattened entries). */
function heldOutView(overrides: Partial<HeldOutTestView> = {}): HeldOutTestView {
  return {
    status: "evaluated",
    text: "Held-out test (site-disjoint; 30 patients, 5 institutions): ROC-AUC 0.857 (95 % CI 0.712–0.951)",
    test_access_count: 1,
    label: D01_LABEL,
    rerun_count: 0,
    n_patients: 30,
    n_slides: 36,
    n_institutions: 5,
    member_weights_sha256_prefix: WEIGHTS_PREFIX,
    roc_auc: entry(0.857, 0.712, 0.951),
    balanced_accuracy: entry(0.8, 0.633, 0.933),
    accuracy: entry(0.8, 0.633, 0.933),
    accuracy_wilson: { value: 0.8, ci95: [0.627, 0.905], ci_method: "Wilson score interval" },
    macro_f1: entry(0.79, 0.61, 0.92),
    pr_auc_LUAD: entry(0.88, 0.7, 0.97),
    pr_auc_LUSC: entry(0.84, 0.65, 0.95),
    brier_before_t: entry(0.19, 0.12, 0.27),
    brier_after_t: entry(0.17, 0.1, 0.25),
    ...overrides,
  };
}

function heldOutCard(overrides: Partial<HeldOutTestView> = {}, card: Partial<ModelCardView> = {}): ModelCardView {
  return v0CardView({ metrics: { cv: null, held_out_test: heldOutView(overrides) }, ...card });
}

describe("ModelCard held-out block", () => {
  it("renders the held-out metrics table labelled held-out estimate", () => {
    renderCard({ card: heldOutCard() });

    const block = screen.getByTestId("modelcard-held-out-block");
    expect(within(block).getByRole("heading", { level: 3 })).toHaveTextContent(en["modelcard.held_out.title"]);

    const table = within(block).getByTestId("modelcard-metrics-table");
    expect(within(table).getByTestId("modelcard-held-out-label")).toHaveTextContent(D01_LABEL);
    expect(table.querySelector("caption")).toBe(screen.getByTestId("modelcard-held-out-label"));

    const rows = within(table).getAllByRole("row").slice(1);
    const names = rows.map((row) => within(row).getByRole("rowheader").textContent);
    expect(names).toEqual([
      "ROC-AUC",
      "Balanced accuracy",
      "Accuracy",
      "Accuracy",
      "Macro-F1",
      "PR-AUC (LUAD)",
      "PR-AUC (LUSC)",
      "Brier score, raw softmax",
      "Brier score, temperature-scaled",
    ]);
    const first = within(rows[0]).getAllByRole("cell").map((cell) => cell.textContent);
    expect(first).toEqual(["0.857", "0.712–0.951", "Bootstrap"]);
    const wilson = within(rows[3]).getAllByRole("cell").map((cell) => cell.textContent);
    expect(wilson).toEqual(["0.800", "0.627–0.905", "Wilson"]);
    expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Metric",
      "Value",
      "95 % CI",
      "CI method",
    ]);

    const smallN = screen.getByTestId("modelcard-held-out-small-n");
    expect(smallN).toHaveTextContent("Small test set (30 patients)");
    // The block sits under the Held-out test row and before the Calibration row.
    const heldOutRow = screen.getByTestId("modelcard-held-out");
    const calibrationRow = screen.getByTestId("modelcard-row-calibration");
    expect(heldOutRow.compareDocumentPosition(block) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(block.compareDocumentPosition(calibrationRow) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // The generic Phase 10 table is replaced, not duplicated.
    expect(screen.getAllByTestId("modelcard-metrics-table")).toHaveLength(1);
  });
});

const LABEL_TWO = "held-out estimate (site-disjoint test; 30 patients, 5 institutions; test accessed 2 time(s))";

/** The calibration entries that the collapsed details hold (NLL and both ECE variants, raw and temperature-scaled). */
function calibrationEntries(): Partial<HeldOutTestView> {
  return {
    nll_before_t: entry(0.52, 0.31, 0.78),
    nll_after_t: entry(0.46, 0.27, 0.7),
    ece_em5_before_t: entry(0.11, 0.05, 0.2),
    ece_em5_after_t: entry(0.08, 0.03, 0.17),
    ece_ew10_before_t: entry(0.13, 0.06, 0.22),
    ece_ew10_after_t: entry(0.09, 0.04, 0.19),
  };
}

describe("ModelCard held-out block honesty states", () => {
  it("label equals the fixture label byte for byte in EN", () => {
    renderCard({ card: heldOutCard() });
    expect(screen.getByTestId("modelcard-held-out-label").textContent).toBe(D01_LABEL);
  });

  it("renders the real access count and never 'evaluated once' (count 1 and 2)", () => {
    const { container, unmount } = renderCard({ card: heldOutCard() });
    expect(screen.getByTestId("modelcard-held-out-access")).toHaveTextContent("test accessed 1 time(s)");
    expect(screen.getByTestId("modelcard-held-out-access")).not.toHaveClass("heldout-badge--caution");
    expect(screen.queryByText(en["modelcard.held_out.access_multiple"])).toBeNull();
    expect(container.textContent).not.toMatch(/evaluated once/i);
    unmount();

    const two = renderCard({ card: heldOutCard({ test_access_count: 2, label: LABEL_TWO }) });
    expect(screen.getByTestId("modelcard-held-out-access")).toHaveTextContent("test accessed 2 time(s)");
    expect(screen.getByTestId("modelcard-held-out-access")).toHaveClass("heldout-badge--caution");
    expect(screen.getByTestId("modelcard-held-out-label").textContent).toBe(LABEL_TWO);
    expect(screen.getByTestId("modelcard-held-out-access-multiple")).toHaveTextContent(en["modelcard.held_out.access_multiple"]);
    expect(two.container.textContent).not.toMatch(/evaluated once/i);
  });

  it("rerun badge and note render for a rerun count of 1 and are absent at 0", () => {
    const { unmount } = renderCard({ card: heldOutCard({ rerun_count: 1 }) });
    expect(screen.getByTestId("modelcard-held-out-rerun")).toHaveTextContent("recomputed 1 time(s)");
    expect(screen.getByTestId("modelcard-held-out-rerun")).toHaveClass("heldout-badge--caution");
    expect(screen.getByTestId("modelcard-held-out-rerun-note")).toHaveTextContent(en["modelcard.held_out.rerun_note"]);
    unmount();

    renderCard({ card: heldOutCard() });
    expect(screen.queryByTestId("modelcard-held-out-rerun")).toBeNull();
    expect(screen.queryByTestId("modelcard-held-out-rerun-note")).toBeNull();
  });

  it("undefined metric keeps its row with n/a and its reason (never 0, never dropped)", () => {
    const reason = "undefined: one class absent from the test set";
    renderCard({ card: heldOutCard({ macro_f1: { value: null, ci95: null, ci_method: null, reason } }) });

    const table = screen.getByTestId("modelcard-metrics-table");
    const row = within(table)
      .getAllByRole("row")
      .find((candidate) => within(candidate).queryByRole("rowheader")?.textContent === "Macro-F1");
    expect(row).toBeDefined();
    expect(within(row as HTMLElement).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["n/a", "n/a", "n/a"]);
    const reasonLine = screen.getByTestId("modelcard-held-out-reason");
    expect(reasonLine).toHaveTextContent(reason);
    expect(within(reasonLine).getByText(reason)).toHaveAttribute("lang", "en");
  });

  it("calibration details hold NLL, both ECE variants and the ECE note, collapsed", () => {
    renderCard({ card: heldOutCard(calibrationEntries()) });

    const details = screen.getByTestId("modelcard-held-out-calibration-details");
    expect(details.tagName).toBe("DETAILS");
    expect(details).not.toHaveAttribute("open");
    expect(within(details).getByText(en["modelcard.held_out.calibration_details"])).toBeInTheDocument();
    expect(details).toHaveTextContent("With 30 test patients, ECE is noisy and biased upward.");
    const names = within(details)
      .getAllByRole("rowheader")
      .map((cell) => cell.textContent);
    expect(names).toEqual([
      "NLL (negative log-likelihood), raw softmax",
      "NLL (negative log-likelihood), temperature-scaled",
      "ECE, 5 equal-mass bins, raw softmax",
      "ECE, 5 equal-mass bins, temperature-scaled",
      "ECE, 10 equal-width bins, raw softmax",
      "ECE, 10 equal-width bins, temperature-scaled",
    ]);
    expect(details).toHaveTextContent("0.520");
    expect(details).toHaveTextContent("0.310–0.780");
    // Brier stays in the main table, the NLL and ECE rows do not.
    expect(within(screen.getByTestId("modelcard-metrics-table")).queryByText(/ECE/)).toBeNull();
  });

  it("the CI-methods caption lists the card's methods verbatim and the card notes render with lang=en", () => {
    renderCard({
      card: heldOutCard({ calibration_note: "T fitted on pooled CV out-of-fold logits.", comparison_note: "Descriptive comparison only." }),
    });
    const caption = screen.getByTestId("modelcard-held-out-ci-methods");
    expect(caption).toHaveTextContent(`CI methods: ${BOOTSTRAP}; Wilson score interval`);
    expect(within(caption).getByText(`${BOOTSTRAP}; Wilson score interval`)).toHaveAttribute("lang", "en");
    const calibration = screen.getByTestId("modelcard-held-out-calibration-note");
    expect(calibration).toHaveTextContent("Calibration note: T fitted on pooled CV out-of-fold logits.");
    expect(within(calibration).getByText("T fitted on pooled CV out-of-fold logits.")).toHaveAttribute("lang", "en");
    const comparison = screen.getByTestId("modelcard-held-out-comparison-note");
    expect(comparison).toHaveTextContent("Descriptive comparison only.");
    expect(comparison).toHaveAttribute("lang", "en");
  });

  it("attention lines render with a CI, with a bare number and with a missing number, then the caveat", () => {
    renderCard({
      card: heldOutCard({
        attention_checks: {
          randomisation_median_rho: { value: 0.412, ci95: [0.301, 0.523] },
          deletion_d_q10: 0.15,
          fold_stability_median_rho: null,
          caveat: "backend caveat that the catalogue string replaces",
        },
      }),
    });

    const block = screen.getByTestId("modelcard-held-out-attention");
    expect(within(block).getByText(en["modelcard.held_out.attention_title"])).toBeInTheDocument();
    const lines = within(block).getAllByRole("listitem");
    expect(lines).toHaveLength(3);
    expect(lines[0]).toHaveTextContent("Model randomisation: median ρ = 0.412 (95 % CI of the per-slide mean: 0.301 to 0.523).");
    expect(lines[0]).toHaveTextContent("A high ρ means attention barely changes");
    expect(lines[1]).toHaveTextContent("d = 0.150 (95 % CI in the held-out report).");
    expect(lines[1]).toHaveTextContent("A positive d means removing the most-attended patches");
    expect(lines[2]).toHaveTextContent("Fold stability: median ρ = n/a between models");
    const caveat = screen.getByTestId("modelcard-held-out-attention-caveat");
    expect(caveat).toHaveTextContent(en["modelcard.held_out.attention_caveat"]);
    expect(block.textContent).not.toContain("backend caveat");
  });

  it("labels the rho intervals as the CI of the per-slide mean and keeps the deletion CI plain", () => {
    renderCard({
      card: heldOutCard({
        attention_checks: {
          randomisation_median_rho: { value: 0.412, ci95: [0.301, 0.523] },
          deletion_d_q10: { value: 0.15, ci95: [0.05, 0.25] },
          fold_stability_median_rho: { value: 0.66, ci95: [0.5, 0.78] },
        },
      }),
    });

    const lines = within(screen.getByTestId("modelcard-held-out-attention")).getAllByRole("listitem");
    expect(lines).toHaveLength(3);
    expect(lines[0]).toHaveTextContent("median ρ = 0.412 (95 % CI of the per-slide mean: 0.301 to 0.523)");
    expect(lines[2]).toHaveTextContent("median ρ = 0.660 (95 % CI of the per-slide mean: 0.500 to 0.780)");
    expect(lines[1]).toHaveTextContent("d = 0.150 (95 % CI 0.050 to 0.250)");
    expect(lines[1].textContent).not.toContain("per-slide mean");
    // No rho line brackets a bare "(95 % CI <number>": the interval is of the mean, not of the median.
    expect(lines[0].textContent).not.toMatch(/\(95 % CI [-−\d]/);
    expect(lines[2].textContent).not.toMatch(/\(95 % CI [-−\d]/);
  });

  it("VI: the rho interval label uses the VI catalogue and the decimal comma", () => {
    renderCard(
      {
        card: heldOutCard({
          attention_checks: {
            randomisation_median_rho: { value: 0.412, ci95: [0.301, 0.523] },
            deletion_d_q10: { value: 0.15, ci95: [0.05, 0.25] },
            fold_stability_median_rho: { value: 0.66, ci95: [0.5, 0.78] },
          },
        }),
      },
      "vi",
    );

    const lines = within(screen.getByTestId("modelcard-held-out-attention")).getAllByRole("listitem");
    const label = viCatalogue["modelcard.held_out.ci_of_mean"];
    const to = viCatalogue["modelcard.held_out.ci_to"];
    expect(lines[0]).toHaveTextContent(`0,412 (${label}: 0,301 ${to} 0,523)`);
    expect(lines[2]).toHaveTextContent(`0,660 (${label}: 0,500 ${to} 0,780)`);
    expect(lines[1]).toHaveTextContent(`0,150 (${viCatalogue["modelcard.held_out.col.ci"]} 0,050 ${to} 0,250)`);
    expect(lines[0].textContent).not.toMatch(/\.\d/);
  });

  describe("randomisation level and the attention_head line", () => {
    const levelChecks: HeldOutAttentionChecks = {
      randomisation_median_rho: { value: 0.12, ci95: [-0.05, 0.3] as [number, number] },
      randomisation_stage: "instance_encoder",
      randomisation_level: "encoder_and_head",
      attention_uv_median_rho: { value: -0.497, ci95: [-0.7, -0.2] },
      attention_uv_level: "attention_head",
      deletion_d_q10: { value: 0.15, ci95: [0.05, 0.25] },
      fold_stability_median_rho: { value: 0.66, ci95: [0.5, 0.78] },
    };

    it("renders four lines in order: encoder-and-head randomisation, attention-head randomisation, deletion, fold", () => {
      renderCard({ card: heldOutCard({ attention_checks: levelChecks }) });

      const block = screen.getByTestId("modelcard-held-out-attention");
      const lines = within(block).getAllByRole("listitem");
      expect(lines).toHaveLength(4);
      expect(lines[0]).toHaveTextContent("Model randomisation, instance encoder and attention head re-initialised");
      expect(lines[0]).toHaveTextContent("median ρ = 0.120 (95 % CI of the per-slide mean: -0.050 to 0.300)");
      expect(lines[1]).toHaveTextContent("Model randomisation, attention head re-initialised with the instance encoder kept");
      expect(lines[1]).toHaveTextContent("median ρ = -0.497 (95 % CI of the per-slide mean: -0.700 to -0.200)");
      expect(lines[2]).toHaveTextContent("Deletion check");
      expect(lines[3]).toHaveTextContent("Fold stability");
      expect(within(block).getAllByTestId("modelcard-held-out-attention-caveat")).toHaveLength(1);
    });

    it("the first line carries the pre-registered check, the attention-head line no flag and no threshold", () => {
      renderCard({ card: heldOutCard({ attention_checks: levelChecks }) });

      const lines = within(screen.getByTestId("modelcard-held-out-attention")).getAllByRole("listitem");
      expect(lines[0]).toHaveTextContent("the pre-registered check");
      expect(lines[1].textContent).not.toMatch(/flag/i);
      expect(lines[1].textContent).not.toContain("0.5");
      expect(lines[0].textContent).not.toMatch(/flag/i);
    });

    it("a view without the tokens renders three lines with the generic randomisation text (the 16-02 shape)", () => {
      renderCard({
        card: heldOutCard({
          attention_checks: {
            randomisation_median_rho: { value: 0.412, ci95: [0.301, 0.523] },
            deletion_d_q10: 0.15,
            fold_stability_median_rho: { value: 0.66, ci95: [0.5, 0.78] },
          },
        }),
      });

      const lines = within(screen.getByTestId("modelcard-held-out-attention")).getAllByRole("listitem");
      expect(lines).toHaveLength(3);
      expect(lines[0]).toHaveTextContent(/^Model randomisation: median ρ = 0\.412/);
      expect(lines[0].textContent).not.toContain("instance encoder");
    });

    it("an unknown stage token selects the generic text and the raw token is never rendered", () => {
      renderCard({
        card: heldOutCard({
          attention_checks: {
            ...levelChecks,
            randomisation_stage: "attention_w",
            attention_uv_level: "some_other_token",
          },
        }),
      });

      const block = screen.getByTestId("modelcard-held-out-attention");
      const lines = within(block).getAllByRole("listitem");
      expect(lines[0]).toHaveTextContent(/^Model randomisation: median ρ = 0\.120/);
      expect(block.textContent).not.toContain("attention_w");
      expect(block.textContent).not.toContain("some_other_token");
      expect(block.textContent).not.toContain("encoder_and_head");
      expect(block.textContent).not.toContain("instance_encoder");
    });

    it("a null attention_uv rho renders n/a and keeps the direction sentence of the head line", () => {
      renderCard({ card: heldOutCard({ attention_checks: { ...levelChecks, attention_uv_median_rho: { value: null } } }) });

      const lines = within(screen.getByTestId("modelcard-held-out-attention")).getAllByRole("listitem");
      expect(lines).toHaveLength(4);
      expect(lines[1]).toHaveTextContent("median ρ = n/a.");
      expect(lines[1]).toHaveTextContent("A ρ near 0 means attention changes when the head is randomised");
    });
  });

  it("attention_checks null renders only the not-run line and the card's reason, no caveat", () => {
    renderCard({ card: heldOutCard({ attention_checks: null, attention_checks_reason: "No attention head in this member." }) });

    const block = screen.getByTestId("modelcard-held-out-attention");
    expect(block).toHaveTextContent(en["modelcard.held_out.attention_not_run"]);
    expect(block).toHaveTextContent("No attention head in this member.");
    expect(within(block).getByText("No attention head in this member.")).toHaveAttribute("lang", "en");
    expect(within(block).queryAllByRole("listitem")).toHaveLength(0);
    expect(screen.queryByTestId("modelcard-held-out-attention-caveat")).toBeNull();
  });

  it("the shortcut note renders only when shortcut_review is present", () => {
    const { unmount } = renderCard({ card: heldOutCard() });
    expect(screen.queryByTestId("modelcard-held-out-shortcut")).toBeNull();
    unmount();
    renderCard({ card: heldOutCard({ shortcut_review: null }) });
    expect(screen.queryByTestId("modelcard-held-out-shortcut")).toBeNull();
    cleanup();

    renderCard({ card: heldOutCard({ shortcut_review: { note: "Reviewed: no site shortcut found." } }) });
    const note = screen.getByTestId("modelcard-held-out-shortcut");
    expect(note).toHaveTextContent(en["modelcard.held_out.shortcut_title"]);
    expect(note).toHaveTextContent("The held-out ROC-AUC is above 0.95");
    expect(within(note).getByText("Reviewed: no site shortcut found.")).toHaveAttribute("lang", "en");
  });

  it("no usable metric: the table is omitted, the block keeps its heading and the small-n note (S6)", () => {
    renderCard({
      card: v0CardView({
        metrics: {
          cv: null,
          held_out_test: {
            status: "evaluated",
            text: "t",
            test_access_count: 1,
            label: D01_LABEL,
            n_patients: 30,
            n_institutions: 5,
            member_weights_sha256_prefix: WEIGHTS_PREFIX,
          },
        },
      }),
    });
    expect(screen.getByTestId("modelcard-held-out-block")).toBeInTheDocument();
    expect(screen.queryByTestId("modelcard-metrics-table")).toBeNull();
    expect(screen.getByTestId("modelcard-held-out-small-n")).toBeInTheDocument();
  });

  it("synthetic card renders the synthetic box and no table, no label, no block", () => {
    const { container } = renderCard({ card: heldOutCard({}, { honesty_level: "SYNTHETIC-TESTED" }) });

    const row = screen.getByTestId("modelcard-held-out");
    expect(within(row).getByTestId("modelcard-held-out-synthetic")).toHaveTextContent(en["modelcard.held_out.synthetic"]);
    expect(screen.queryByTestId("modelcard-metrics-table")).toBeNull();
    expect(screen.queryByTestId("modelcard-held-out-block")).toBeNull();
    expect(container.textContent).not.toContain("held-out estimate");
    expect(container.textContent).not.toContain("0.857");
    expect(row).not.toHaveTextContent("ROC-AUC 0.857");
  });

  it("weights-prefix mismatch renders the alert with data-guard-reason and no numbers", () => {
    const { container } = renderCard({ card: heldOutCard({ member_weights_sha256_prefix: "ffffffffffff" }) });

    const row = screen.getByTestId("modelcard-held-out");
    const alert = within(row).getByRole("alert");
    expect(alert).toHaveAttribute("data-guard-reason", "weights");
    expect(alert).toHaveTextContent(en["modelcard.held_out.invalid"]);
    expect(alert).toHaveTextContent(en["modelcard.held_out.invalid_hint"]);
    expect(alert.textContent).not.toContain("weights");
    expect(screen.queryByTestId("modelcard-metrics-table")).toBeNull();
    expect(screen.queryByTestId("modelcard-held-out-block")).toBeNull();
    expect(container.textContent).not.toMatch(/0\.857|0,857/);
    expect(row).not.toHaveTextContent("Held-out test (site-disjoint");
  });

  it.each([
    ["label", { label: "model-selection estimate (30 patients)" }],
    ["count", { test_access_count: 0 }],
    ["n_patients", { n_patients: 0 }],
    ["text_once", { test_access_count: 2, text: "Held-out test: evaluated once on 30 patients", label: LABEL_TWO }],
  ] as Array<[string, Partial<HeldOutTestView>]>)("a failed %s rule renders the alert and no numbers", (reason, overrides) => {
    const { container } = renderCard({ card: heldOutCard(overrides) });
    expect(screen.getByRole("alert")).toHaveAttribute("data-guard-reason", reason);
    expect(screen.queryByTestId("modelcard-metrics-table")).toBeNull();
    expect(container.textContent).not.toMatch(/0\.857|0,857/);
  });

  it("not yet evaluated renders no block and no alert (S0)", () => {
    renderCard();
    expect(screen.queryByTestId("modelcard-held-out-block")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

const RUN_ID = "20261020-1030_heldout_ab12cd34";
const EVALUATED_AT = "2026-10-20T10:30:00Z";

/** A fully populated evaluated block: every optional section present (backend prose is benign and in English). */
function fullHeldOutCard(overrides: Partial<HeldOutTestView> = {}): ModelCardView {
  return heldOutCard({
    ...calibrationEntries(),
    rerun_count: 1,
    test_run_id: RUN_ID,
    evaluated_at: EVALUATED_AT,
    subject_sha256_prefix: "a1b2c3d4e5f6",
    lock_file_sha256_after_prefix: "0f1e2d3c4b5a",
    class_counts: { LUAD: 15, LUSC: 15 },
    calibration_note: "Temperature fitted on pooled cross-validation out-of-fold logits, never on the test set.",
    comparison_note: "Cross-validation and held-out estimates are different quantities.",
    shortcut_review: { note: "Reviewed: no site shortcut found." },
    attention_checks: {
      randomisation_median_rho: { value: 0.412, ci95: [0.301, 0.523] },
      deletion_d_q10: 0.15,
      fold_stability_median_rho: { value: 0.66, ci95: [0.5, 0.78] },
    },
    ...overrides,
  });
}

describe("ModelCard held-out block provenance, privacy, VI and wording", () => {
  it("provenance is a collapsed disclosure with the run id, time, three 12-hex prefixes and the class counts", () => {
    renderCard({ card: fullHeldOutCard() });

    const provenance = screen.getByTestId("modelcard-held-out-provenance");
    expect(provenance.tagName).toBe("DETAILS");
    expect(provenance).not.toHaveAttribute("open");
    expect(provenance).toHaveClass("analysis-details");
    expect(within(provenance).getByText(en["modelcard.held_out.provenance"])).toBeInTheDocument();
    expect(provenance).toHaveTextContent(RUN_ID);
    expect(provenance).toHaveTextContent(formatDateTime(EVALUATED_AT, "en"));
    expect(provenance).toHaveTextContent("a1b2c3d4e5f6");
    expect(provenance).toHaveTextContent("0f1e2d3c4b5a");
    expect(provenance).toHaveTextContent(WEIGHTS_PREFIX);
    expect(provenance).toHaveTextContent("LUAD 15 · LUSC 15");
    expect(within(provenance).getByText(en["modelcard.held_out.prov.run"])).toBeInTheDocument();
    expect(within(provenance).getByText(en["modelcard.row.weights_sha"])).toBeInTheDocument();
    expect(provenance.querySelector(".heldout-prov")).not.toBeNull();
  });

  it("a missing provenance value renders n/a, never 0 or an empty cell", () => {
    renderCard({
      card: fullHeldOutCard({ subject_sha256_prefix: null, evaluated_at: null, class_counts: null, test_run_id: undefined }),
    });
    const values = within(screen.getByTestId("modelcard-held-out-provenance"))
      .getAllByRole("definition")
      .map((cell) => cell.textContent);
    expect(values).toEqual(["n/a", "n/a", "n/a", "0f1e2d3c4b5a", WEIGHTS_PREFIX, "n/a"]);
  });

  it("a full digest sent as a prefix is cut to 12 characters and a digest in backend prose is cut too", () => {
    const full = "0123456789abcdef".repeat(4);
    const { container } = renderCard({
      card: fullHeldOutCard({
        subject_sha256_prefix: full,
        lock_file_sha256_after_prefix: full,
        calibration_note: `Fitted before ${full} was written.`,
      }),
    });
    expect(container.textContent).not.toMatch(/[0-9a-f]{64}/i);
    expect(screen.getByTestId("modelcard-held-out-calibration-note")).toHaveTextContent(`Fitted before ${full.slice(0, 12)} was written.`);
  });

  it.each<Lang>(["en", "vi"])("the rendered block contains no barcode, 64-hex, slide or patient id, file extension or path (%s)", (lang) => {
    renderCard({ card: fullHeldOutCard() }, lang);
    const text = screen.getByTestId("modelcard-held-out-block").textContent ?? "";
    expect(text.length).toBeGreaterThan(500);
    expect(text).not.toMatch(/TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}/i);
    expect(text).not.toMatch(/[0-9a-f]{64}/i);
    expect(text).not.toMatch(/\b(?:slide|pat)_/i);
    expect(text).not.toMatch(/\.(?:h5|pt|json|svs|npz|csv|parquet)\b/i);
    expect(text).not.toMatch(/(?:[A-Za-z]:\\|\.{1,2}\/|~\/|\/[\w.-]+\/|\/[\w.-]+\.\w+)/);
  });

  it("VI: the unverified marker sits at the heading and numbers use the decimal comma", () => {
    renderCard({ card: heldOutCard() }, "vi");
    const heading = within(screen.getByTestId("modelcard-held-out-block")).getByRole("heading", { level: 3 });
    expect(heading).toHaveTextContent(viCatalogue["modelcard.held_out.title"]);
    expect(within(heading).getByTestId("unverified-marker")).toBeInTheDocument();
    const table = screen.getByTestId("modelcard-metrics-table");
    expect(table).toHaveTextContent("0,857");
    expect(table).toHaveTextContent("0,712–0,951");
    expect(table).not.toHaveTextContent("0.857");
    expect(screen.getByTestId("modelcard-held-out-access")).toHaveTextContent(
      viCatalogue["modelcard.held_out.access_count"].replace("{count}", "1"),
    );
  });

  it("EN: no unverified marker at the heading and the decimal point", () => {
    renderCard({ card: heldOutCard() });
    const heading = within(screen.getByTestId("modelcard-held-out-block")).getByRole("heading", { level: 3 });
    expect(within(heading).queryByTestId("unverified-marker")).toBeNull();
    expect(screen.getByTestId("modelcard-metrics-table")).toHaveTextContent("0.857");
  });

  it.each<Lang>(["en", "vi"])("no string rendered in the block matches a banned pattern (%s)", (lang) => {
    renderCard({ card: fullHeldOutCard({ test_access_count: 2, label: LABEL_TWO }) }, lang);
    const block = screen.getByTestId("modelcard-held-out-block").cloneNode(true) as HTMLElement;
    // Backend-authored prose (lang=en) is checked by the backend; the scope here is the catalogue strings of the block.
    block.querySelectorAll('[lang="en"]').forEach((node) => node.remove());
    const text = block.textContent ?? "";
    expect(text.length).toBeGreaterThan(300);
    for (const pattern of HELD_OUT_BANNED_PATTERNS) {
      expect(text, `${lang}: ${String(pattern)}`).not.toMatch(pattern);
    }
    expect(text).not.toMatch(/\b(?:better|worse|significan\w*)\b/i);
    expect(findForbidden(text, lang, { dataTerms: true })).toEqual([]);
  });
});
