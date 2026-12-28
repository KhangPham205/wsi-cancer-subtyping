import type { ReactNode } from "react";
import { LanguageReviewNotice, LanguageToggle } from "../i18n";
import { ThemeToggle } from "./ThemeToggle";

/** The one header of every page: page-specific content on the left, theme and language on the right. */
export function AppHeader({ children }: { children: ReactNode }) {
  return (
    <>
      <header className="app__header">
        {children}
        <div className="app__tools">
          <ThemeToggle />
          <LanguageToggle />
        </div>
      </header>
      <LanguageReviewNotice />
    </>
  );
}
