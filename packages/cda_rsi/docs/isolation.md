# Isolation of LLM-written code

`cda_rsi/isolation.py` (cda_rsi #26, option A, Huan's choice). It is the wall behind the AST
guards (`evolve/guard.py`, `llm_agents/botguard.py`). Those guards are blocklists, and #23 showed
that a blocklist can't be complete. Two kinds of untrusted code run behind it: a Phase 4
candidate's training run (`evolve/sandbox.train`) and a mode 3 bot's child (`llm_agents/seats.BotSeat`).

Status, 2026-12-08: built. The walls are tested under bubblewrap in the cloud container. One
candidate trained for one iteration inside bubblewrap. The WSL2 and Docker plans are unit-tested
only: nothing has run on Huan's PC yet. **The Phase 4 lock is unchanged.**
`REAL_BACKENDS_LOCKED` is still true. Lifting it, and running L3 at all, is Huan's call.

## The walls

| Wall | bwrap / wsl | docker |
|---|---|---|
| Repository, evaluator, installed packages | read-only binds | image, plus the host's checkouts mounted `:ro` at `/opt/src` |
| Writable | the run directory, and a private `/tmp` | the same (`--read-only` root, `--tmpfs /tmp`) |
| Home directory, other files | not mounted (`HOME=/tmp`) | not mounted |
| Network | own namespace: loopback only (Ray needs it) | `--network none` |
| Environment | the #25 allowlist (`--clearenv`, `--setenv`) | the allowlist without host paths (`-e`) |
| PIDs, privileges | own PID namespace, `--cap-drop ALL`, dies with its parent | `--cap-drop ALL`, `no-new-privileges`, `--pids-limit 4096`, user 1000 |
| CPU, memory, file size, wall clock | the shim inside: `python -m cda_rsi.isolation shim` | the shim, and `--memory` |

The shim applies `RLIMIT_CPU`, `RLIMIT_AS` and `RLIMIT_FSIZE`, then runs the command in its own
session and kills the group at `wall_s` (exit 124). The limits are applied inside the sandbox,
so a Windows host needs no `preexec_fn`. The `process` backend still refuses to start on Windows
(#36). A writable path that contains the `cda_rsi` package is refused before anything starts.

The score never comes from inside. The loop's own process scores the checkpoint with the
frozen evaluator, and it checks the evaluator digest it pinned at `init` before and after each
evaluation (#25).

## Backends

| `backend` | Host | Needs |
|---|---|---|
| `process` (default) | Linux, macOS | nothing. Rlimits only, so **not enough for a real LLM** |
| `bwrap` | Linux | `apt install bubblewrap`, and user namespaces |
| `wsl` | Windows | WSL2, bubblewrap in the distribution, and a Linux venv there (`python`) |
| `docker` | any | Docker (Desktop on Windows) and the image from `docker/sandbox.Dockerfile` |

Settings (`isolation.DEFAULTS`):

| Key | Default | |
|---|---|---|
| `backend` | `process` | one of the above |
| `bwrap` | `bwrap` | the binary (inside WSL for `wsl`) |
| `distro` | `""` | `wsl`: the distribution, `""` = the default one |
| `python` | `""` | `wsl`: required, the WSL venv's interpreter; `docker`: `python` in the image |
| `image`, `docker` | `cda-rsi-sandbox`, `docker` | `docker` only |
| `ro_paths` | `[]` | extra read-only paths (a `wsl` path is given as WSL names it) |
| `gpu` | false | `docker --gpus all`; bwrap binds the host `/dev` (and `/usr/lib/wsl` under WSL) |
| `shm_gb` | 2 | `docker --shm-size`, for Ray's object store |

Where they go:

- **Phase 4:** the loop setting `limits.isolation`, for example
  `phase4 init ... --set 'limits={"isolation": {"backend": "bwrap"}}'`, or the same key in the
  state's settings.
- **Bots:** the `llm_agents` setting `bot.isolation`.

Once the lock is lifted, `Loop` refuses a real mutator or architect while `limits.isolation` is
`process` (`IsolationRequired`, exit 4). Scripted backends and injected `evaluate_fn`s need no
isolation.

## Check a machine

```bash
python -m cda_rsi.isolation check --backend bwrap
python -m cda_rsi.isolation check --backend docker
python -m cda_rsi.isolation check --backend wsl --settings '{"python": "/home/<you>/rsi/bin/python"}'
```

`check` starts the sandbox and runs `probe` inside it. The probe tries to write
`FROZEN.sha256`, an evaluator file and `isolation.py`, read a secret file outside the run
directory, see a token in the environment, and connect to 1.1.1.1:443. It also checks that it
*can* write the run directory and bind the loopback. It prints each wall and exits 0 only if
all of them held. Run it once on each machine before the first isolated run.

## Windows (Huan's PC)

There are two routes. Both leave the Windows venv as it is.

**WSL2 + bubblewrap** (lighter, and uses the GPU through WSL):

```bash
# in the WSL distribution (Ubuntu):
sudo apt install bubblewrap python3.12-venv
python3.12 -m venv ~/rsi && . ~/rsi/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.13,<3"
pip install -r /mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction/requirements.txt \
    -e /mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction \
    -e /mnt/c/Users/User/Documents/Code/GitHub/gym_CDA/gym-continuousDoubleAuction/packages/cda_rsi
```

Then set `{"backend": "wsl", "python": "/home/<you>/rsi/bin/python"}`. The sandbox binds that venv
and both checkouts read-only. Windows paths (`C:\...`) become `/mnt/c/...` inside.

**Docker Desktop** (WSL2 engine): build from the `gym-continuousDoubleAuction` checkout:

```bash
docker build -f packages/cda_rsi/docker/sandbox.Dockerfile -t cda-rsi-sandbox --build-arg GYM_CDA_DIR=. --build-arg CDA_RSI_DIR=packages/cda_rsi .
```

Then set `{"backend": "docker"}`. The host's checkouts are mounted over the image's copies, so a
source change needs no rebuild. A dependency change does.

## What is not covered

- **Reading.** A candidate can read the repository, including the panel's sealed test split.
  It cannot change them, and the evaluator scores outside the sandbox. Hiding the split would
  need a separate copy of the repository without it.
- **Kernel or container escapes.** A bug in bubblewrap, the kernel or Docker would break the
  walls. They are the boundary #26 chose, not a VM.
- **Mode 1 and 2 children.** These run code from this repository and only send model text to
  it, and they need the host's loopback to reach the local model server. They stay in the
  process sandbox.
