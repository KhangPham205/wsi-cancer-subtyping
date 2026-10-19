import "@testing-library/jest-dom/vitest";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import fixture from "../../../ai/tests/fixtures/confidence_format_cases.json";
import { en } from "./en";
import { formatPercent } from "./format";
import { I18nProvider, LANG_STORAGE_KEY, useLang, useT } from "./I18nProvider";
import { vi as viMessages } from "./vi";

interface FormatCase {
  value: number;
  en: string;
  vi: string;
}

const cases = fixture.cases as FormatCase[];

describe("formatPercent", () => {
  it("formatPercent matches the shared confidence fixture", () => {
    expect(fixture.schema).toBe("confidence-format-cases/1.0");
    expect(cases.length).toBeGreaterThan(0);
    for (const c of cases) {
      expect(formatPercent(c.value, "en"), `en ${String(c.value)}`).toBe(c.en);
      expect(formatPercent(c.value, "vi"), `vi ${String(c.value)}`).toBe(c.vi);
    }
    const values = cases.map((c) => c.value);
    for (const required of [0.874, 0, 1, 0.8745, 0.9995, 0.00049, 0.05, 0.0015, 0.6785, 0.8755]) {
      expect(values, `fixture row ${required}`).toContain(required);
    }
    expect(values.some((v) => Object.is(v, -0))).toBe(true);
  });

  it("formatPercent does not use raw Intl rounding", () => {
    expect(formatPercent(0.6785, "en")).toBe("67.8%");
    expect(formatPercent(0.6785, "vi")).toBe("67,8%");
    expect(formatPercent(0.1235, "en")).toBe("12.3%");
    expect(formatPercent(0.1235, "vi")).toBe("12,3%");
  });

  it("formatPercent rejects non-finite and out-of-range values", () => {
    for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, -0.01, 1.01]) {
      expect(() => formatPercent(bad, "en")).toThrow(RangeError);
    }
  });
});

function Probe() {
  const t = useT();
  const [lang, setLang] = useLang();
  return (
    <div>
      <span data-testid="text">{t("tabs.analysis")}</span>
      <span data-testid="lang">{lang}</span>
      <button type="button" onClick={() => setLang("vi")}>
        to-vi
      </button>
    </div>
  );
}

function Interpolated({ withMass }: { withMass: boolean }) {
  const t = useT();
  const vars: Record<string, string | number> = withMass
    ? { n_eff: 3, n: 10, mass: "40.0%" }
    : { n_eff: 3, n: 10 };
  return <span data-testid="stats">{t("heatmap.stats", vars)}</span>;
}

describe("I18nProvider", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    document.documentElement.lang = "";
  });

  it("useT defaults to EN without provider", () => {
    render(<Probe />);
    expect(screen.getByTestId("text")).toHaveTextContent(en["tabs.analysis"]);
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
  });

  it("toggle sets html lang and persists", () => {
    const first = render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(document.documentElement.lang).toBe("en");
    fireEvent.click(screen.getByText("to-vi"));
    expect(screen.getByTestId("text")).toHaveTextContent(viMessages["tabs.analysis"]);
    expect(document.documentElement.lang).toBe("vi");
    expect(window.localStorage.getItem(LANG_STORAGE_KEY)).toBe("vi");
    expect(LANG_STORAGE_KEY).toBe("wsi.lang");
    first.unmount();
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("vi");
    expect(screen.getByTestId("text")).toHaveTextContent(viMessages["tabs.analysis"]);
  });

  it("unknown stored language falls back to en", () => {
    window.localStorage.setItem(LANG_STORAGE_KEY, "fr");
    const { unmount } = render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
    expect(document.documentElement.lang).toBe("en");
    unmount();

    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    render(
      <I18nProvider>
        <Probe />
      </I18nProvider>,
    );
    expect(screen.getByTestId("lang")).toHaveTextContent("en");
    act(() => {
      fireEvent.click(screen.getByText("to-vi"));
    });
    expect(screen.getByTestId("lang")).toHaveTextContent("vi");
  });

  it("t interpolates and keeps missing tokens", () => {
    const { unmount } = render(<Interpolated withMass />);
    expect(screen.getByTestId("stats")).toHaveTextContent(
      "Effective patches 3 of 10 · the top 10% of patches hold 40.0% of attention",
    );
    unmount();
    render(<Interpolated withMass={false} />);
    expect(screen.getByTestId("stats")).toHaveTextContent("hold {mass} of attention");
  });
});
