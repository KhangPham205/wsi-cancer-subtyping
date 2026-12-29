import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { SIGNED_OUT_EVENT } from "../../services/api";
import { fetchSession, signOut } from "../../services/authApi";
import type { Session } from "../../services/authApi";
import { LoginPage } from "./LoginPage";

/** How often an open page checks that its session still exists: tiles alone would fail without an explanation. */
export const SESSION_CHECK_MS = 5 * 60 * 1000;

interface AuthContextValue {
  /** null when nobody is signed in, or this deployment has no accounts. */
  username: string | null;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue>({ username: null, signOut: async () => undefined });

export function useAuth(): AuthContextValue {
  return useContext(AuthContext);
}

/**
 * Shows the sign-in page instead of the app when the server asks for one. The server enforces access; this only decides
 * what to show. If the check itself fails, the app is shown and reports the connection problem as usual.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | "checking" | "unknown">("checking");
  const [ended, setEnded] = useState(false);

  const endSession = useCallback(() => {
    setEnded(true);
    setSession({ auth_required: true, username: null });
  }, []);

  useEffect(() => {
    let left = false;
    fetchSession()
      .then((s) => !left && setSession(s))
      .catch(() => !left && setSession("unknown"));
    window.addEventListener(SIGNED_OUT_EVENT, endSession);
    return () => {
      left = true;
      window.removeEventListener(SIGNED_OUT_EVENT, endSession);
    };
  }, [endSession]);

  const username = typeof session === "object" ? session.username : null;
  useEffect(() => {
    if (username === null) return;
    const timer = setInterval(() => {
      fetchSession()
        .then((s) => {
          if (s.auth_required && s.username === null) endSession();
        })
        .catch(() => undefined);
    }, SESSION_CHECK_MS);
    return () => clearInterval(timer);
  }, [username, endSession]);

  const value = useMemo<AuthContextValue>(
    () => ({
      username,
      signOut: async () => {
        await signOut();
        setEnded(false);
        setSession({ auth_required: true, username: null });
      },
    }),
    [username],
  );

  if (session === "checking") return null;
  if (session !== "unknown" && session.auth_required && session.username === null) {
    return <LoginPage ended={ended} onSignedIn={setSession} />;
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
