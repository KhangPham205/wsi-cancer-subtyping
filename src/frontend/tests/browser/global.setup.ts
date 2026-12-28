/* Browser-level integration global setup (two-backend harness, D-52).
 *
 * Backend A (:8000) + preview A (:4173): a plain synthetic pyramidal WSI, no patch data, no model (the "clean"
 * Playwright project).
 * Backend B (:8001) + preview B (:4174): seeded by scripts/seed_e2e_fixture.py with synthetic slides and
 * synthetic models, which it is allowed to serve (the "seeded" project). Preview B proxies /api to :8001 through
 * WSI_API_PROXY_TARGET (read by vite.config.ts via loadEnv).
 *
 * Every WSI_* directory variable of both backends is pointed under its own temp root, so neither a developer .env
 * value nor the repository's real data/ tree can leak in or be written (R-40). The fixture JSON path is exported as
 * WSI_E2E_FIXTURE_JSON and also written to test-results/e2e-fixture-path.txt as a fallback for workers. */
import { connect } from "node:net";
import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));

const REPO = resolve(__dirname, "../../../..");
const BACKEND = join(REPO, "src/backend");
const FRONTEND = join(REPO, "src/frontend");
const VENV_PY = join(BACKEND, ".venv/bin/python");
const VITE_BIN = join(FRONTEND, "node_modules/.bin/vite");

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

/** Every WSI_* directory variable (wsi_ai.runtime.paths._DIR_ENV_VARS) under `root`, so nothing outside it is used. */
function isolatedDirEnv(root: string, dataDir: string): Record<string, string> {
  return {
    WSI_DATA_DIR: dataDir,
    WSI_PROCESSED_DIR: join(root, "processed"),
    WSI_MODELS_DIR: join(root, "models"),
    WSI_ENCODER_WEIGHTS_DIR: join(root, "encoders"),
    WSI_JOBS_DIR: join(root, "jobs"),
    WSI_EVAL_LOCKS_DIR: join(root, "eval-locks"),
    WSI_SPLITS_DIR: join(root, "splits"),
    WSI_EXPERIMENTS_RUNS_DIR: join(root, "experiments-runs"),
    // Phase 15 (15-03 D-64): the assistant, audit, index and knowledge
    // directories join the isolation set; knowledge starts as a temp copy of
    // the repository tree (read side only, never written back).
    WSI_ASSISTANT_DIR: join(root, "assistant"),
    WSI_AUDIT_DB: join(root, "assistant", "audit.sqlite3"),
    WSI_INDEXES_DIR: join(root, "indexes"),
    WSI_KNOWLEDGE_DIR: join(root, "knowledge"),
  };
}

function rssKb(pid: number | undefined): string {
  if (pid === undefined) return "n/a";
  const out = spawnSync("ps", ["-o", "rss=", "-p", String(pid)], { encoding: "utf8" });
  const value = out.stdout.trim();
  return value === "" ? "n/a" : value;
}

function seedSlides(
  seedArgs: string[],
  fixtureJson: string,
  label: string,
): Promise<void> {
  const seed = spawn(VENV_PY, ["scripts/seed_e2e_fixture.py", ...seedArgs], {
    cwd: BACKEND,
    stdio: ["ignore", "ignore", "inherit"],
  });
  return new Promise<void>((res, rej) => {
    seed.on("close", (c) => (c === 0 ? res() : rej(new Error(`${label} seed exited ${c}`))));
  });
}

function startBackend(port: number, env: Record<string, string>, procs: ChildProcess[]): void {
  procs.push(
    spawn(VENV_PY, ["-m", "uvicorn", "app.main:app", "--port", String(port), "--no-access-log"], {
      cwd: BACKEND,
      env,
      stdio: "ignore",
    }),
  );
}

function startPreview(port: number, proxyTarget: string, procs: ChildProcess[]): void {
  // --port overrides preview.port from the config; WSI_API_PROXY_TARGET selects the proxy target (vite.config.ts).
  procs.push(
    spawn(VITE_BIN, ["preview", "--port", String(port), "--strictPort"], {
      cwd: FRONTEND,
      env: { ...process.env, WSI_API_PROXY_TARGET: proxyTarget },
      stdio: "ignore",
    }),
  );
}

/** Another server on a test port (for example the demo on :8000) would silently answer the tests with real data. */
async function assertPortsFree(ports: number[]): Promise<void> {
  for (const port of ports) {
    for (const host of ["127.0.0.1", "::1"]) {
      const taken = await new Promise<boolean>((res) => {
        const socket = connect({ port, host });
        socket.once("connect", () => (socket.destroy(), res(true)));
        socket.once("error", () => res(false));
      });
      if (taken) throw new Error(`Port ${port} is in use. Stop that server before running the browser tests.`);
    }
  }
}

export default async function globalSetup(): Promise<() => Promise<void>> {
  await assertPortsFree([8000, 8001, 8002, 8003, 4173, 4174, 4175, 4176]);
  const rootA = mkdtempSync(join(tmpdir(), "wsi-browser-"));
  const rootB = mkdtempSync(join(tmpdir(), "wsi-browser-seeded-"));
  const rootC = mkdtempSync(join(tmpdir(), "wsi-browser-llm-offline-"));
  const rootD = mkdtempSync(join(tmpdir(), "wsi-browser-index-missing-"));
  const procs: ChildProcess[] = [];
  const cleanup = (): void => {
    for (const p of procs) {
      try {
        p.kill("SIGKILL");
      } catch {
        /* already dead */
      }
    }
    for (const root of [rootA, rootB, rootC, rootD]) {
      rmSync(root, { recursive: true, force: true });
    }
  };

  try {
    // ---- Backend A: one plain synthetic slide, nothing else.
    const make = spawn(
      VENV_PY,
      ["scripts/make_synthetic_wsi.py", join(rootA, "sample.tif"), "--base", "4096", "--levels", "4"],
      { cwd: BACKEND, stdio: ["ignore", "ignore", "inherit"] },
    );
    await new Promise<void>((res, rej) => {
      make.on("close", (c) => (c === 0 ? res() : rej(new Error(`make_synthetic_wsi exited ${c}`))));
    });

    // Every backend artifact directory is isolated in the temp dir so browser
    // tests never write into the repository's data/ tree.
    const envA = {
      ...process.env,
      ...isolatedDirEnv(rootA, rootA),
      WSI_MAX_OPEN_SLIDES: "4",
      WSI_OLLAMA_HOST: "http://127.0.0.1:9",
    };
    const uvA = spawn(VENV_PY, ["-m", "uvicorn", "app.main:app", "--port", "8000", "--no-access-log"], {
      cwd: BACKEND,
      env: envA,
      stdio: "ignore",
    });
    procs.push(uvA);
    // Run the local vite binary directly (no shell) so kill() signals vite itself,
    // not an intermediate shell that would leave vite holding port 4173.
    const viteA = spawn(VITE_BIN, ["preview", "--port", "4173", "--strictPort"], {
      cwd: FRONTEND,
      stdio: "ignore",
    });
    procs.push(viteA);

    // ---- Backend B: seeded synthetic slides and models.
    const seed = spawn(VENV_PY, ["scripts/seed_e2e_fixture.py", "--root", rootB], {
      cwd: BACKEND,
      stdio: ["ignore", "ignore", "inherit"],
    });
    await new Promise<void>((res, rej) => {
      seed.on("close", (c) => (c === 0 ? res() : rej(new Error(`seed_e2e_fixture exited ${c}`))));
    });
    const fixtureJson = join(rootB, "fixture.json");

    for (const root of [rootB, rootC, rootD]) {
      cpSync(join(REPO, "knowledge"), join(root, "knowledge"), { recursive: true });
    }

    // Phase 15 (15-03 D-64): backend B serves the assistant E2E on the fake
    // provider plus the fixture retriever with the e2e_mixed scenario.
    const envB = {
      ...process.env,
      ...isolatedDirEnv(rootB, join(rootB, "raw")),
      WSI_MAX_OPEN_SLIDES: "4",
      WSI_ALLOW_SYNTHETIC_MODELS: "1",
      WSI_ALLOW_FAKE_LLM: "1",
      WSI_ALLOW_SYNTHETIC_CORPUS: "1",
      WSI_LLM_PROVIDER: "fake",
      WSI_LLM_FAKE_SCENARIO: "e2e_mixed",
      WSI_RETRIEVER: "fixture",
      WSI_ASSISTANT_QUERY_EMBEDDER: "fake",
      WSI_OLLAMA_HOST: "http://127.0.0.1:9",
    };
    const uvB = spawn(VENV_PY, ["-m", "uvicorn", "app.main:app", "--port", "8001", "--no-access-log"], {
      cwd: BACKEND,
      env: envB,
      stdio: "ignore",
    });
    procs.push(uvB);
    // --port overrides preview.port from the config; WSI_API_PROXY_TARGET selects the proxy target (vite.config.ts).
    const viteB = spawn(VITE_BIN, ["preview", "--port", "4174", "--strictPort"], {
      cwd: FRONTEND,
      env: { ...process.env, WSI_API_PROXY_TARGET: "http://localhost:8001" },
      stdio: "ignore",
    });
    procs.push(viteB);

    // ---- Backends C (llm-offline) and D (index-missing): sample only.
    await seedSlides(["--root", rootC, "--only", "sample"], join(rootC, "fixture.json"), "C");
    await seedSlides(["--root", rootD, "--only", "sample"], join(rootD, "fixture.json"), "D");

    // Synthetic models are allowed on C and D, so reason 4 never masks the
    // LLM/index reason under test (D-64).
    const envC = {
      ...process.env,
      ...isolatedDirEnv(rootC, join(rootC, "raw")),
      WSI_MAX_OPEN_SLIDES: "4",
      WSI_ALLOW_SYNTHETIC_MODELS: "1",
      WSI_ALLOW_FAKE_LLM: "1",
      WSI_ALLOW_SYNTHETIC_CORPUS: "1",
      WSI_LLM_PROVIDER: "ollama",
      WSI_OLLAMA_HOST: "http://127.0.0.1:9",
      WSI_RETRIEVER: "fixture",
      WSI_ASSISTANT_QUERY_EMBEDDER: "fake",
    };
    const envD = {
      ...process.env,
      ...isolatedDirEnv(rootD, join(rootD, "raw")),
      WSI_MAX_OPEN_SLIDES: "4",
      WSI_ALLOW_SYNTHETIC_MODELS: "1",
      WSI_ALLOW_FAKE_LLM: "1",
      WSI_ALLOW_SYNTHETIC_CORPUS: "1",
      WSI_LLM_PROVIDER: "fake",
      WSI_LLM_FAKE_SCENARIO: "e2e_mixed",
      WSI_RETRIEVER: "graphrag",
      WSI_ASSISTANT_QUERY_EMBEDDER: "fake",
      WSI_OLLAMA_HOST: "http://127.0.0.1:9",
    };
    const uvC = spawn(VENV_PY, ["-m", "uvicorn", "app.main:app", "--port", "8002", "--no-access-log"], {
      cwd: BACKEND,
      env: envC,
      stdio: "ignore",
    });
    procs.push(uvC);
    const uvD = spawn(VENV_PY, ["-m", "uvicorn", "app.main:app", "--port", "8003", "--no-access-log"], {
      cwd: BACKEND,
      env: envD,
      stdio: "ignore",
    });
    procs.push(uvD);
    startPreview(4175, "http://localhost:8002", procs);
    startPreview(4176, "http://localhost:8003", procs);

    await waitFor("http://localhost:8000/api/health");
    await waitFor("http://localhost:4173/");
    await waitFor("http://localhost:8001/api/health");
    await waitFor("http://localhost:4174/");
    await waitFor("http://localhost:8002/api/health");
    await waitFor("http://localhost:4175/");
    await waitFor("http://localhost:8003/api/health");
    await waitFor("http://localhost:4176/");

    // The seeded specs read the fixture JSON path from the environment; the file is the fallback if the variable
    // does not reach a Playwright worker.
    process.env.WSI_E2E_FIXTURE_JSON = fixtureJson;
    const resultsDir = join(FRONTEND, "test-results");
    mkdirSync(resultsDir, { recursive: true });
    writeFileSync(join(resultsDir, "e2e-fixture-path.txt"), `${fixtureJson}\n`);

    const previewPids = procs.slice(1).map((proc) => proc.pid);
    console.log(
      `[e2e] RSS kB: backend-A=${rssKb(uvA.pid)} preview-A=${rssKb(viteA.pid)} ` +
        `backend-B=${rssKb(uvB.pid)} preview-B=${rssKb(viteB.pid)} ` +
        `backend-C=${rssKb(uvC.pid)} backend-D=${rssKb(uvD.pid)} ` +
        `previews=${previewPids.map((pid) => rssKb(pid)).join("/")}`,
    );
  } catch (e) {
    cleanup();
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
    cleanup();
  };
}
