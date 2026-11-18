# AI studio (TOSSI RAN): handover

What was added on 2026-11-15 to give TOSSI RAN › AI studio its three tabs, **Datalake**, **ML model training** and
**Simulation**, modelled on Open-AIRAN-Testbed's AI Studio, Data Lake and simulation-to-dataset flow. It also covers
what was deployed to the platform on this server, what is committed and what is not, and what is left to do.

Read this before touching any of the files below. The general testbed rules are in `~/kriish/upstream/skill.md`.

## Contents

1. [Summary](#1-summary)
2. [State of each repo: commits and uncommitted changes](#2-state-of-each-repo-commits-and-uncommitted-changes)
3. [How it works](#3-how-it-works)
4. [Changes, file by file](#4-changes-file-by-file)
5. [APIs](#5-apis)
6. [Data formats](#6-data-formats)
7. [The AI-RAN stacks](#7-the-ai-ran-stacks)
8. [What runs on the platform now](#8-what-runs-on-the-platform-now)
9. [Tests and checks](#9-tests-and-checks)
10. [Gotchas](#10-gotchas)
11. [Not done yet](#11-not-done-yet)
12. [Proposed commits](#12-proposed-commits)
13. [Images not on Docker Hub yet](#13-images-not-on-docker-hub-yet)
14. [Review fixes (2026-11-15, evening)](#14-review-fixes-2026-11-15-evening)

---

## 1. Summary

| Tab | What it does | Backend |
|---|---|---|
| Datalake | Lists every dataset the RAN runs left behind (the DU's ML loggers' CSVs, ISAC `.npz`, simulation files): preview, download, keep (never pruned), delete run | `nms185/frontend/live/ran-ai.mjs` over the runs `ran-logs.mjs` already saves; isac-sim for the simulation side |
| ML model training | Pick datasets and train an AI-RAN model as a Kubernetes Job of the new `tossi-ran-ml` image; models with held-out metrics, upload, benchmarks, **Use on stack** (shadow / closed loop); an **ML agent** chat; the job log | RAN deploy agent (`tossi-ran-helm/agent/ran_agent.py`): `/api/deploy/ml/...`, `/api/deploy/agent/ml` |
| Simulation | Export a scene's Sionna channel, run an AI-RAN stack (CU + DU + UEs) over the gNB → UE link, record DU metrics beside the link's numbers | isac-sim `app/ai_ran.py` + `comm_live_channel.py`; the RAN deploy agent deploys the stack |

New stacks: `ai-ran-bsr`, `ai-ran-csi`, `ai-ran-mcs` (Deploy › TossiRAN, AI-RAN row of the picker).
New image: `docker.io/adityagairola23/tossi-ran-ml:0.1.0-ba333` (built locally, **not pushed**: §13 lists every
image still to push).

Decisions the user made (2026-11-15):
- training runs as a Kubernetes Job on a new image, not on bare metal like upstream's `make train` over SSH;
- v1 covers BSR periodicity, predictive CSI and UL MCS (models under 1 MB, so a ConfigMap carries them); Slice-ML is
  deferred (9 MB models);
- the ML agent is a profile of the RAN deploy agent's existing chat;
- Simulation reuses the already ported Sionna twin (skyline screens + isac-sim) and adds the path from simulation to
  data lake.

---

## 2. State of each repo: commits and uncommitted changes

**Nothing in this work was committed by this session.** Part of it was committed by another session that ran at the
same time (see tossi-ran-helm below).

### tossi-ran-helm (`~/kriish/upstream/tossi-ran-helm`, branch `main`)

| What | State |
|---|---|
| DU chart: `configOverlay`, `extraVolumes`, `extraVolumeMounts`; `ci/ml-values.yaml`; repackaged `tossi-ran-rfsim-testbed/charts/tossi-ran-du-0.1.0.tgz` | **Committed in `cf9b20e`** ("NTN stacks tested on 26.10: ntn-pos fixed, …", author kriish) by the other session, which committed the whole working tree including these changes |
| `agent/ran_agent.py`, `agent/stacks.yaml`, `agent/test_agent.py`, `agent/KNOWLEDGE.md` | **Uncommitted** (with the §14 fixes) |
| `IMAGES.md`, `charts/isac-node/values.yaml`, `images/isac-node/README.md` | **Uncommitted**: the ISAC and fixed sionna DU images under their Docker Hub names (§13) |
| `images/tossi-ran-ml/` (Dockerfile, build.sh, README.md) | **Untracked** |

HEAD: `cf9b20e`. `git diff` shows only the uncommitted rows above.

### nms185 (`~/kriish/upstream/nms185`, branch `master`, HEAD `7cf4d14`)

Everything is uncommitted. **The working tree also holds another session's uncommitted work** (the skyline/isac-sim
port: `components/tossi/skyline/`, `isac-sim/`, `_skyline.scss`, `ran/scenes/`, `Sidebar.tsx`, `next.config.js`,
`package*.json`, `ran_proxy.go`, `isac/page.tsx`, `scenario-builder/page.tsx`, `scenarios/page.tsx`, most of `dev.mjs`).

| File | Mine? | Diff |
|---|---|---|
| `frontend/components/tossi/ai/{data.ts,Datalake.tsx,Training.tsx,AiSim.tsx}` | all mine, new | 85 / 216 / 408 / 216 lines |
| `frontend/live/ran-ai.mjs`, `frontend/live/ran-ai.test.mjs` | mine, new | 188 / 90 |
| `frontend/styles/_ai-studio.scss` | mine, new | 45 |
| `frontend/app/(nms)/ai-studio/page.tsx` | mine | +17 −5 |
| `frontend/components/tossi/ran/tabs/RanDeployAgent.tsx` | mine | +24 −9 |
| `frontend/components/tossi/ran/tabs/RanStacks.tsx` | mine | +3 −2 (exports `JobLog`, `Job`) |
| `frontend/components/tossi/ran/Confirm.tsx`, `frontend/styles/_ran.scss` | mine (§14) | `ConfirmBox` shows a refused action's error |
| `frontend/live/ran-backend.mjs` | mine | +4 |
| `frontend/live/ran-logs.mjs` | mine | +15 −8 (`prune()`, keep marker) |
| `frontend/live/ran-serve.mjs` | mine | +2 |
| `frontend/mock/ran.mjs` | mine | +28 (sample `/ai/datasets`, `/deploy/ml/*`, `/deploy/agent/ml`) |
| `Dockerfile.ran-services` | mine | +1 −1 (COPY `ran-ai.mjs`) |
| `frontend/live/dev.mjs` | **mixed**: mine is 2 lines (import `sendFile`, stream `$file`); the rest is the other session's isac-sim gate | +27 −2 |
| `frontend/styles/tossi.scss` | **mixed**: mine is `@use "ai-studio";`, the other line is `@use "skyline";` | +2 |
| `isac-sim/app/ai_ran.py`, `isac-sim/sionna-map/scene_builder/comm_live_channel.py`, `isac-sim/sionna-map/test/test_comm_live_channel.py`, `isac-sim/test_ai_ran.py` | mine, new, inside the other session's untracked `isac-sim/` | |
| `isac-sim/app/main.py` | **mixed**: mine is 2 lines (import and `include_router(ai_ran_router)`) in the other session's untracked file | — |

### tossi-deploy (`~/kriish/upstream/tossi-deploy`, branch `master`, HEAD `5f6f15f`)

| File | State |
|---|---|
| `release.yaml` | **Uncommitted**: new `release.ran.{ml_image, ml_image_cuda}`; `webui` → `docker.io/tossi-local/nms:0.1.4-ai` (0.1.3-ai + §14); `ran_services` → `docker.io/tossi-local/ran-services:0.1.2-ai` (0.1.1-ai + §14) |
| `deps/ran/ran-agent.yml` | **Uncommitted**: one `Environment=` line, `TOSSI_RAN_RUNS_DIR`, `TOSSI_RAN_ML_IMAGE`, `TOSSI_RAN_ML_IMAGE_CUDA` |
| `PLATFORM.md` | **Untracked**: platform doc, with an AI studio section |
| `AI_STUDIO.md` | **Untracked**: this file |
| `ran/tossi-ran-helm/` | gitignored copy of tossi-ran-helm, the package the install rsyncs to `/opt/tossi/ran-agent`. Synced from the source tree with `rsync -a --exclude .git --exclude __pycache__ --exclude images/tossi-ran-images/third_party/`. (`ran/` also has a stale `.git` of its own at `02cb07e` whose status shows every file deleted: not from this work, ignore it.) |

---

## 3. How it works

```mermaid
flowchart LR
  subgraph NMS["TOSSI NMS (browser)"]
    DL[Datalake tab]
    TR[ML model training tab]
    SIMT[Simulation tab]
  end
  subgraph live["ran-live (ran-serve.mjs)"]
    LOGS["ran-logs.mjs<br/>copies pod files every 60 s"]
    AI["ran-ai.mjs<br/>/api/ai/*"]
  end
  RUNS[("TOSSI_RAN_RUNS_DIR<br/>/var/lib/tossi/ran-runs")]
  subgraph agent["RAN deploy agent (ran_agent.py)"]
    MLAPI["/api/deploy/ml/*<br/>models, train, benchmarks"]
    CHAT["/api/deploy/agent/ml<br/>ML agent"]
    DEP["ai-ran-* deploy<br/>ml_values -> ml.yaml"]
  end
  subgraph k8s["Kubernetes (selected cluster)"]
    DU["DU (tossi-ran-rfsim-du or -sionna)<br/>bsr_ml / csi_ml / ml_mcs<br/>datasets in /var/log/tossi-ran/ml"]
    CM["ConfigMap &lt;rel&gt;-ml-model<br/>mounted /etc/tossi-ran/ml"]
    JOB["Job tossi-ml-&lt;id&gt;<br/>tossi-ran-ml image"]
  end
  subgraph sim["isac-sim (GPU host)"]
    AIR["app/ai_ran.py /api/ai/*"]
    PUB["comm_live_channel.py<br/>ZMQ :5566"]
  end
  DL --> AI --> RUNS
  LOGS -->|kubectl exec cat| DU
  LOGS --> RUNS
  TR --> MLAPI
  TR --> CHAT
  MLAPI -->|reads datasets| RUNS
  MLAPI -->|kubectl cp in/out| JOB
  DEP --> CM
  DEP -->|helm| DU
  CM --> DU
  SIMT --> AIR
  AIR -->|settings, deploy| DEP
  AIR --> PUB -->|live=tcp://host:5566| DU
```

**The lifecycle** is always collect → train → shadow → closed-loop:

1. **Collect:** deploy `ai-ran-bsr`, `ai-ran-csi` or `ai-ran-mcs` with `ML_MODE=collect`. The agent overlays the
   feature's block on the DU config with `dataset_logging.output_dir: /var/log/tossi-ran/ml`. Simulated UEs ping the
   core's data network, which gives the uplink traffic the datasets need.
2. Every 60 s, `ran-logs.mjs` copies the DU's files into `/var/lib/tossi/ran-runs/<release>/<start>_<pod>/`, and the
   Datalake lists them.
3. **Train:** Training › Datasets, pick, Train. `POST /api/deploy/ml/train` starts a deploy-agent job (`action: train`).
   The job:
   - creates Job `tossi-ml-<jobid>` on a node (a GPU node for the CSI GRU when `TOSSI_RAN_ML_IMAGE_CUDA` is set and
     one exists, else the node with the most free CPU);
   - `kubectl cp`s the CSVs into `/work/in`;
   - runs the stack's trainer from OCUDU `ml/training/`, streaming its output into the job log;
   - copies `/work/out` back, and registers the model in `VAR/ml/models/<id>/` with the trainer's held-out metrics.

   A CSI model gets a benchmark against zero-order hold automatically.
4. **Shadow / closed loop:** Models › Use on stack saves `ML_MODE` + `MODEL` (merged with the stack's settings) and
   deploys. The deploy applies ConfigMap `<release>-ml-model` (`binaryData`, at most 900 KB) mounted at
   `/etc/tossi-ran/ml` and sets the feature's `model_path`. BSR and UL MCS reload the file when it changes. CSI loads at
   start, so its pod gets a `tossi.org/ml-model` annotation and restarts.
5. **Simulation:** Export channel runs isac-sim `channel_export.py --kpi`. **Run over this scene** then:
   - starts `comm_live_channel.py`, which publishes the gNB → UE taps (≤ 64, strongest path at 0 dB) on ZMQ :5567
     (`TOSSI_AI_LIVE_PORT`; its own port, so the Live Simulation's :5566 can run beside it);
   - keeps the stack's settings in `WORK/_ai_runs/pending-settings.json`, then read-merge-writes them with
     `LIVE_CHANNEL=<host>:5567`, `ML_MODE`, `MODEL`, `SIM_UE`;
   - `POST /stacks/<s>/all`;
   - records the DU's `[METRICS] Scheduler UE` lines beside the link KPIs into `recording.csv`.

   Stop (and a failed start) puts the settings back without `LIVE_CHANNEL`, from that file: also after the service
   restarted (the Simulation tab's Stop stays enabled while the file exists).

---

## 4. Changes, file by file

### tossi-ran-helm

**`charts/tossi-ran-du/` (committed in `cf9b20e`)**
- `values.yaml`: `configOverlay: {}`, `extraVolumes: []`, `extraVolumeMounts: []`.
- `templates/_helpers.tpl`, `tossi-ran-du.renderedConfig`: the overlay triggers the `fromYaml`/`toYaml` round trip.
  Each top-level overlay key is `set` when the config lacks it (keeps `false`/`0`, e.g.
  `bsr_ml.actuation.enabled: false`), or `mergeOverwrite`d when both are maps (only non-empty values win, e.g.
  `metrics.enable_json: true` merges into the existing `metrics`).
- `templates/deployment.yaml`: `extraVolumes` after the `work` volume; `extraVolumeMounts` in the DU container after
  `/run/tossi-ran`.
- `ci/ml-values.yaml`: an example (BSR shadow, remote control, ConfigMap model).
- The testbed's packaged `charts/tossi-ran-du-0.1.0.tgz` was rebuilt with `helm package charts/tossi-ran-du -d
  charts/tossi-ran-rfsim-testbed/charts` (only the DU, not `helm dependency update`).
- With no overlay, the render is byte-identical to before (checked by md5).

**`agent/ran_agent.py` (uncommitted)**
- `FREE`: `MODEL` (`\d{8}-\d{6}-[0-9a-f]{4}`) and `ML_IMAGE`.
- **Bug fix in `check()`**: the prep was rendered as `prep + " >/dev/null"`, so `sed … > "$OUT/x.yaml" >/dev/null`
  left the file empty: `isac-live-sim` was checked against empty values. It is now `"{ " + prep + "\n} >/dev/null"`.
- `check()` calls `ml_checks()` (mode exists, model exists and matches the feature, warnings for seed or closed loop,
  no `TOSSI_RAN_RUNS_DIR`) and `ml_values(apply=False)` before rendering.
- `_steps()`:
  - `action == "train"` → `train(j, s, j.params)`;
  - `stop` also deletes `<rel>-ml-model`;
  - deploy calls `ml_values(apply=True)` before the run lines.
- `Job`: `params` (kept in `job.json`, shown in `view()`); `start(..., params=None)`; `load_jobs` restores params.
- New section **AI-RAN: ML mode, models, training**:
  - constants: `ML`, `RUNS_DIR`, `ML_IMAGE`, `ML_IMAGE_CUDA`, `MODEL_DIR`, `DATA_DIR`, `MODEL_MAX`, `TRAIN_MAX`;
  - `ml_spec`, `ml_model`, `ml_models` (with `in_use_by` from saved settings);
  - `ml_values(s, d, je, apply)` writes `$OUT/ml.yaml` (`du.configOverlay`, volumes, annotation) and applies the
    ConfigMap;
  - `ml_checks`;
  - `_dataset(id, prefix)` validates data-lake ids (plain parts, inside `RUNS_DIR`, the feature's prefix);
  - `train_plan` validates datasets, options (numbers from the model's `args` only), size ≤ 2 GB, and picks node and
    image;
  - `train_job_manifest` (backoffLimit 0, 4 h deadline, TTL 600 s, emptyDir, GPU limit only on a GPU plan);
  - `train_metrics` (held-out numbers; `ZOH …` baselines);
  - `train(j, s, body)`: pull, then a bash script that applies the Job, waits for the pod, `kubectl cp`s in, tails the
    logs, copies out. A `TERM` trap and `EXIT` trap delete the Job on cancel;
  - `record_benchmark` (2–12 results, exactly one `model: true`);
  - `ml_api` (endpoints in §5).
- `api()`: `/ml/*` → `ml_api`; `/agent/ml*` → `agent_api(..., ML_CHAT)`. `agent_api` takes a `chat` argument.
- `Handler.do_DELETE`.
- **ML agent**: `ML_TOOLS` and `ML_SYSTEM`, with `ML_CHAT = llm.Chat(VAR / "ml-chat.json", ...)`.
  - Reused tools: `list_stacks`, `stack_status`, `get_settings`, `recent_jobs`, `job_log`, `wait_for_job`, `pod_logs`.
  - New tools with no approval: `data_lake`, `preview_dataset`, `models`, `benchmarks`, `record_benchmark`.
  - New tools that need approval: `train_model`, `set_ml_mode`, and `run_ai_action` (everything except `check`).

**`agent/stacks.yaml` (uncommitted)**
- Knobs `ML_MODE` (collect / shadow / closed-loop), `MCS_ML_MODE` (collect / closed-loop), `SIM_UE` (0 / 1 / 2 / 4).
- Stacks `ai-ran-bsr`, `ai-ran-csi`, `ai-ran-mcs` with a shared `prep`/`run` (YAML anchors `&airan_prep`,
  `&airan_run`) and an `ml:` block each (§7).

**`agent/test_agent.py` (uncommitted)**: the AI-RAN tests (§9). **`agent/KNOWLEDGE.md` (uncommitted)**: an `## AI-RAN`
section (modes, paths, seeds, hot swap, ConfigMap, volume naming, training Job, one job at a time).

**`images/tossi-ran-ml/` (untracked)**
- `Dockerfile`: `python:3.12-slim`, numpy, scikit-learn, joblib, pyyaml, torch (CPU index; `TORCH_INDEX` build arg
  for CUDA); OCUDU `ml/` at `/opt/ocudu/ml`; `USER 1000`.
- `build.sh`: `git -C $OCUDU archive $REV ml` (default `ba333fef16`, the DU images' commit), drops `ml/slicemanager`
  and `ml/datasets`, builds `REGISTRY/tossi-ran-ml:0.1.0-<rev>[-cuda]`. Options: `CUDA=1` and `PUSH=1`.
- `README.md`.

### nms185

- **`frontend/live/ran-ai.mjs`** (new):
  - `makeAi({runsDir})` → `api(method, path, q, body)`, which returns null for paths that are not its own;
  - `original(saved)` ("var__log__…__x.csv" → "x.csv") and `featureOf(name)` (bsr, csi, csi-kpi, mcs, slice, isac);
  - row counts cached by size and mtime; the preview reads only 64 KB from each end;
  - `sendFile(res, out)` streams `{ $file, $name }` answers.
- **`frontend/live/ran-logs.mjs`**: `export function prune(dir, keep)`. The newest `keep` runs of each release stay,
  plus every run with a `keep` file. It replaces the inline loop in `save()`.
- **`ran-backend.mjs`**: `const ai = makeAi()`; `ranApi` dispatches `/api/ai/` right after `logs.api`.
- **`dev.mjs`, `ran-serve.mjs`**: `if (out?.$file) return sendFile(res, out)`. The Go `ran_proxy.go` streams through
  unchanged.
- **`Dockerfile.ran-services`**: `ran-ai.mjs` added to the explicit COPY list.
- **`mock/ran.mjs`**: sample `/ai/datasets`, `/deploy/ml/models`, `/deploy/ml/benchmarks`, `/deploy/agent/ml`, so
  `npm run dev:mock` shows the tabs with data.
- **`components/tossi/ai/data.ts`**: types (`Dataset`, `Lake`, `Preview`, `Model`, `Benchmark`), `FEATURE` labels and
  stacks, `size`, `rowsText`, `runTime` (both run-name formats).
- **`components/tossi/ai/Datalake.tsx`**:
  - a stat row, a feature `Seg` (All, BSR, CSI, UL MCS, ISAC, Simulation, Other) and a search box;
  - a table with Download, and Keep and Delete run (admin, `ConfirmBox`);
  - a preview `Drawer` with "Train on this" (`?view=training&ds=<id>`);
  - merges `/api/isac-sim/api/ai/datasets` (sim rows have no keep or delete).
- **`components/tossi/ai/Training.tsx`**:
  - `t-ai-studio` grid. The left card's `Seg` switches between Datasets, Models and Benchmarks:
    - **Datasets:** feature filter, checkbox table, model variant select, numeric option fields, Train;
    - **Models:** Download, Use on stack (`UseModel`: mode `Seg`, PUT merged settings, then `POST all`), Upload,
      Delete;
    - **Benchmarks:** bars, and "Beats / Below the baseline by x %".
  - Right: `AgentChat base="/api/deploy/agent/ml"` with chips.
  - Bottom: a job dock (train and `ai-ran-*` jobs) with `JobLog`.
- **`components/tossi/ai/AiSim.tsx`**:
  - Scene and run card: scene from `mapApi.scenes()`, stack, ML mode, model, UEs, Run and Stop, steps;
  - Channel card: Export, then `pollJob`; the link KPIs; file downloads;
  - Recordings table.
- **`app/(nms)/ai-studio/page.tsx`**: mounts the three tabs; root class `t-ran-tabs t-ai`.
- **`components/tossi/ran/tabs/RanDeployAgent.tsx`**: `Chat` became `export function AgentChat({stack, admin, why,
  base, hint, chips})`. `CHANGE` gained `train_model`, `set_ml_mode`, `run_ai_action`. `DeployAgentCard` uses it.
- **`components/tossi/ran/tabs/RanStacks.tsx`**: `export type Job`, `export function JobLog`.
- **`styles/_ai-studio.scss`** (new, `@use "ai-studio"` in `tossi.scss`): everything sits under `.t-ai`. The global
  `.t-field` and `.t-input` are `width: 100% !important`, so the side-by-side option fields override them with
  `!important` too.
- **`isac-sim/sionna-map/scene_builder/comm_live_channel.py`**: `link(a, tau, rx, tx)`, `taps_from(c, t, fs,
  max_taps, half)`, `kpis(c, t)`; reuses `encode`/`kernel` from `isac_live_channel.py`. `ponytail:` it is a static
  snapshot.
- **`isac-sim/app/ai_ran.py`**: `router = APIRouter(prefix="/api/ai")`, registered in `app/main.py`. `Run` class (one
  run at a time); records to `WORK/_ai_runs/<run_id>/{recording.csv, schema.json, link.json, publisher.log}`; exports
  under `<scene>/ai/<stamp>/`.

### tossi-deploy

- **`release.yaml`**: see §2. The training image lives under `release.ran`, **not** `release.images`. `images.yml`
  loads every image in `images` on a core deploy, which would pull 1.3 GB (or fail while it is not on Docker Hub).
- **`deps/ran/ran-agent.yml`**: `Environment=TOSSI_RAN_RUNS_DIR=/var/lib/tossi/ran-runs
  TOSSI_RAN_ML_IMAGE={{ (release.ran | default({})).ml_image | default('') }}
  TOSSI_RAN_ML_IMAGE_CUDA=…`. An empty value falls back to the agent's default (`os.environ.get(...) or default`).
- **`PLATFORM.md`**: AI studio section under TOSSI RAN.

---

## 5. APIs

Browser paths are `/api/ran/...`. The dev gate (`dev.mjs`) and the Go proxy (`ran_proxy.go`) route them.

**RAN live backend (`ran-ai.mjs`):** reached as `/api/ran/ai/...`.

| Method | Path | Body / query | Answer |
|---|---|---|---|
| GET | `/api/ai/datasets` | | `{runs_dir, datasets: Dataset[]}` |
| GET | `/api/ai/datasets/preview` | `id`, `n` (≤ 200) | `{id, file, bytes, columns, rows, head[][], tail[][], binary?}` |
| GET | `/api/ai/datasets/file` | `id` | the file (attachment) |
| POST | `/api/ai/runs/keep` | `{run: "<rel>/<run>", keep}` | `{run, keep}` |
| DELETE | `/api/ai/runs` | `run=<rel>/<run>` | `{run, deleted}` |

**RAN deploy agent (`ran_agent.py`):** reached as `/api/ran/deploy/...`. Writes are admin-only through the Go proxy.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/deploy/ml/models` | `{models, stacks: {<stack>: {feature, prefix, hot_swap, modes, models[]}}, runs_dir, image, image_cuda}` |
| POST | `/api/deploy/ml/models` | upload `{stack, variant, name?, content}` (JSON text ≤ 900 KB) |
| GET | `/api/deploy/ml/models/<id>` | meta + `train_log` |
| GET | `/api/deploy/ml/models/<id>/file` | `{name, content}` |
| DELETE | `/api/deploy/ml/models/<id>` | 409 while a stack's `MODEL` uses it |
| POST | `/api/deploy/ml/train` | `{stack, variant?, datasets[], params?, node?}`; validated first (400), then a job (409 if another runs) |
| GET / POST | `/api/deploy/ml/benchmarks` | list / record |
| DELETE | `/api/deploy/ml/benchmarks/<id>` | |
| GET / POST | `/api/deploy/agent/ml[/message, /decide, /stop, /reset]` | the ML chat, same shape as `/agent` |
| GET | `/api/deploy/jobs/<id>` | train jobs too; `view()` has `params` |

**isac-sim (`app/ai_ran.py`):** reached as `/api/ran/isac-sim/api/ai/...`.

| Method | Path | Notes |
|---|---|---|
| POST | `/api/ai/channel-export` | `{scene_id, subcarriers?}` → a job (poll `/api/map/jobs/<id>`) |
| GET | `/api/ai/scenes/{id}/exports` | |
| POST | `/api/ai/sim/start` | `{scene_id, stack, ml_mode, model?, ues: 1/2/4}` |
| POST | `/api/ai/sim/stop` | stops the stack, restores its settings |
| GET | `/api/ai/sim/status` | `{state, steps, run_id, stack, …, link, rows}` |
| GET | `/api/ai/datasets`, `/api/ai/datasets/file?id=sim:…` | exports and recordings |

---

## 6. Data formats

- **Dataset id:** `run:<release>/<run dir>/<saved file>`, the same id the Logs page uses. The saved file name is the
  pod path with `/` → `__`. Simulation ids are `sim:<path under WORK>`.
- **Run dir:** `<startTime with : → ->_<pod>` with `run.json` `{release, pod, namespace, started, image, node}`. An
  empty file `keep` protects the run from pruning.
- **Model:** `VAR/ml/models/<YYYYmmdd-HHMMSS-xxxx>/{<file>, meta.json, train.log}` (VAR =
  `/var/lib/tossi/ran-agent` on the platform). `meta.json`: `id, name, stack, feature, variant, file, bytes, sha256,
  created, source (trained|uploaded), job, datasets, rows, params, metrics, baselines, image, node, gpu, notes`.
- **Benchmark:** `VAR/ml/benchmarks/<id>.json`: `id, t, stack, model, kind (offline|live), data, metric, unit,
  lower_is_better, rows, results[{name, value, model, note}], notes, by`.
- **Recording:** `recording.csv` with `schema.json` column roles:
  - keys: `run_id, t, rnti, scene_id`;
  - features: `gain_db, rms_delay_spread_s, paths, strongest_share`;
  - labels: `cqi, dl_mcs, ul_mcs, dl_error_pct, ul_error_pct, dl_brate_bps, ul_brate_bps, pusch_snr_db, dl_prbs,
    ul_prbs`.
- **Trainer output parsed:**
  - BSR: `held-out …: MAE=… median=… p75=… p95=…` (slots);
  - CSI: `GRU : MAE=… CQI` / `Wiener : …` and `ZOH : MAE=…`;
  - MCS: `held-out …: AUC=… Brier=…`.

---

## 7. The AI-RAN stacks

| Stack | Release | Feature (DU block) | Dataset prefix | Modes | Models (variant → trainer) | Hot swap |
|---|---|---|---|---|---|---|
| `ai-ran-bsr` | `ai-bsr` | `bsr_ml` | `bsr_ml_dataset_` | collect, shadow, closed-loop | `svr` → `train_bsr_periodicity.py` (`model_path`) | yes |
| `ai-ran-csi` | `ai-csi` | `csi_ml` | `csi_ml_dataset_` | collect, shadow (`apply_to_mcs: false`), closed-loop (`true`) | `gru` → `train_export_csi_gru.py` (`gru_model_path`, GPU), `wiener` → `train_export_csi_wiener.py` | no, restarts |
| `ai-ran-mcs` | `ai-mcs` | `ml_mcs` | `ul_mcs_dataset_` | collect, closed-loop | `gbm` → `train_export_mcs.py` (`model_path`) | yes |

- All three use chart `tossi-ran-rfsim-testbed` with `values-cu-du.yaml` and `-f $OUT/ml.yaml`. The UEs come from
  `SIM_UE`, with a keepalive ping to `PING_TARGET`.
- With `LIVE_CHANNEL` set, they add `values-isac-live.yaml`, which switches the DU to the `sionna` driver and image
  variant (`SIONNA_DU_IMAGE` to override the image).
- `ai-ran-bsr` also sets `cell_cfg.mac_cell_group.bsr_cfg.periodic_bsr_timer: 40`.
- The overlay always adds `remote_control` (0.0.0.0:8001: the testbed DU is on the pod network) and
  `metrics.enable_json` + layers, so the NMS gets live KPIs from the DU. `rfsim-cu-du` still lacks this.
- Settings: `ML_MODE`, `MODEL`, `SIM_UE`, `ML_IMAGE`, plus the usual core keys. `sims_from: ue-sim` (the UE
  simulator's SIMs).
- Status: `untested`. None has been deployed from the charts yet.

---

## 8. What runs on the platform now

Done on 2026-11-15, 16:39–16:40, by `./tossi install` after the steps below.

(Redone at 17:23 with the §14 fixes: `nms:0.1.4-ai`, `ran-services:0.1.2-ai`, the agent restarted at 17:23:14 on
the new package; isac-sim synced to master and restarted.)

1. Synced the source into the package: `rsync -a --exclude .git --exclude __pycache__ --exclude
   images/tossi-ran-images/third_party/ ~/kriish/upstream/tossi-ran-helm/ ~/kriish/upstream/tossi-deploy/ran/tossi-ran-helm/`.
2. Built the images:
   - `docker build -t docker.io/tossi-local/nms:0.1.3-ai .` (nms185 root);
   - `docker build -f Dockerfile.ran-services -t docker.io/tossi-local/ran-services:0.1.1-ai .`;
   - `images/tossi-ran-ml/build.sh` → `docker.io/adityagairola23/tossi-ran-ml:0.1.0-ba333`.
3. Imported all three into the cluster with `docker save … | sudo ctr -n k8s.io images import -`.
4. Pinned `webui` and `ran_services` in `release.yaml`, then ran `./tossi install`. NMS, RAN deploy agent and RAN
   services redeployed; the rest was skipped.

Verified afterwards:
- `tossi-nms` pods `nms` (`tossi-local/nms:0.1.3-ai`), `ran-live` and `ran-agents` (`tossi-local/ran-services:0.1.1-ai`)
  are Running.
- `tossi-ran-deploy.service` restarted at 16:39:51, with `TOSSI_RAN_RUNS_DIR` and `TOSSI_RAN_ML_IMAGE` in its unit.
  `/opt/tossi/ran-agent/tossi-ran-helm` has the 3 AI-RAN stacks and `ml_api`.
- `http://192.168.1.117:5000/ai-studio` serves the new bundle (it contains the strings "every run's datasets, newest
  first" and "Ask the ML agent about the datasets").
- isac-sim on master (`~/tossi-isac-sim`, tmux `isac-sim`, port 8110) has `ai_ran.py` since 17:24: `/api/ai/sim/status`
  and `/api/ai/datasets` answer. Before that, the Simulation tab got 404s.
- `/var/lib/tossi/ran-runs` holds `isac-live`, `ntn`, `ntn-sat1`, `ntn-sat2` and **no CSV yet**, so the Datalake
  says "No datasets yet" until an AI-RAN stack runs.

Not verified on the platform: signed-in API calls (no admin password, and reading the deploy agent's token from
`/etc/tossi` was refused). The local image tags are lost if the kubelet's image GC runs (disk is at 90%, GC at 95%):
re-import them, or push them.

---

## 9. Tests and checks

| Check | Command | Result |
|---|---|---|
| Deploy agent (incl. AI-RAN: catalogue, `ml_values` per mode, MCS shadow refused, feature mismatch, volume name, train validation (`..`, `sim:`, wrong prefix, shell chars, unknown option), GPU limit only on GPU node, metrics parse, benchmarks, ML tool approvals, prep render fix) | `cd tossi-ran-helm/agent && python3 test_agent.py` | `ok` `ok` `ok ai-ran` |
| Data lake | `cd nms185/frontend && node --test live/ran-ai.test.mjs` (node ≥ 20) | 9/9 pass |
| Channel taps | `cd nms185/isac-sim && python3 sionna-map/test/test_comm_live_channel.py` | ok |
| Simulation run (fake agent, real publisher: settings back after stop, failed deploy, restart; port in use) | `cd nms185/isac-sim && <venv>/bin/python test_ai_ran.py` | ok, here and on master |
| isac-sim API smoke (listing, containment, start validation, auth) | FastAPI TestClient in a scratch venv | pass |
| Typecheck / lint | `npx tsc --noEmit -p .`, `npx next lint --dir components/tossi/ai --dir "app/(nms)/ai-studio"` | clean |
| Chart | `helm template` of the DU with `ci/ml-values.yaml`; `ai-ran-bsr`'s run line as `helm template` | overlay, falses kept, metrics merged, model mount, 2 UEs + keepalive |
| Image | BSR trainer in `tossi-ran-ml` on a synthetic 3000-row dataset | 67 KB model, MAE 6.02 slots, parsed by `train_metrics` |
| UI | `npm run dev:mock` + headless Chrome over CDP, light and dark | all three tabs render |
| Installer | `ansible-playbook --syntax-check deps/ran/ran-agent.yml` | ok |

---

## 10. Gotchas

- **Concurrent sessions.** Another session committed this work's chart changes in `cf9b20e`, and once overwrote
  `agent/stacks.yaml`, dropping the AI-RAN stacks; they were re-applied. Check `git diff` before committing, and
  don't stash other people's changes.
- **`PUT /stacks/<s>/settings` replaces all of a stack's settings.** Read `GET /stacks/<s>/configs` → `settings`,
  merge, then write. The UI's Use on stack and isac-sim's run both do this.
- **One deploy-agent job per kind.** One training job and one deploy/stop job can run together; a second of either
  gets 409. Don't restart the agent while a job runs: check `GET /api/deploy/jobs?limit=5`, or that the agent's
  process has no children.
- **The model volume must not be named `*config*`.** `ran-backend.mjs` `procOf()` reads the DU config from the first
  ConfigMap volume whose name contains "config".
- **Datasets must land under `/var/log/tossi-ran`** (the DU's log dir, which ran-logs copies; `find -maxdepth 2`).
  The chart's entrypoint rewrites only `filename` keys, not `output_dir`.
- **ConfigMap updates take ~60–90 s** to reach the pod. Hot swap through a ConfigMap is unconfirmed (see §11).
- **The sionna DU image.** The published `tossi-ran-rfsim-du-sionna:latest` (ba333) needs ZMQ ports over the
  rfsimulator. `isac-live-sim` and the `ai-ran-*` stacks default to the fixed
  `docker.io/adityagairola23/tossi-ran-rfsim-du-sionna:ba333-rfsimfix` (`SIONNA_DU_IMAGE`, pull policy IfNotPresent).
  On this server it is in containerd; any other server needs it pushed first (§13).
- **Dev mode:** `npm run dev:live` and the dev deploy agent (`~/.local/state/tossi-ran-agent/run.sh`) both need
  `TOSSI_RAN_RUNS_DIR` exported, or the data lake is empty and training refuses.
- **CSS reload:** `mock/dev.mjs` doesn't touch `app/globals.scss` when a partial changes (`dev.mjs` does): `touch
  app/globals.scss` to rebuild.
- **Upstream ML limits:** UL MCS has no shadow mode; BSR shadow writes its predictions into the dataset, so dataset
  logging stays on in every mode; CSI loads its model only at start.

---

## 11. Not done yet

- [ ] **Push the images in §13**, and replace the `tossi-local/*` pins in `release.yaml` with Docker Hub tags.
- [ ] A CUDA training image (`CUDA=1 ./build.sh`), and `release.ran.ml_image_cuda`.
- [ ] isac-sim as a service (an image or a systemd unit): it runs by hand in tmux on master.
- [ ] **First real run:**
  1. `ai-ran-bsr`, collect, `SIM_UE=1`;
  2. confirm `kubectl exec <du> -- ls /var/log/tossi-ran/ml` shows the CSV, and that it appears in the Datalake;
  3. train on it;
  4. shadow, then closed loop;
  5. retrain and confirm the DU reloads through the ConfigMap without a restart.
- [ ] Run a real training Job in Kubernetes. The Job flow (`kubectl cp` in/out, cancel cleanup) is untested on a
      cluster.
- [ ] Simulation end to end with the Sionna env: export, run over a scene, recording rows.
- [ ] Route-following channel in `comm_live_channel.py` (today: one static snapshot).
- [ ] Slice-ML (9 MB models, need a hostPath or volume), and an `ai` facet for `rfsim-cu-du`.

---

## 12. Proposed commits

The user's rules (skill.md): commit only when asked; author `kriish <kriish.sharma2006@gmail.com>`; one-line
messages; no co-author lines; never commit `var/`, tokens, `gnb.log` or vendored SDKs.

**tossi-ran-helm.** Only this work's changes are in the tree:
```bash
cd ~/kriish/upstream/tossi-ran-helm
git add agent/ran_agent.py agent/stacks.yaml agent/test_agent.py agent/KNOWLEDGE.md images/tossi-ran-ml \
  IMAGES.md charts/isac-node/values.yaml images/isac-node/README.md
git -c user.name=kriish -c user.email=kriish.sharma2006@gmail.com commit -m "AI-RAN stacks, ML training jobs and models, ML agent, tossi-ran-ml image"
```

**tossi-deploy:**
```bash
cd ~/kriish/upstream/tossi-deploy
git add deps/ran/ran-agent.yml release.yaml PLATFORM.md AI_STUDIO.md
git -c user.name=kriish -c user.email=kriish.sharma2006@gmail.com commit -m "AI studio: RAN agent data lake and training image, local NMS and RAN services builds, platform docs"
```
(`release.yaml` pins local `tossi-local/*` images: fine for this server, change them before another server installs
this release.)

**nms185.** The tree is mixed with another session's uncommitted skyline/isac-sim port. Commit that port first (its
owner), or commit only this work's files:
```bash
cd ~/kriish/upstream/nms185
git add frontend/components/tossi/ai frontend/live/ran-ai.mjs frontend/live/ran-ai.test.mjs frontend/styles/_ai-studio.scss \
  "frontend/app/(nms)/ai-studio/page.tsx" frontend/components/tossi/ran/tabs/RanDeployAgent.tsx \
  frontend/components/tossi/ran/tabs/RanStacks.tsx frontend/live/ran-backend.mjs frontend/live/ran-logs.mjs \
  frontend/live/ran-serve.mjs frontend/mock/ran.mjs Dockerfile.ran-services \
  frontend/components/tossi/ran/Confirm.tsx frontend/styles/_ran.scss
git add -p frontend/live/dev.mjs frontend/styles/tossi.scss   # only the sendFile and @use "ai-studio" hunks
git -c user.name=kriish -c user.email=kriish.sharma2006@gmail.com commit -m "AI studio: data lake, ML model training and simulation tabs"
```
`isac-sim/app/ai_ran.py`, `comm_live_channel.py`, its test, `test_ai_ran.py`, and the 2 lines in `isac-sim/app/main.py` go in with, or
after, the isac-sim port's own commit, since `isac-sim/` is untracked.

---

## 13. Images not on Docker Hub yet

All are tagged on this server under the name the charts, stacks and `release.yaml` use, so a push is all a new server
needs. None reuses a tag.

| Image (`docker images`) | Built from | Used by | Push |
|---|---|---|---|
| `docker.io/adityagairola23/tossi-ran-rfsim-du-sionna:ba333-rfsimfix` (also `localhost:5050/...` in the local registry) | OCUDU `2eb6e5015f` (ba333 + the sionna-over-rfsim fix), scratch clone | `isac-live-sim`, `ai-ran-*` with `LIVE_CHANNEL` (`SIONNA_DU_IMAGE`) | `docker push docker.io/adityagairola23/tossi-ran-rfsim-du-sionna:ba333-rfsimfix` |
| `docker.io/adityagairola23/isac-node:7e46491146` (same image as `localhost:5050/coranlabs/isac-node:7e46491146` / `:latest`) | coranlabs/ISAC_node_nrUE `7e46491146` (`images/isac-node`) | the `isac-node` chart, `isac-liteon`, `isac-live-sim`, `isac-replay` (`ISAC_IMAGE`) | `docker push docker.io/adityagairola23/isac-node:7e46491146` |
| `docker.io/adityagairola23/tossi-ran-ml:0.1.0-ba333` | `tossi-ran-helm/images/tossi-ran-ml/build.sh` (OCUDU `ba333fef16` `ml/`) | AI studio training Jobs (`release.ran.ml_image`) | `docker push docker.io/adityagairola23/tossi-ran-ml:0.1.0-ba333` |
| `docker.io/tossi-local/nms:0.1.4-ai` | nms185 `Dockerfile` | `release.yaml` `webui` | retag to the team's name, e.g. `docker tag … docker.io/adityagairola23/nms:<new tag>`, push, pin it |
| `docker.io/tossi-local/ran-services:0.1.2-ai` | nms185 `Dockerfile.ran-services` | `release.yaml` `ran_services` | the same, `adityagairola23/ran-services:<new tag>` |

Not pushed by rule (skill.md): `localhost/oai-nrue-rfsim:ubuntu-24.04-595e3af` (the simulated UEs, `UE_IMAGE`) stays
local; a new server builds it (`images/oai-nrue-rfsim`) or sets `UE_IMAGE`. The OCUDU fix itself is uncommitted in
`~/kriish/upstream/OCUDU-RAN` (3 files) and committed only in the scratch clone (`sionna-rfsim-fix`, `2eb6e5015f`).

## 14. Review fixes (2026-11-15, evening)

**Deploy agent (`ran_agent.py`)**
- The model ConfigMap goes in by `kubectl apply --server-side`: a client-side apply copies it into an annotation
  capped at 256 KiB, so a model over ~190 KB (the 275 KB MCS seed) failed at deploy.
- The training wait ends when the pod is no longer Running (OOM, eviction, the 4 h deadline) instead of looping forever.
- The trainer runs under `PYTHONUNBUFFERED=1` and writes its whole output to `/work/out/train.out` before `.rc`
  appears; the metrics are parsed from that file, so the streamed log's race can't lose them.
- Stop is ok only when `helm uninstall` worked (`&&`, the model ConfigMap after it).
- One job per kind: training runs beside a deploy or stop, so a closed-loop stack can always be stopped.
- Smaller: dataset paths shell-quoted and file names sanitised for `kubectl cp`; an integral float option is passed as
  an int; a GPU node is picked only when there is a CUDA image.

**isac-sim (`ai_ran.py`, `comm_live_channel.py`)**
- Settings are kept on disk until put back (after Stop, a failed start, or a restart of the service); Stop could
  before write `{}` (wiping CORE/NODE) or another stack's settings.
- Its own port (5567), and the publisher writes its status only after it holds the port: a port in use fails the run.
- Each run's threads hold their own stop event, directory and publisher; Stop during start cancels the deploy job and
  waits for the stack's stop; the deploy wait has a timeout (`TOSSI_AI_DEPLOY_TIMEOUT`, 1200 s).
- `rnti` is read from the line (it comes before `metrics:`), and the UEs of one report are all recorded.
- The link numbers beside each row are those of the paths inside the DU's taps (`paths_beyond_taps` says what was
  dropped).
- `TOSSI_SIONNA_DU_IMAGE` is gone: the stacks carry the fixed image.

**Live backend (`ran-ai.mjs`, `ran-logs.mjs`)**
- Downloads stream with `pipeline` (a cancelled download closes the file; a vanished file is a 404, not a crash), and
  only dataset files are served.
- Row counting is asynchronous; the cache forgets removed files.
- Run copies are written to `.part` and renamed; a CSV over 256 MB keeps its header above its newest rows; a copied file
  that was deleted is copied again; runs of pods still running are never pruned.

**UI**: `ConfirmBox` (every confirm in the NMS) shows a refused action's error instead of failing silently; Use on stack
says it deploys now; the Simulation tab's Stop stays enabled while an earlier run's settings are pending.


## 15. Data lake: every file of every stack (2026-11-16)

- The Datalake lists **every file every RAN run kept**, from any stack, not only the DU's ML datasets: logs (kind
  Logs, previewed as their first and last lines), captures, JSON, CSVs. Only `run.json`, the `keep` marker and
  `*.part` copies are left out. Training still offers only the BSR / CSI / UL MCS CSVs.
- **Stack** column, a stack filter and a sort (newest, by stack, biggest, by name). A run's stack comes from the
  deploy agent: the only stack naming its release, else the stack whose deploy job ran last before the run's pod
  started (`stackOf`, `components/tossi/ai/data.ts`, with `data.test.ts`); a release no stack names is its own name.
- Logs page: "Log files by size" moved out of the console into its own card below it, the biggest 8 first.
- Deployed as `nms:0.1.6-ai` and `ran-services:0.1.4-ai`.
