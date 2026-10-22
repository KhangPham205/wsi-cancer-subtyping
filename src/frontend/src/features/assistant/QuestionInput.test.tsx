import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nProvider } from "../../i18n";
import { nfcLength, QuestionInput } from "./QuestionInput";

/**
 * QuestionInput tests (Phase 15, D-26): the NFC counter matches the API
 * measure, over-long pastes show `qa.question_too_long` instead of being
 * clipped, Ask gating follows empty/over-limit/locked/limit states, and
 * limits come from the caller's props (the conversation response).
 */

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderInput(over: Partial<Parameters<typeof QuestionInput>[0]> = {}) {
  const onChange = vi.fn();
  const onSubmit = vi.fn();
  render(
    <I18nProvider>
      <QuestionInput
        value=""
        onChange={onChange}
        onSubmit={onSubmit}
        questionMaxChars={500}
        maxTurns={30}
        turnCount={0}
        locked={false}
        askDisabled={false}
        {...over}
      />
    </I18nProvider>,
  );
  return { onChange, onSubmit };
}

describe("QuestionInput", () => {
  it("counts an NFD paste as its NFC length", () => {
    // "e" + combining acute normalises to one code point.
    expect(nfcLength("é")).toBe(1);
    expect(nfcLength("é".normalize("NFD"))).toBe(1);
    renderInput({ value: "é".normalize("NFD") });
    expect(screen.getByTestId("qa-counter").textContent).toContain("1 / 500");
  });

  it("blocks an over-long paste with the error and disables Ask without clipping", () => {
    const value = "x".repeat(501);
    const { onSubmit } = renderInput({ value });
    const field = screen.getByTestId("qa-input") as HTMLInputElement;
    expect(field.value).toHaveLength(501);
    expect(field.hasAttribute("maxlength")).toBe(false);
    expect(screen.getByTestId("qa-too-long")).toBeDefined();
    expect(screen.getByTestId("qa-counter").className).toContain("qa-counter--over");
    const ask = screen.getByTestId("qa-ask") as HTMLButtonElement;
    expect(ask.disabled).toBe(true);
    fireEvent.click(ask);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("disables Ask on an empty question", () => {
    renderInput({ value: "   " });
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByTestId("qa-too-long")).toBeNull();
  });

  it("disables Ask while locked and at the turn limit", () => {
    const { unmount } = render(
      <I18nProvider>
        <QuestionInput
          value="A short question?"
          onChange={() => {}}
          onSubmit={() => {}}
          questionMaxChars={500}
          maxTurns={30}
          turnCount={3}
          locked
          askDisabled={false}
        />
      </I18nProvider>,
    );
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
    unmount();
    render(
      <I18nProvider>
        <QuestionInput
          value="A short question?"
          onChange={() => {}}
          onSubmit={() => {}}
          questionMaxChars={500}
          maxTurns={30}
          turnCount={30}
          locked={false}
          askDisabled={false}
        />
      </I18nProvider>,
    );
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
  });

  it("takes its limits from the conversation props", () => {
    renderInput({ value: "x".repeat(101), questionMaxChars: 100, maxTurns: 5, turnCount: 5 });
    expect(screen.getByTestId("qa-counter").textContent).toContain("101 / 100");
    expect(screen.getByTestId("qa-too-long")).toBeDefined();
    expect((screen.getByTestId("qa-ask") as HTMLButtonElement).disabled).toBe(true);
  });

  it("enables Ask for a valid question and submits on click", () => {
    const { onSubmit } = renderInput({ value: "What should I do right now?" });
    const ask = screen.getByTestId("qa-ask") as HTMLButtonElement;
    expect(ask.disabled).toBe(false);
    fireEvent.click(ask);
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });
});
