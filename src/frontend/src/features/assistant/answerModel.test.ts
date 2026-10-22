import { describe, expect, it, vi } from "vitest";
import {
  badgesFor,
  findInvalidCites,
  flattenAnswerText,
  hoistEmergencyFirst,
  mergeAdjacentCites,
} from "./answerModel";
import { parseAnswer } from "./parseAnswer";
import type { Answer, AnswerBlock } from "./types";
import followupCrisisEn from "./__fixtures__/answers/followup_crisis_en.json";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";
import followupRefusedDosageEn from "./__fixtures__/answers/followup_refused_dosage_en.json";
import followupRepairedEn from "./__fixtures__/answers/followup_repaired_en.json";
import followupUrgentEn from "./__fixtures__/answers/followup_urgent_en.json";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";
import insightSyntheticEn from "./__fixtures__/answers/insight_synthetic_en.json";
import renderOrderCases from "../../../../ai/tests/fixtures/reporting/render_order_cases.json";

interface RenderOrderCase {
  name: string;
  blocks: Array<{ role: string; variant: AnswerBlock["variant"] }>;
  expected_roles: string[];
  moved: boolean;
}

function blocksFromCase(blocks: RenderOrderCase["blocks"]): AnswerBlock[] {
  return blocks.map((entry, index) => ({
    block_id: `b${String(index).padStart(2, "0")}-${entry.role}`,
    type: "callout" as const,
    role: entry.role,
    owner: "code" as const,
    variant: entry.variant,
    title: entry.role,
    segments: [{ text: entry.role }],
    items: null,
  }));
}

function renderCase(name: string): RenderOrderCase {
  const found = (renderOrderCases.cases as RenderOrderCase[]).find((entry) => entry.name === name);
  if (!found) {
    throw new Error(`render_order_cases.json has no case ${name}`);
  }
  return found;
}

describe("mergeAdjacentCites", () => {
  it("merges adjacent cite segments and keeps text apart", () => {
    const merged = mergeAdjacentCites([
      { text: "a" },
      { cite: [1] },
      { cite: [3] },
      { text: "b" },
      { cite: [2] },
    ]);
    expect(merged).toEqual([{ text: "a" }, { cite: [1, 3] }, { text: "b" }, { cite: [2] }]);
  });
});

describe("flattenAnswerText", () => {
  it("joins titles plus text in order, drops cite and model markers", () => {
    const answer = parseAnswer(insightGeneratedEn);
    const flat = flattenAnswerText(answer);
    expect(flat).toContain("The model predicted Lung adenocarcinoma (LUAD)");
    expect(flat).toContain("What typically happens next");
    expect(flat).not.toMatch(/\[1\]|\[M\]/);
  });

  it("normalises NFC and collapses whitespace", () => {
    const answer = parseAnswer(structuredClone(insightGeneratedEn)) as Answer;
    const first = answer.blocks[0].segments;
    if (first !== null) {
      first.unshift({ text: "cafe\u0301   brewed\n\nfresh" });
    }
    const flat = flattenAnswerText(answer);
    expect(flat).toContain("café brewed fresh");
    expect(flat).not.toContain("  ");
  });
});

describe("hoistEmergencyFirst", () => {
  it("moves the emergency callout after the synthetic callout (shared render-order case)", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    // Reconciled with Task 5: the case lives in render_order_cases.json,
    // shared with the 15-03 PDF path.
    const shared = renderCase("synthetic-first-then-emergency");
    const blocks = blocksFromCase(shared.blocks);
    const hoisted = hoistEmergencyFirst(blocks);
    expect(hoisted.map((entry) => entry.role)).toEqual(shared.expected_roles);
    expect(warn).toHaveBeenCalledTimes(shared.moved ? 1 : 0);
    warn.mockRestore();
  });

  it("leaves the insight urgent-symptoms block untouched (shared render-order case)", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const shared = renderCase("insight-urgent-block-untouched");
    const blocks = blocksFromCase(shared.blocks);
    expect(hoistEmergencyFirst(blocks)).toBe(blocks);
    expect(blocks.map((entry) => entry.role)).toEqual(shared.expected_roles);
    expect(warn).not.toHaveBeenCalled();
    warn.mockRestore();
  });

  it("keeps an already-ordered answer identical", () => {
    const shared = renderCase("synthetic-first-then-emergency");
    const ordered = blocksFromCase(shared.blocks);
    const hoisted = hoistEmergencyFirst(ordered);
    expect(hoistEmergencyFirst(hoisted)).toBe(hoisted);
  });
});

describe("findInvalidCites", () => {
  it("flags cites missing from evidence", () => {
    const answer = parseAnswer(structuredClone(insightGeneratedEn)) as Answer;
    const segments = answer.blocks[1].segments;
    if (segments !== null) {
      segments.push({ cite: [9] });
    }
    expect(findInvalidCites(answer)).toEqual([9]);
  });

  it("is empty for the shipped fixtures", () => {
    expect(findInvalidCites(parseAnswer(insightGeneratedEn))).toEqual([]);
  });
});

describe("badgesFor", () => {
  it("returns no primary badge for a clean generated answer", () => {
    expect(badgesFor(parseAnswer(insightGeneratedEn))).toEqual({ primary: null, synthetic: false });
  });

  it("marks synthetic alongside any primary badge", () => {
    expect(badgesFor(parseAnswer(insightSyntheticEn))).toEqual({ primary: null, synthetic: true });
  });

  it("ranks urgent_template above out_of_scope", () => {
    expect(badgesFor(parseAnswer(followupUrgentEn)).primary).toBe("emergency");
    expect(badgesFor(parseAnswer(followupRefusedDosageEn)).primary).toBe("out_of_scope");
  });

  it("ranks crisis first, then repaired and fallback", () => {
    expect(badgesFor(parseAnswer(followupCrisisEn)).primary).toBe("crisis");
    expect(badgesFor(parseAnswer(followupRepairedEn)).primary).toBe("safety_edited");
    expect(badgesFor(parseAnswer(followupFallbackEn)).primary).toBe("standard_response");
  });
});
