import { jsonOrThrow, postJson } from "./api";

export interface Session {
  /** False: this deployment has no accounts and everything is open (the local demo). */
  auth_required: boolean;
  username: string | null;
}

export async function fetchSession(): Promise<Session> {
  return jsonOrThrow(await fetch("/api/auth/session"));
}

export async function signIn(username: string, password: string): Promise<Session> {
  return jsonOrThrow(await postJson("/api/auth/login", { username, password }));
}

export async function signOut(): Promise<void> {
  await jsonOrThrow(await postJson("/api/auth/logout", {}));
}
