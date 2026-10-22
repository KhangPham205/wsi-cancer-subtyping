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

function block(role: string, variant: AnswerBlock["variant"], title = ""): AnswerBlock {
  return {
    block_id: "b00-x",
    type: "callout",
    role,
    owner: "code",
    variant,
    title,
    segments: [{ text: title || role }],
    items: null,
  };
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
  it("moves the emergency callout after the synthetic callout (inline render-order case)", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    // Inline copy of the Task 5 render_order_cases.json synthetic-first case
    // (reconciled on merge per the 15-01 Task 3 read_first note).
    const blocks = [
      block("synthetic", "synthetic", "Synthetic"),
      { ...block("result", null, ""), type: "paragraph" as const, segments: [{ text: "result" }] },
      block("urgent", "emergency", "Seek urgent care"),
    ];
    const hoisted = hoistEmergencyFirst(blocks);
    expect(hoisted.map((entry) => entry.role)).toEqual(["synthetic", "urgent", "result"]);
    expect(warn).toHaveBeenCalledOnce();
    warn.mockRestore();
  });

  it("leaves the insight urgent-symptoms block untouched", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const blocks = [
      { ...block("result", null, ""), type: "paragraph" as const, segments: [{ text: "result" }] },
      block("urgent-symptoms", "emergency", "Urgent symptoms"),
    ];
    expect(hoistEmergencyFirst(blocks)).toBe(blocks);
    expect(warn).not.toHaveBeenCalled();
    warn.mockRestore();
  });

  it("keeps an already-ordered answer identical", () => {
    const blocks = [block("synthetic", "synthetic"), block("urgent", "emergency")];
    expect(hoistEmergencyFirst(blocks)).toBe(blocks);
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
