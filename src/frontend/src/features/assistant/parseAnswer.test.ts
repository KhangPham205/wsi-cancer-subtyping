import { describe, expect, it } from "vitest";
import { ApiError } from "../../services/api";
import { parseAnswer } from "./parseAnswer";
import attributionMixVi from "./__fixtures__/answers/attribution_mix_vi.json";
import followupCrisisEn from "./__fixtures__/answers/followup_crisis_en.json";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";
import followupRefusedDosageEn from "./__fixtures__/answers/followup_refused_dosage_en.json";
import followupRepairedEn from "./__fixtures__/answers/followup_repaired_en.json";
import followupUrgentEn from "./__fixtures__/answers/followup_urgent_en.json";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";
import insightGeneratedViFromEn from "./__fixtures__/answers/insight_generated_vi_from_en.json";
import insightSyntheticEn from "./__fixtures__/answers/insight_synthetic_en.json";
import xss from "./__fixtures__/answers/xss.json";
import xssExtraFields from "./__fixtures__/answers/xss_extra_fields.json";

const EVERY_FIXTURE = [
  insightGeneratedEn,
  insightGeneratedViFromEn,
  followupRepairedEn,
  followupFallbackEn,
  followupRefusedDosageEn,
  followupUrgentEn,
  followupCrisisEn,
  insightSyntheticEn,
  attributionMixVi,
  xss,
];

function invalid(block: () => unknown): ApiError {
  try {
    block();
  } catch (error: unknown) {
    expect(error).toBeInstanceOf(ApiError);
    return error as ApiError;
  }
  throw new Error("expected parseAnswer to throw");
}

describe("parseAnswer", () => {
  it("accepts every D-06 fixture", () => {
    for (const fixture of EVERY_FIXTURE) {
      const answer = parseAnswer(fixture);
      expect(answer.schema_version).toBe("answer/1.0");
      expect(answer.blocks.length).toBeGreaterThan(0);
    }
  });

  it("drops raw_output_text and matched_excerpt (xss_extra_fields still parses)", () => {
    const answer = parseAnswer(xssExtraFields);
    expect(answer.answer_id).toBe("ans_aaaaaaaaaaaaaaaa");
    expect("raw_output_text" in answer).toBe(false);
    expect("matched_excerpt" in answer).toBe(false);
    expect(answer.blocks[0].segments?.[0]).toEqual({
      text: "An image tag <img src=x onerror=alert(1)> renders as text, never as HTML.",
    });
  });

  it("maps non-https url and licence.url to null", () => {
    const answer = parseAnswer(xss);
    expect(answer.evidence[0].url).toBeNull();
    expect(answer.evidence[0].licence.url).toBeNull();
    const https = parseAnswer({
      ...structuredClone(xss),
      evidence: [{ ...xss.evidence[0], url: "https://example.com/a" }],
    });
    expect(https.evidence[0].url).toBe("https://example.com/a");
  });

  it("throws invalid_answer status 0 on unknown segment kind", () => {
    const bad = structuredClone(insightGeneratedEn) as unknown as Record<string, unknown>;
    const blocks = bad.blocks as Record<string, unknown>[];
    blocks[1] = { ...blocks[1], segments: [{ image: "https://example.com/x.png" }] };
    const failure = invalid(() => parseAnswer(bad));
    expect(failure.code).toBe("invalid_answer");
    expect(failure.status).toBe(0);
  });

  it("throws invalid_answer status 0 on unknown block type", () => {
    const bad = structuredClone(insightGeneratedEn) as unknown as Record<string, unknown>;
    const blocks = bad.blocks as Record<string, unknown>[];
    blocks[1] = { ...blocks[1], type: "table" };
    const failure = invalid(() => parseAnswer(bad));
    expect(failure.code).toBe("invalid_answer");
    expect(failure.status).toBe(0);
  });

  it("throws invalid_answer status 0 on unknown variant", () => {
    const bad = structuredClone(insightGeneratedEn) as unknown as Record<string, unknown>;
    const blocks = bad.blocks as Record<string, unknown>[];
    blocks[1] = { ...blocks[1], variant: "alert" };
    const failure = invalid(() => parseAnswer(bad));
    expect(failure.code).toBe("invalid_answer");
    expect(failure.status).toBe(0);
  });

  it("throws invalid_answer on a wrong outcome_detail row", () => {
    const bad = structuredClone(insightGeneratedEn) as unknown as Record<string, unknown>;
    bad.outcome_detail = "urgent_template";
    const failure = invalid(() => parseAnswer(bad));
    expect(failure.code).toBe("invalid_answer");
  });

  it("keeps the withheld-snippet discipline of attribution_mix_vi", () => {
    const answer = parseAnswer(attributionMixVi);
    expect(answer.evidence).toHaveLength(3);
    expect(answer.evidence[2].snippet).toBeNull();
    expect(answer.evidence[2].snippet_withheld).toBe("grounding_only");
    expect(answer.evidence[2].attribution.citation).toContain("National Health Service");
  });
});
