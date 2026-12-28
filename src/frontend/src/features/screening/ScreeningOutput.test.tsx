import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { en, I18nProvider, LANG_STORAGE_KEY, useLang, vi as viCatalogue } from "../../i18n";
import type { Lang } from "../../i18n";
import { ApiError } from "../../services/api";
import { findForbidden } from "../../test/safetyTerms";
import { ScreeningOutput } from "./ScreeningOutput";
import type { ScreeningOutputProps } from "./ScreeningOutput";
import {
  MODEL_UNAVAILABLE_MESSAGE,
  calibratedScreening,
  modelInfo,
  realScreening,
  safetyTextsFor,
  selectionFor,
  syntheticScreening,
  v0CardView,
  viewFor,
} from "./fixtures";
import type { ScreeningStateName } from "./screeningState";
import type { ScreeningStateInput } from "./screeningState";

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

/** Renders `ScreeningOutput` for the derived row `state`, under the provider with the given initial language. */
function outputProps(
  state: ScreeningStateName,
  overrides: Partial<ScreeningStateInput> = {},
  lang: Lang = "en",
): ScreeningOutputProps {
  const { view, input } = viewFor(state, overrides, lang);
  return {
    view,
    selection: input.selection,
    screening: input.screening,
    card: input.card,
    texts: input.texts,
    screeningError: input.screeningError,
    cardError: input.cardError,
  };
}

function renderOutput(props: ScreeningOutputProps, lang: Lang = "en") {
  window.localStorage.setItem(LANG_STORAGE_KEY, lang);
  return render(
    <I18nProvider>
      <ScreeningOutput {...props} />
    </I18nProvider>,
  );
}

/** A provider child that exposes a language switch, so a test can flip EN to VI mid-render. */
function LangSwitch() {
  const [, setLang] = useLang();
  return (
    <button type="button" onClick={() => setLang("vi")}>
      to-vi
    </button>
  );
}

describe("ScreeningOutput tracer", () => {
  it("ready synthetic renders label, headline, class list, scope and confidence", () => {
    renderOutput(outputProps("ready"));

    expect(screen.getByText("Model-predicted subtype")).toBeInTheDocument();
    expect(screen.getByTestId("screening-headline")).toHaveTextContent("Lung adenocarcinoma (LUAD)");
    expect(screen.getByTestId("screening-honesty-badge")).toHaveTextContent("SYNTHETIC-TESTED");
    expect(screen.getByText("Built from synthetic test data. Outputs carry no meaning.")).toBeInTheDocument();

    const classList = screen.getByTestId("screening-class-list");
    expect(within(classList).getAllByRole("listitem")).toHaveLength(2);

    expect(screen.getByTestId("screening-scope")).toHaveTextContent(
      "This model only distinguishes Lung adenocarcinoma (LUAD) and Lung squamous cell carcinoma (LUSC).",
    );

    const confidence = screen.getByTestId("screening-confidence");
    expect(confidence).toHaveTextContent("Model confidence (not severity or stage)");
    expect(confidence).toHaveTextContent("87.4%");
    expect(confidence).toHaveTextContent("12.6%");
    expect(screen.getByTestId("screening-confidence-tag")).toHaveTextContent("uncalibrated softmax");

    const disclaimer = screen.getByTestId("screening-disclaimer");
    expect(disclaimer).toHaveAttribute("lang", "en");
    expect(disclaimer).toHaveTextContent("Not a clinical diagnosis");
    expect(screen.queryByTestId("unverified-marker")).not.toBeInTheDocument();
  });

  it("ready synthetic switches to VI with the comma percent and an UNVERIFIED marker", () => {
    window.localStorage.setItem(LANG_STORAGE_KEY, "en");
    const en = outputProps("ready");
    const vi = outputProps("ready", {}, "vi");
    const { rerender } = render(
      <I18nProvider>
        <LangSwitch />
        <ScreeningOutput {...en} />
      </I18nProvider>,
    );
    expect(screen.getByTestId("screening-confidence")).toHaveTextContent("87.4%");

    act(() => {
      screen.getByRole("button", { name: "to-vi" }).click();
    });
    rerender(
      <I18nProvider>
        <LangSwitch />
        <ScreeningOutput {...vi} />
      </I18nProvider>,
    );

    expect(screen.getByTestId("screening-confidence")).toHaveTextContent("87,4%");
    expect(screen.getByTestId("screening-headline")).toHaveTextContent("Ung thư biểu mô tuyến phổi (LUAD)");
    expect(within(screen.getByTestId("screening-headline")).getByTestId("unverified-marker")).toBeInTheDocument();
    expect(screen.getByText("Phân nhóm do mô hình dự đoán")).toBeInTheDocument();
    expect(screen.getByTestId("screening-confidence")).toHaveTextContent(safetyTextsFor("vi").texts.confidence_label);
  });

  it("ready real renders the TRAINED-ON-REAL badge and the held-out text from the card summary", () => {
    renderOutput(outputProps("ready", { screening: realScreening(), card: v0CardView() }));
    expect(screen.getByTestId("screening-honesty-badge")).toHaveTextContent("TRAINED-ON-REAL");
    expect(screen.getByTestId("screening-held-out")).toHaveTextContent("Held-out test: not yet evaluated");
  });
});

const NON_READY_ROWS: ScreeningStateName[] = [
  "texts_unavailable",
  "no_slide",
  "loading",
  "load_error",
  "stale",
  "no_patch_data",
  "no_model",
  "inference_running",
  "no_inference",
  "screening_error",
];

describe("ScreeningOutput D-36 rows", () => {
  it("no_slide shows Select a slide", () => {
    renderOutput(outputProps("no_slide"));
    expect(screen.getByTestId("screening-state-no_slide")).toHaveTextContent("Select a slide");
    expect(screen.queryByTestId("screening-output")).not.toBeInTheDocument();
  });

  it("loading shows a status line with a spinner", () => {
    renderOutput(outputProps("loading"));
    const line = screen.getByRole("status");
    expect(line).toHaveTextContent("Loading screening…");
    expect(line.querySelector(".screening-spinner")).not.toBeNull();
    expect(screen.queryByTestId("screening-output")).not.toBeInTheDocument();
  });

  it("load_error shows an alert with the error code", () => {
    renderOutput(outputProps("load_error"));
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Could not load analysis status (http_error).");
    expect(alert).toHaveTextContent("Reload the page or check that the backend is running.");
  });

  it("no_patch_data points to Processing and AI Analysis", () => {
    renderOutput(outputProps("no_patch_data"));
    expect(screen.getByTestId("screening-state-no_patch_data")).toHaveTextContent(
      "No saved patch data for this slide. Create patches in Processing, then run a prediction in AI Analysis.",
    );
  });

  it("stale shows the stale message with the caution bar", () => {
    renderOutput(outputProps("stale"));
    const box = screen.getByTestId("screening-state-stale");
    expect(box).toHaveTextContent("Result is stale — re-run processing and prediction");
    expect(box).toHaveClass("screening-state--stale");
    expect(screen.queryByTestId("screening-output")).not.toBeInTheDocument();
  });

  it("no_model shows the backend model_unavailable_message verbatim in EN", () => {
    const props = outputProps("no_model");
    expect(props.selection.status?.model_unavailable_message).toBe(MODEL_UNAVAILABLE_MESSAGE);
    renderOutput({
      ...props,
      selection: {
        ...props.selection,
        status: props.selection.status && {
          ...props.selection.status,
          model_unavailable_message: "Backend wording: no trained model registered.",
        },
      },
    });
    expect(screen.getByTestId("screening-state-no_model")).toHaveTextContent("Backend wording: no trained model registered.");
  });

  it("no_model shows the vi.ts text in VI", () => {
    renderOutput(outputProps("no_model", {}, "vi"), "vi");
    const box = screen.getByTestId("screening-state-no_model");
    expect(box).toHaveTextContent(viCatalogue["screening.no_model"]);
    expect(box).not.toHaveTextContent(MODEL_UNAVAILABLE_MESSAGE);
  });

  it("inference_running shows running with the step label", () => {
    renderOutput(outputProps("inference_running"));
    expect(screen.getByTestId("screening-state-inference_running")).toHaveTextContent(
      "Prediction running · attention 10/40",
    );
  });

  it("inference_running shows queued with the step label", () => {
    const props = outputProps("inference_running");
    const queued = {
      ...props.selection,
      activeInferenceJob: props.selection.activeInferenceJob && { ...props.selection.activeInferenceJob, status: "queued" as const, stage: null, progress_total: 0 },
    };
    const { view } = viewFor("inference_running", { selection: queued });
    renderOutput({ ...props, selection: queued, view });
    expect(screen.getByTestId("screening-state-inference_running")).toHaveTextContent("Prediction queued · queued");
  });

  it("no_inference asks to extract features first when no cache exists", () => {
    renderOutput(outputProps("no_inference"));
    const box = screen.getByTestId("screening-state-no_inference");
    expect(box).toHaveTextContent("No prediction yet. Run one in the AI Analysis tab.");
    expect(box).toHaveTextContent("Extract features first, in the AI Analysis tab.");
  });

  it("no_inference without the cache hint when features are cached", () => {
    const base = selectionFor("no_inference");
    renderOutput(outputProps("no_inference", { selection: { ...base, featureCacheReady: true } }));
    expect(screen.getByTestId("screening-state-no_inference")).not.toHaveTextContent("Extract features first");
  });

  it("ready real not evaluated shows the TRAINED-ON-REAL badge and the held-out text", () => {
    renderOutput(outputProps("ready", { screening: realScreening() }));
    expect(screen.getByTestId("screening-honesty-badge")).toHaveTextContent("TRAINED-ON-REAL");
    expect(screen.getByText("Trained on real labelled slides. Not evidence of clinical performance.")).toBeInTheDocument();
    expect(screen.getByTestId("screening-held-out")).toHaveTextContent("Held-out test: not yet evaluated");
  });

  it("ready evaluated shows the evaluated held-out text from the card summary", () => {
    const screening = syntheticScreening();
    const evaluated = {
      ...screening,
      model_card: {
        ...screening.model_card,
        summary: screening.model_card.summary && {
          ...screening.model_card.summary,
          held_out_test_text: "Held-out test: evaluated once, ROC-AUC 0.700 (95% CI 0.600-0.800), accessed 1 time",
        },
      },
    };
    renderOutput(outputProps("ready", { screening: evaluated }));
    expect(screen.getByTestId("screening-held-out")).toHaveTextContent("Held-out test: evaluated once");
    expect(screen.getByTestId("screening-held-out")).not.toHaveTextContent("not yet evaluated");
  });

  it("card missing shows card_missing and the UNKNOWN badge", () => {
    const err = new ApiError("none", "model_card_not_found", 404);
    renderOutput(outputProps("ready", { card: null, cardError: err }));
    expect(screen.getByTestId("screening-card-missing")).toHaveTextContent("No model card registered — performance unknown");
    expect(screen.getByTestId("screening-honesty-badge")).toHaveTextContent("UNKNOWN — no model card");
    expect(screen.getByTestId("screening-honesty-badge")).toHaveClass("screening-badge--unknown");
  });

  it("card invalid shows card_invalid, the UNKNOWN badge and at most three server messages", () => {
    const err = new ApiError("first problem\nsecond problem\n\nthird problem\nfourth problem", "model_card_invalid", 409);
    renderOutput(outputProps("ready", { card: null, cardError: err }));
    const invalid = screen.getByTestId("screening-card-invalid");
    expect(within(invalid).getByRole("alert")).toHaveTextContent("Model card could not be validated — performance unknown.");
    expect(invalid).toHaveTextContent("first problem");
    expect(invalid).toHaveTextContent("third problem");
    expect(invalid).not.toHaveTextContent("fourth problem");
    expect(screen.getByTestId("screening-honesty-badge")).toHaveTextContent("UNKNOWN — no model card");
  });

  it("card invalid splits the backend's ' | '-joined messages into separate lines (10-24 deferred item)", () => {
    // `screening_service._read_card` joins at most three messages with " | "; the card section must show one line each.
    const err = new ApiError("first problem | second problem | third problem", "model_card_invalid", 409);
    renderOutput(outputProps("ready", { card: null, cardError: err }));
    const lines = within(screen.getByTestId("screening-card-invalid")).getAllByText(/ problem$/);
    expect(lines.map((line) => line.textContent)).toEqual(["first problem", "second problem", "third problem"]);
  });

  it("screening_error shows an alert with the code and the next step", () => {
    renderOutput(outputProps("screening_error"));
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Screening result could not be loaded (http_error).");
    expect(screen.getByTestId("screening-state-screening_error")).toHaveTextContent("Something went wrong (http_error). Try again.");
    expect(screen.queryByTestId("screening-output")).not.toBeInTheDocument();
  });

  it("screening_error with a known code uses that code's message", () => {
    renderOutput(
      outputProps("screening_error", { screeningError: new ApiError("x", "inference_not_found", 404) }),
    );
    expect(screen.getByTestId("screening-state-screening_error")).toHaveTextContent(en["error.inference_not_found"]);
  });

  it("texts_unavailable hides the output and shows the D-36 sentence with its hint", () => {
    renderOutput(outputProps("texts_unavailable"));
    expect(screen.getByRole("alert")).toHaveTextContent("Safety texts could not be loaded — screening output hidden.");
    expect(screen.getByTestId("screening-state-texts_unavailable")).toHaveTextContent(
      "Reload the page; if it persists, check the backend log.",
    );
    expect(screen.queryByTestId("screening-output")).not.toBeInTheDocument();
  });

  it("texts_unavailable renders the VI sentence from vi.ts", () => {
    renderOutput(outputProps("texts_unavailable", {}, "vi"), "vi");
    expect(screen.getByRole("alert")).toHaveTextContent(viCatalogue["screening.texts_unavailable"]);
  });
});

describe("ScreeningOutput content rules", () => {
  it.each([
    ["en", "synthetic"],
    ["en", "real"],
    ["vi", "synthetic"],
    ["vi", "real"],
  ] as const)("forbidden terms absent (%s, %s) with a Phase-7-shaped card, data terms allowlisted", (lang, kind) => {
    const screening = kind === "real" ? realScreening({ lang }) : syntheticScreening({ lang });
    const calibrated = kind === "real" ? calibratedScreening({ lang }) : screening;
    const { container } = renderOutput(
      outputProps("ready", { screening: calibrated, card: v0CardView() }, lang),
      lang,
    );
    expect(container.textContent).toContain(lang === "vi" ? "87,4%" : "87.4%");
    expect(findForbidden(container.textContent ?? "", lang, { dataTerms: true })).toEqual([]);
  });

  it("forbidden terms absent in every non-ready row (EN and VI)", () => {
    for (const lang of ["en", "vi"] as const) {
      for (const state of NON_READY_ROWS) {
        const { container, unmount } = renderOutput(outputProps(state, {}, lang), lang);
        expect(findForbidden(container.textContent ?? "", lang, { dataTerms: true }), `${lang} ${state}`).toEqual([]);
        unmount();
      }
    }
  });

  it("scope text comes from screening.scope_text, never card.scope_statement", () => {
    const card = v0CardView();
    renderOutput(outputProps("ready", { card }));
    const scope = screen.getByTestId("screening-scope");
    expect(scope).toHaveTextContent(/^This model only distinguishes /);
    expect(card.task?.scope_statement?.en).toContain("CARD-ONLY");
    expect(document.body.textContent).not.toContain("CARD-ONLY");
  });

  it("no percent without inference in every non-ready row", () => {
    for (const lang of ["en", "vi"] as const) {
      for (const state of NON_READY_ROWS) {
        const { container, unmount } = renderOutput(outputProps(state, {}, lang), lang);
        expect(container.textContent, `${lang} ${state}`).not.toContain("%");
        unmount();
      }
    }
  });

  it("ready names the model that produced the result, with its raw id in Technical details", () => {
    renderOutput(outputProps("ready"));
    const line = screen.getByTestId("screening-model");
    expect(line).toHaveTextContent("Model used for this result");
    expect(screen.getByTestId("screening-technical")).toHaveTextContent("model_v0");
    expect(screen.queryByTestId("screening-model-experimental")).not.toBeInTheDocument();
  });

  it("ready marks an experimental model so it is never mistaken for the deployed one", () => {
    const props = outputProps("ready");
    props.selection = {
      ...props.selection,
      model: {
        ...modelInfo,
        model_id: "refit_m1",
        display_label: "M1 · Phikon-v2 + Mamba (experimental)",
        variant_id: "M1",
        experimental: true,
      },
    };
    renderOutput(props);
    const line = screen.getByTestId("screening-model");
    expect(line).toHaveTextContent("M1");
    expect(line).not.toHaveTextContent("deployed");
    expect(screen.getByTestId("screening-model-full")).toHaveTextContent("M1 · Phikon-v2 + Mamba (experimental) refit_m1");
    expect(screen.getByTestId("screening-model-experimental")).toHaveTextContent("Experimental");
  });

  it("calibrated tag and raw details", () => {
    renderOutput(outputProps("ready", { screening: calibratedScreening() }));
    expect(screen.getByTestId("screening-confidence-tag")).toHaveTextContent("temperature-calibrated (T = 1.3)");
    const details = screen.getByTestId("screening-raw-softmax");
    expect(details.tagName).toBe("DETAILS");
    expect(details).toHaveTextContent("Raw softmax");
    expect(details).toHaveTextContent("93.0%");
    const note = screen.getByTestId("screening-calibration-note");
    expect(note.tagName).toBe("DETAILS");
    expect(note).toHaveTextContent("Calibration note");
    expect(note).toHaveTextContent(String(v0CardView().calibration?.qualification));
    expect(within(note).getByText("Calibration note").tagName).toBe("SUMMARY");
    expect(within(note).getByText(String(v0CardView().calibration?.qualification))).toHaveAttribute("lang", "en");
  });

  it("calibrated without a temperature reads calibrated and without a qualification omits the note line", () => {
    const base = calibratedScreening();
    const screening = { ...base, prediction: { ...base.prediction, calibration: { method: "temperature", source: "checkpoint" } } };
    const card = v0CardView({ calibration: { method: "temperature" } });
    renderOutput(outputProps("ready", { screening, card }));
    expect(screen.getByTestId("screening-confidence-tag")).toHaveTextContent(/^calibrated$/);
    expect(screen.queryByTestId("screening-calibration-note")).not.toBeInTheDocument();
  });

  it("uncalibrated shows the uncalibrated tag and no raw details", () => {
    renderOutput(outputProps("ready"));
    expect(screen.getByTestId("screening-confidence-tag")).toHaveTextContent("uncalibrated softmax");
    expect(screen.queryByTestId("screening-raw-softmax")).not.toBeInTheDocument();
    expect(screen.queryByTestId("screening-calibration-note")).not.toBeInTheDocument();
  });

  it("calibrated tag follows confidence_kind, not the calibration method value", () => {
    const base = syntheticScreening();
    const screening = {
      ...base,
      prediction: { ...base.prediction, calibration: { method: "temperature", temperature: 1.3, source: "checkpoint" } },
    };
    renderOutput(outputProps("ready", { screening }));
    expect(screen.getByTestId("screening-confidence-tag")).toHaveTextContent("uncalibrated softmax");
  });

  it("bars keep class order on equal probabilities", () => {
    const screening = syntheticScreening({ confidence: { LUAD: 0.5, LUSC: 0.5 }, predictedClass: "LUSC" });
    renderOutput(outputProps("ready", { screening }));
    const rows = within(screen.getByTestId("screening-confidence")).getAllByRole("listitem");
    expect(rows.map((row) => row.getAttribute("data-class"))).toEqual(["LUAD", "LUSC"]);
    expect(rows[0]).not.toHaveClass("score-list__item--top");
    expect(rows[1]).toHaveClass("score-list__item--top");
    expect(screen.getByTestId("screening-headline")).toHaveTextContent("Lung squamous cell carcinoma (LUSC)");
  });

  it("renders one chip and one bar per model class for a multiclass model", () => {
    const classNames = ["A", "B", "C"];
    const screening = syntheticScreening({
      classNames,
      displayNames: { A: "Class A", B: "Class B", C: "Class C" },
      confidence: { A: 0.2, B: 0.5, C: 0.3 },
      predictedClass: "B",
    });
    renderOutput(outputProps("ready", { screening }));
    expect(within(screen.getByTestId("screening-class-list")).getAllByRole("listitem")).toHaveLength(3);
    expect(within(screen.getByTestId("screening-confidence")).getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByTestId("screening-scope")).toHaveTextContent("Class A, Class B and Class C");
  });

  it("a null or non-finite confidence value reads n/a, never 0", () => {
    const base = syntheticScreening();
    const screening = {
      ...base,
      prediction: { ...base.prediction, confidence: { LUAD: 0.874, LUSC: Number.NaN } },
    };
    renderOutput(outputProps("ready", { screening }));
    const rows = within(screen.getByTestId("screening-confidence")).getAllByRole("listitem");
    expect(rows[1]).toHaveTextContent("n/a");
    expect(rows[1]).not.toHaveTextContent("0.0%");
  });

  it("long class names are shown in full beside their score", () => {
    const longName = "A very long class display name that would never fit in ninety pixels of bar label";
    const screening = syntheticScreening({ displayNames: { LUAD: longName, LUSC: "Short" } });
    renderOutput(outputProps("ready", { screening }));
    const name = within(screen.getByTestId("screening-confidence")).getAllByText(longName)[0];
    expect(name).toHaveClass("score-list__name");
    expect(screen.getByTestId("screening-headline")).toHaveTextContent(longName);
  });

  it("before an inference a known model shows the scope note and class chips but no confidence block", () => {
    for (const state of ["stale", "no_inference", "inference_running", "no_patch_data"] as const) {
      const { unmount } = renderOutput(outputProps(state));
      expect(screen.getByTestId("screening-scope"), state).toHaveTextContent(
        "This model only distinguishes Lung adenocarcinoma (LUAD) and Lung squamous cell carcinoma (LUSC). It will output one of these for any slide",
      );
      expect(within(screen.getByTestId("screening-class-list")).getAllByRole("listitem"), state).toHaveLength(2);
      expect(screen.queryByTestId("screening-confidence"), state).not.toBeInTheDocument();
      unmount();
    }
  });

  it("before an inference the VI scope note uses the VI conjunction and an UNVERIFIED marker", () => {
    renderOutput(outputProps("no_inference", {}, "vi"), "vi");
    const scope = screen.getByTestId("screening-scope");
    expect(scope).toHaveTextContent("(LUAD) và Ung thư biểu mô tế bào vảy phổi (LUSC)");
    expect(within(scope).getByTestId("unverified-marker")).toBeInTheDocument();
  });

  it("before an inference without a card the scope note lists the raw class names", () => {
    renderOutput(outputProps("no_inference", { card: null, cardError: new ApiError("none", "model_card_not_found", 404) }));
    expect(screen.getByTestId("screening-scope")).toHaveTextContent("This model only distinguishes LUAD and LUSC.");
    expect(within(screen.getByTestId("screening-class-list")).getAllByRole("listitem")[0]).toHaveTextContent(/^LUAD$/);
  });

  it("without a model there is no scope note or class list", () => {
    renderOutput(outputProps("no_model"));
    expect(screen.queryByTestId("screening-scope")).not.toBeInTheDocument();
    expect(screen.queryByTestId("screening-class-list")).not.toBeInTheDocument();
  });

  it("a missing confidence_label hides the percentages instead of showing them unqualified", () => {
    const texts = safetyTextsFor("en");
    delete texts.texts.confidence_label;
    renderOutput(outputProps("ready", { texts }));
    expect(screen.queryByTestId("screening-confidence")).not.toBeInTheDocument();
    expect(screen.getByTestId("screening-confidence-unavailable")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("87.4%");
  });

  it("renders data strings as text, never as markup", () => {
    const base = syntheticScreening();
    const screening = { ...base, disclaimer: "<img src=x onerror=alert(1)>" };
    const { container } = renderOutput(outputProps("ready", { screening }));
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByTestId("screening-disclaimer")).toHaveTextContent("<img src=x onerror=alert(1)>");
  });

  it("what lowers trust stays in view; routine detail is collapsed", () => {
    const inDetails = (id: string) => screen.getByTestId(id).closest("details") !== null;
    const { unmount } = renderOutput(outputProps("ready")); // synthetic model, uncalibrated score
    expect(inDetails("screening-honesty-badge")).toBe(false);
    expect(inDetails("screening-confidence-tag")).toBe(false);
    unmount();

    const unknown = renderOutput(outputProps("ready", { card: null, cardError: new ApiError("none", "model_card_not_found", 404) }));
    expect(inDetails("screening-honesty-badge")).toBe(false);
    expect(inDetails("screening-card-missing")).toBe(false);
    unknown.unmount();

    renderOutput(outputProps("ready", { screening: { ...calibratedScreening(), honesty_level: "TRAINED-ON-REAL" }, card: v0CardView() }));
    expect(inDetails("screening-honesty-badge")).toBe(true);
    expect(inDetails("screening-confidence-tag")).toBe(true);
    for (const id of ["screening-reliability", "screening-technical"]) {
      expect(screen.getByTestId(id)).not.toHaveAttribute("open");
    }
    for (const id of ["screening-scope", "screening-confidence-note", "screening-disclaimer"]) {
      expect(inDetails(id), id).toBe(false);
    }
  });
});
