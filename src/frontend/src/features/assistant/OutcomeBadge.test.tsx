import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { badgesFor } from "./answerModel";
import type { Answer } from "./types";
import { OutcomeBadge } from "./OutcomeBadge";
import { parseAnswer } from "./parseAnswer";
import followupCrisisEn from "./__fixtures__/answers/followup_crisis_en.json";
import followupFallbackEn from "./__fixtures__/answers/followup_fallback_en.json";
import followupRefusedDosageEn from "./__fixtures__/answers/followup_refused_dosage_en.json";
import followupRepairedEn from "./__fixtures__/answers/followup_repaired_en.json";
import followupUrgentEn from "./__fixtures__/answers/followup_urgent_en.json";
import insightGeneratedEn from "./__fixtures__/answers/insight_generated_en.json";

/**
 * OutcomeBadge tests (Phase 15, D-28): every badge pairs its colour class
 * with the backend `badges.*` label plus description, and a repaired turn
 * expands into the backend rule-message list with the documented fallback.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const TEXTS: Record<string, string> = {
  "badges.safety_edited.label": "Safety-edited",
  "badges.safety_edited.description": "The safety filter edited the wording. Removed text is never shown.",
  "badges.standard_response.label": "Standard response",
  "badges.standard_response.description": "Answered from retrieved evidence without model generation.",
  "badges.out_of_scope.label": "Out of scope",
  "badges.out_of_scope.description": "This question is outside what the assistant can answer.",
  "badges.emergency.label": "Emergency",
  "badges.emergency.description": "This may be urgent — seek care promptly.",
  "badges.crisis.label": "Crisis",
  "badges.crisis.description": "You deserve support — contact emergency services or a crisis helpline now.",
  "badges.synthetic.label": "Synthetic",
  "badges.synthetic.description": "Produced with test doubles — not a real prediction.",
  "rule_messages.dose": "A sentence about medication amounts was removed for safety.",
};

function renderBadge(fixture: unknown) {
  const answer = parseAnswer(fixture) as Answer;
  render(
    <I18nProvider>
      <OutcomeBadge badges={badgesFor(answer)} texts={TEXTS} answer={answer} />
    </I18nProvider>,
  );
  return answer;
}

describe("OutcomeBadge", () => {
  it("pairs every badge colour with its backend label plus description", () => {
    const cases: Array<[unknown, string, string]> = [
      [followupCrisisEn, "crisis", "outcome-badge--crisis"],
      [followupUrgentEn, "emergency", "outcome-badge--emergency"],
      [followupRefusedDosageEn, "out_of_scope", "outcome-badge--out_of_scope"],
      [followupRepairedEn, "safety_edited", "outcome-badge--safety_edited"],
      [followupFallbackEn, "standard_response", "outcome-badge--standard_response"],
    ];
    for (const [fixture, key, colour] of cases) {
      renderBadge(fixture);
      const chip = screen.getByTestId(`outcome-badge-${key}`);
      expect(chip.className).toContain(colour);
      expect(chip.textContent).toContain(TEXTS[`badges.${key}.label`] as string);
      expect(chip.textContent).toContain(TEXTS[`badges.${key}.description`] as string);
      cleanup();
    }
  });

  it("renders no badge for a clean generated answer", () => {
    renderBadge(insightGeneratedEn);
    expect(screen.queryByTestId("outcome-badges")).toBeNull();
  });

  it("expands repaired turns into message_key texts", () => {
    // dose_replaced is not a backend rule_messages key, so the expander
    // falls back to the safety_edited description (D-28).
    renderBadge(followupRepairedEn);
    const rules = screen.getByTestId("outcome-badge-rules");
    expect(rules.textContent).toContain(
      "The safety filter edited the wording. Removed text is never shown.",
    );
    expect(rules.querySelector("ul")).not.toBeNull();
  });

  it("lists known rule keys verbatim from the backend table", () => {
    const answer = parseAnswer(followupRepairedEn) as Answer;
    const known = {
      ...answer,
      safety: {
        ...answer.safety,
        rules_applied: [
          { rule_id: "R-DOSE-01", action: "removed", section: "answer", message_key: "rule_messages.dose" },
        ],
      },
    } as Answer;
    render(
      <I18nProvider>
        <OutcomeBadge badges={badgesFor(answer)} texts={TEXTS} answer={known} />
      </I18nProvider>,
    );
    expect(screen.getByTestId("outcome-badge-rules").textContent).toContain(
      "A sentence about medication amounts was removed for safety.",
    );
  });

  it("opens the rule list on click", () => {
    renderBadge(followupRepairedEn);
    const details = screen.getByTestId("outcome-badge-rules") as HTMLDetailsElement;
    expect(details.open).toBe(false);
    fireEvent.click(details.querySelector("summary") as HTMLElement);
    expect(details.open).toBe(true);
  });
});
