import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import { en, I18nProvider, LANG_STORAGE_KEY, vi as viCatalogue } from "../../i18n";
import type { Lang } from "../../i18n";
import { findForbidden } from "../../test/safetyTerms";
import { ModelCard } from "./ModelCard";
import type { ModelCardProps } from "./ModelCard";
import { ApiError } from "../../services/api";
import type { HeldOutMetricEntry, HeldOutTestView, ModelCardView } from "../../services/api";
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
