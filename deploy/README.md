# Sharing the app over a network

The app is a **research demo, not a diagnostic device**. Do not put identifiable patient data on it.

Everyone with an account sees the same slides, results and questions, and can delete any uploaded slide. There is no
sign-up: you create the accounts.

Choose one setup:

| | A. Everything in Docker | B. Front door in Docker |
|---|---|---|
| Use it for | A Linux server | A laptop with Docker Desktop and an NVIDIA GPU |
| Runs in Docker | UI, HTTPS, API, AI workers, Ollama | UI and HTTPS only |
| GPU | With the NVIDIA Container Toolkit; otherwise CPU only, much slower | Yes, used directly by the API |

Do not run A and a directly started API on the same data folder at the same time.

## A. Everything in Docker

From this folder:

```bash
docker compose up -d --build                                          # CPU
docker compose -f compose.yaml -f compose.gpu.yaml up -d --build      # NVIDIA GPU (use both files in every command)
```

Install the two language models once. The app never downloads them itself:

```bash
docker compose exec ollama ollama pull qwen2.5:7b-instruct-q4_K_M
docker compose exec ollama ollama pull bge-m3:567m
```

Create an account. The password is asked for twice and needs at least 10 characters:

```bash
docker compose exec api python -m app.auth_cli set alice
```

Open `https://localhost`. Model checkpoints, encoder weights and the knowledge index come from the data folder (`../data` by
default), as in a normal installation.

## B. Front door in Docker, API on this computer

Docker Desktop for Linux cannot use the GPU, so here the API runs as usual, with sign-in on:

```bash
./host-api.sh accounts set alice
./host-api.sh serve
```

If the data folder is somewhere else, put `WSI_DATA=/path/to/data` in front of both commands.

Then, in another terminal, from this folder:

```bash
docker compose -f compose.host-api.yaml up -d --build
```

If the API runs without sign-in, the app refuses every request that comes through the front door. On a Linux server without
Docker Desktop a container cannot reach an API on `127.0.0.1`; use setup A there.

## Settings

Set these in the shell, or in a file named `.env` in this folder (git ignores it).

| Name | Default | Meaning |
|---|---|---|
| `WSI_SITE_ADDRESS` | `localhost` | The name or IP address people type, for example `slides.example.org` or `192.168.1.20` |
| `WSI_BIND` | `127.0.0.1` | `0.0.0.0` lets other computers connect |
| `WSI_DATA` | `../data` | Data folder |
| `WSI_UID`, `WSI_GID` | `1000` | Owner of the data folder (setup A); see `id -u` and `id -g` |
| `WSI_AI_DEVICE` | `cpu`, or `auto` with the GPU file | Where predictions run (setup A) |

Example for a home or office network:

```bash
WSI_SITE_ADDRESS=192.168.1.20 WSI_BIND=0.0.0.0 docker compose up -d
```

**Certificates.** A public domain name that points to this server gets a normal certificate automatically; ports 80 and 443
must be reachable from the internet. For `localhost` or an IP address the front door makes its own, and browsers warn until each
computer trusts its root certificate:

```bash
docker compose cp web:/data/caddy/pki/authorities/local/root.crt .
```

## Accounts

In setup B, use `./host-api.sh accounts` instead of `docker compose exec api python -m app.auth_cli`.

```bash
docker compose exec api python -m app.auth_cli set alice      # create, or change the password
docker compose exec api python -m app.auth_cli remove alice
docker compose exec api python -m app.auth_cli list
```

Changing a password or removing an account signs that person out at once. A session lasts 12 hours. After 5 failed attempts from
one address an account is blocked there for 15 minutes; behind Docker Desktop all visitors share one address.

## Good to know

- Slides are stored unencrypted in the data folder. Back it up, and use disk encryption if you need it.
- The safety log keeps the assistant's questions and answers after a slide is deleted.
- One prediction or answer runs at a time; others wait in the queue.
- Stop with `docker compose down`. Your data, certificates and language models stay.
