# ADR draft: slides from the browser, and an optional shared deployment (Phase 23)

Status: draft, no number yet (same reason as the Phase 22 draft). When promoted it supersedes the part of ADR-71 that says "no
authentication; no container". The local single-user demo stays the default and is unchanged.

## Decisions

1. **Uploads live in `data/raw/uploads/`, and only files there can be deleted.** The study cohort and slides placed by hand cannot
   be removed through the API.
2. **The request body is the file** (no multipart, no new dependency). It is written to a hidden name, opened with OpenSlide, then
   renamed. The name travels in a header, because access logs keep URLs and a name may identify a patient.
3. **Delete removes the slide and everything derived from it**, except the append-only safety audit log; the dialog says so. It is
   refused while a job or a stopping worker uses the slide, and an interrupted delete is finished at the next start.
4. **Accounts come from a command line; all accounts share one workspace.** scrypt hashes and server-side sessions use the standard
   library. One ASGI gate protects every route by default; three sign-in paths are the only exceptions.
5. **The front door cannot expose an open app.** It marks its requests, and the API refuses marked requests when sign-in is off.
6. **Ollama stays loopback-only in containers too:** the API container shares Ollama's network instead of relaxing that rule.
7. **Two setups**, because Docker Desktop for Linux cannot use the GPU: all in Docker, or only the HTTPS front door.

## Found on the way

The PDF report never loaded its bundled Noto fonts (`FontConfiguration` was missing); it looked right only where Noto is installed.

## Not done

Resumable upload, per-user ownership or roles, password reset by the user, analysis history. The GPU compose file is only checked for
syntax: no machine with the NVIDIA Container Toolkit was available.
