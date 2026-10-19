import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { I18nProvider, LANG_STORAGE_KEY, useLang } from "../../i18n";
import type { Lang } from "../../i18n";
import { ScreeningOutput } from "./ScreeningOutput";
import type { ScreeningOutputProps } from "./ScreeningOutput";
import { realScreening, safetyTextsFor, v0CardView, viewFor } from "./fixtures";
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
