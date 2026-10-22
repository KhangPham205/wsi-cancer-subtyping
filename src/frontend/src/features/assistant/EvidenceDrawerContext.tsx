import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import type { Answer } from "./types";

/**
 * Evidence drawer state (Phase 15, D-18): which answer and item the drawer
 * shows, plus the invoking chip for focus return. The provider wraps
 * `.app__body` in `App.tsx` (Task 4); chips and source lists only call
 * `openEvidence`.
 */
export interface OpenEvidenceArgs {
  answerKey: string;
  n: number;
  answer: Answer;
  /** The invoking chip element; focus returns here on Esc/close. */
  invoker: HTMLElement | null;
}

export interface EvidenceDrawerState {
  open: boolean;
  answerKey: string | null;
  n: number;
  answer: Answer | null;
  invoker: HTMLElement | null;
}

interface EvidenceDrawerContextValue {
  state: EvidenceDrawerState;
  openEvidence: (args: OpenEvidenceArgs) => void;
  closeEvidence: () => void;
}

const EvidenceDrawerContext = createContext<EvidenceDrawerContextValue | null>(null);

const CLOSED: EvidenceDrawerState = { open: false, answerKey: null, n: 0, answer: null, invoker: null };

export function EvidenceDrawerProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<EvidenceDrawerState>(CLOSED);
  const openEvidence = useCallback((args: OpenEvidenceArgs) => {
    setState({ open: true, answerKey: args.answerKey, n: args.n, answer: args.answer, invoker: args.invoker });
  }, []);
  const closeEvidence = useCallback(() => {
    setState(CLOSED);
  }, []);
  const value = useMemo(() => ({ state, openEvidence, closeEvidence }), [state, openEvidence, closeEvidence]);
  return <EvidenceDrawerContext.Provider value={value}>{children}</EvidenceDrawerContext.Provider>;
}

/** The drawer state plus `openEvidence`; throws outside the provider. */
export function useEvidenceDrawer(): EvidenceDrawerContextValue {
  const value = useContext(EvidenceDrawerContext);
  if (value === null) {
    throw new Error("useEvidenceDrawer must be used inside EvidenceDrawerProvider.");
  }
  return value;
}
