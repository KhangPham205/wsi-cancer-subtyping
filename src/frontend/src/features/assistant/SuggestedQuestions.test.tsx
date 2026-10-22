import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { I18nProvider } from "../../i18n";
import { QuestionInput } from "./QuestionInput";
import { SuggestedQuestions } from "./SuggestedQuestions";
import type { SuggestedQuestion } from "./types";

/**
 * SuggestedQuestions tests (Phase 15, D-25): API order is preserved with
 * the paper's `next_steps`/`tests` first, a click fills the input without
 * sending and records `suggested_key`, any edit drops the key, and VI
 * unverified items carry the marker. The draft plus key state lives in the
 * owner (QAChat, 15-02 Task 3); this file drives the two components through
 * the same contract with a harness.
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const QUESTIONS: SuggestedQuestion[] = [
  { key: "next_steps", text: "What should I do right now?", unverified: false },
  { key: "tests", text: "What tests might the doctor recommend?", unverified: false },
  { key: "reliability", text: "How reliable is this result?", unverified: false },
];

/** Owner-shaped harness: draft plus suggested_key, dropped on any edit. */
function Harness({ questions }: { questions: SuggestedQuestion[] }) {
  const [draft, setDraft] = useState("");
  const [suggestedKey, setSuggestedKey] = useState<string | null>(null);
  const sends: string[] = [];
  return (
    <I18nProvider>
      <SuggestedQuestions
        questions={questions}
        onSelect={(text, key) => {
          setDraft(text);
          setSuggestedKey(key);
        }}
      />
      <QuestionInput
        value={draft}
        onChange={(value) => {
          setDraft(value);
          setSuggestedKey(null);
        }}
        onSubmit={() => {
          sends.push(`${draft}|${suggestedKey ?? ""}`);
        }}
        questionMaxChars={500}
        maxTurns={30}
        turnCount={0}
        locked={false}
        askDisabled={false}
      />
      <output data-testid="harness-key">{suggestedKey ?? ""}</output>
      <output data-testid="harness-sends">{sends.join(";")}</output>
    </I18nProvider>
  );
}

describe("SuggestedQuestions", () => {
  it("preserves API order with the paper questions first", () => {
    render(<Harness questions={QUESTIONS} />);
    const list = screen.getByTestId("suggested-questions");
    const buttons = Array.from(list.querySelectorAll("button"));
    expect(buttons.map((button) => button.getAttribute("data-testid"))).toEqual([
      "suggested-next_steps",
      "suggested-tests",
      "suggested-reliability",
    ]);
  });

  it("fills the input without sending and records suggested_key", () => {
    render(<Harness questions={QUESTIONS} />);
    fireEvent.click(screen.getByTestId("suggested-tests"));
    expect((screen.getByTestId("qa-input") as HTMLInputElement).value).toBe(
      "What tests might the doctor recommend?",
    );
    expect(screen.getByTestId("harness-key").textContent).toBe("tests");
    expect(screen.getByTestId("harness-sends").textContent).toBe("");
  });

  it("drops suggested_key on any edit", () => {
    render(<Harness questions={QUESTIONS} />);
    fireEvent.click(screen.getByTestId("suggested-next_steps"));
    expect(screen.getByTestId("harness-key").textContent).toBe("next_steps");
    fireEvent.change(screen.getByTestId("qa-input"), {
      target: { value: "What should I do right now? Really?" },
    });
    expect(screen.getByTestId("harness-key").textContent).toBe("");
    expect((screen.getByTestId("qa-input") as HTMLInputElement).value).toBe(
      "What should I do right now? Really?",
    );
  });

  it("shows the unverified mark on VI unverified items", () => {
    render(
      <Harness
        questions={[
          { key: "next_steps", text: "Tôi nên làm gì?", unverified: true },
        ]}
      />,
    );
    const button = screen.getByTestId("suggested-next_steps");
    expect(button.querySelector('[data-testid="unverified-marker"]')).not.toBeNull();
  });

  it("renders nothing when the API returns no questions", () => {
    render(<Harness questions={[]} />);
    expect(screen.queryByTestId("suggested-questions")).toBeNull();
  });
});
