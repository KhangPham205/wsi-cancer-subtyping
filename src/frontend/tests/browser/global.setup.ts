/* Browser-level integration global setup.
 * Generates a synthetic pyramidal WSI, spawns the FastAPI backend (uvicorn) and
 * the Vite preview server, waits for both to become reachable, and returns a
 * teardown function that kills them. */
import { spawn, type ChildProcess } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));

const REPO = resolve(__dirname, "../../../..");
const BACKEND = join(REPO, "src/backend");
const FRONTEND = join(REPO, "src/frontend");
const VENV_PY = join(BACKEND, ".venv/bin/python");

async function waitFor(url: string, timeoutMs = 40_000): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const r = await fetch(url);
      if (r.ok) return;
    } catch {
      /* not ready yet */
    }
    await sleep(300);
  }
  throw new Error(`Timed out waiting for ${url}`);
}

export default async function globalSetup(): Promise<() => Promise<void>> {
  const dataDir = mkdtempSync(join(tmpdir(), "wsi-browser-"));

  const make = spawn(
    VENV_PY,
    ["scripts/make_synthetic_wsi.py", join(dataDir, "sample.tif"), "--base", "4096", "--levels", "4"],
    { cwd: BACKEND, stdio: ["ignore", "ignore", "inherit"] },
  );
  await new Promise<void>((res, rej) => {
    make.on("close", (c) => (c === 0 ? res() : rej(new Error(`make_synthetic_wsi exited ${c}`))));
  });

  // Every backend artifact directory is isolated in the temp dir so browser
  // tests never write into the repository's data/ tree.
  const env = {
    ...process.env,
    WSI_DATA_DIR: dataDir,
    WSI_PROCESSED_DIR: join(dataDir, "processed"),
    WSI_JOBS_DIR: join(dataDir, "jobs"),
    WSI_MODELS_DIR: join(dataDir, "models"),
    WSI_ENCODER_WEIGHTS_DIR: join(dataDir, "encoders"),
    WSI_MAX_OPEN_SLIDES: "4",
    WSI_OLLAMA_HOST: "http://127.0.0.1:9",
  };
  const uv = spawn(
    VENV_PY,
    ["-m", "uvicorn", "app.main:app", "--port", "8000", "--no-access-log"],
    { cwd: BACKEND, env, stdio: "ignore" },
  );
  // Run the local vite binary directly (no shell) so kill() signals vite itself,
  // not an intermediate shell that would leave vite holding port 4173.
  const vite = spawn(
    join(FRONTEND, "node_modules/.bin/vite"),
    ["preview", "--port", "4173", "--strictPort"],
    { cwd: FRONTEND, stdio: "ignore" },
  );

  const procs: ChildProcess[] = [uv, vite];
  try {
    await waitFor("http://localhost:8000/api/health");
    await waitFor("http://localhost:4173/");
  } catch (e) {
    for (const p of procs) p.kill("SIGKILL");
    rmSync(dataDir, { recursive: true, force: true });
    throw e;
  }

  return async () => {
    for (const p of procs) {
      try {
        p.kill("SIGTERM");
      } catch {
        /* already dead */
      }
    }
    await sleep(500);
    rmSync(dataDir, { recursive: true, force: true });
  };
};
