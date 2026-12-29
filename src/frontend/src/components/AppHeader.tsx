import type { ReactNode } from "react";
import { useAuth } from "../features/auth/AuthGate";
import { LanguageReviewNotice, LanguageToggle, useT } from "../i18n";
import { ThemeToggle } from "./ThemeToggle";

/** The one header of every page: page-specific content on the left, theme and language on the right. */
export function AppHeader({ children }: { children: ReactNode }) {
  const t = useT();
  const { username, signOut } = useAuth();
  return (
    <>
      <header className="app__header">
        {children}
        <div className="app__tools">
          <ThemeToggle />
          <LanguageToggle />
          {username !== null && (
            <>
              <span className="muted app__user" data-testid="signed-in-as">
                {username}
              </span>
              <button type="button" className="theme-toggle" onClick={() => void signOut().catch(() => undefined)}>
                {t("auth.sign_out")}
              </button>
            </>
          )}
        </div>
      </header>
      <LanguageReviewNotice />
    </>
  );
}
