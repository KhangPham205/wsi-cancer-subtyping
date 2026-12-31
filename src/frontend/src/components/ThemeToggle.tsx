import { useState } from "react";
import { useT } from "../i18n";
import { applyTheme, readStoredTheme, storeTheme } from "../theme";
import type { Theme } from "../theme";

/** Header light/dark switch; the label names the theme a press switches to. */
export function ThemeToggle() {
  const t = useT();
  const [theme, setTheme] = useState<Theme>(readStoredTheme);
  const next: Theme = theme === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      className="theme-toggle"
      data-testid="theme-toggle"
      onClick={() => {
        applyTheme(next);
        storeTheme(next);
        setTheme(next);
      }}
    >
      {t(next === "dark" ? "theme.use_dark" : "theme.use_light")}
    </button>
  );
}
