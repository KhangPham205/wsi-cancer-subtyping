import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { AppHeader } from "../../components/AppHeader";
import { useT } from "../../i18n";
import { ApiError } from "../../services/api";
import { signIn } from "../../services/authApi";
import type { Session } from "../../services/authApi";

const ERROR_KEYS = {
  invalid_credentials: "auth.error.invalid_credentials",
  too_many_attempts: "auth.error.too_many_attempts",
} as const;

export function LoginPage({ ended, onSignedIn }: { ended: boolean; onSignedIn: (session: Session) => void }) {
  const t = useT();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const first = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    document.title = t("auth.heading");
  }, [t]);
  useEffect(() => first.current?.focus(), []);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    signIn(username, password)
      .then(onSignedIn)
      .catch((e: unknown) => {
        const key = e instanceof ApiError ? ERROR_KEYS[e.code as keyof typeof ERROR_KEYS] : undefined;
        setError(t(key ?? "auth.error.unavailable"));
        setPassword("");
        setBusy(false);
        passwordRef.current?.focus();
      });
  };

  return (
    <div className="app">
      <AppHeader>
        <span className="app__brand">{t("app.title")}</span>
      </AppHeader>
      <main className="page" data-testid="login-page">
        <form className="login" onSubmit={submit}>
          <h1>{t("auth.heading")}</h1>
          <p className="muted">{t(ended ? "auth.ended" : "auth.intro")}</p>
          <label>
            {t("auth.username")}
            <input
              ref={first}
              name="username"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              required
              maxLength={64}
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
          </label>
          <label>
            {t("auth.password")}
            <input
              ref={passwordRef}
              name="password"
              type="password"
              autoComplete="current-password"
              required
              maxLength={1024}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {error !== null && (
            <p className="error" role="alert" data-testid="login-error">
              {error}
            </p>
          )}
          <button type="submit" className="processing-btn processing-btn--active" disabled={busy}>
            {t(busy ? "auth.signing_in" : "auth.sign_in")}
          </button>
        </form>
      </main>
    </div>
  );
}
