import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AppHeader } from "../../components/AppHeader";
import { fetchSlides } from "../../services/api";
import { AuthGate, SESSION_CHECK_MS } from "./AuthGate";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const refusal = (code: string, status = 401) => json({ error: { code, detail: "server text" } }, status);

let session: unknown;
let login: () => Response;

beforeEach(() => {
  session = { auth_required: true, username: null };
  login = () => json({ auth_required: true, username: "alice" });
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    if (url === "/api/auth/session") return json(session);
    if (url === "/api/auth/login") return login();
    if (url === "/api/auth/logout") return json({ auth_required: true, username: null });
    return refusal("not_signed_in");
  }));
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const show = () => render(<AuthGate><AppHeader>the app</AppHeader></AuthGate>);

async function signInAs(password = "secret password") {
  fireEvent.change(await screen.findByLabelText("Username"), { target: { value: "alice" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("AuthGate", () => {
  it("shows the app directly when the server has no accounts", async () => {
    session = { auth_required: false, username: null };
    show();
    expect(await screen.findByText("the app")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });

  it("signs in, names the user and signs out", async () => {
    show();
    await signInAs();
    expect(await screen.findByText("the app")).toBeInTheDocument();
    expect(screen.getByTestId("signed-in-as")).toHaveTextContent("alice");
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByTestId("login-page")).toBeInTheDocument();
    expect(screen.queryByText("the app")).not.toBeInTheDocument();
  });

  it("explains a refused sign-in and clears the password only", async () => {
    login = () => refusal("invalid_credentials");
    show();
    await signInAs();
    expect(await screen.findByRole("alert")).toHaveTextContent("The username or password is not correct.");
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(screen.getByLabelText("Password")).toHaveFocus();
    expect(screen.getByLabelText("Username")).toHaveValue("alice");
    login = () => refusal("too_many_attempts", 429);
    await signInAs();
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Wait 15 minutes"));
  });

  it("goes to the sign-in page when any request finds the session gone", async () => {
    session = { auth_required: true, username: "alice" };
    show();
    await screen.findByText("the app");
    await act(async () => void (await fetchSlides().catch(() => undefined)));
    expect(screen.getByTestId("login-page")).toHaveTextContent("Your session has ended");
  });

  it("notices an ended session without any request", async () => {
    vi.useFakeTimers();
    session = { auth_required: true, username: "alice" };
    show();
    await act(async () => void (await vi.advanceTimersByTimeAsync(0)));
    session = { auth_required: true, username: null };
    await act(async () => void (await vi.advanceTimersByTimeAsync(SESSION_CHECK_MS)));
    expect(screen.getByTestId("login-page")).toBeInTheDocument();
  });

  it("still shows the app, which reports the problem, when the check fails", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("offline"))));
    show();
    expect(await screen.findByText("the app")).toBeInTheDocument();
  });
});
