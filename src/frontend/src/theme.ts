export type Theme = "light" | "dark";

/** localStorage key holding the chosen theme. Light is the default whatever the OS prefers (Phase 22 decision). */
export const THEME_STORAGE_KEY = "wsi.theme";

/** Stored theme; any storage failure or unknown value yields light. */
export function readStoredTheme(): Theme {
  try {
    return window.localStorage.getItem(THEME_STORAGE_KEY) === "dark" ? "dark" : "light";
  } catch {
    return "light";
  }
}

/** Put the theme on `<html data-theme>`, where the tokens in styles/global.css read it. */
export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
}

export function storeTheme(theme: Theme): void {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // Persistence is best effort; the applied theme still holds until reload.
  }
}
