import { describe, expect, it } from "vitest";
import fixture from "../../../ai/tests/fixtures/confidence_format_cases.json";
import { formatPercent } from "./format";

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
