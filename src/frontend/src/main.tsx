import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { AuthGate } from "./features/auth/AuthGate";
import { I18nProvider } from "./i18n";
import { applyTheme, readStoredTheme } from "./theme";
import "./styles/fonts.css";
import "./styles/global.css";
import "./styles/screening.css";
import "./styles/assistant.css";

// Before the first paint, so a stored dark theme never flashes light.
applyTheme(readStoredTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <I18nProvider>
      <AuthGate>
        <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <App />
        </BrowserRouter>
      </AuthGate>
    </I18nProvider>
  </StrictMode>,
);
