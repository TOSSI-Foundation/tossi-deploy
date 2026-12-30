<!-- SPDX-FileCopyrightText: 2026 TOSSI Foundation -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# TOSSI platform: dashboard, core, agents and RAN

What `./tossi install` puts on a server, how the pieces talk to each other, how TOSSI Core is deployed, how the agents
watch and repair the network, and what the TOSSI NMS dashboard offers. For installer requirements and options see
[README.md](README.md).

Contents: [Pieces](#the-pieces) · [Architecture](#architecture) · [TOSSI Core](#tossicore-the-core-side) ·
[Agents](#the-agentic-side) · [Dashboard](#the-dashboard) · [RAN](#tossi-ran) · [Known gaps](#known-gaps)

## The pieces

| Piece | Source | What it is |
|---|---|---|
| Installer | this repo (`tossi-deploy`) | `./tossi`: kubeadm cluster, then the platform; Ansible playbooks under `deps/` |
| TOSSI Core deploy agent | `bundle/tossi-deploy-agent.tar.gz` (TOSSI ANAF `deploy_agent`), pinned by sha256 in [release.yaml](release.yaml) | plain Python on the host; deploys the platform and TOSSI Core from a blueprint, no model on that path |
| TOSSI NMS (dashboard) | `nms185` | Go backend (`webconsole`) + Next.js UI + MongoDB; also the core's configuration server |
| TOSSI Core | images pinned in [release.yaml](release.yaml) | 5G SA core: AMF, SMF, NRF, AUSF, UDM, UDR, NSSF, PCF, NEF, LMF, NWDAF, MCX, BESS UPF or eUPF |
| TOSSI ANAF | `tossi-anaf-agents` image, [deps/Tossi ANAF](deps/Tossi ANAF) | the agents that watch, diagnose and repair TOSSI Core and the RAN, with the A2A-T registry and orchestration center |
| RAN deploy agent | `tossi-ran-helm/agent` (copied to `ran/tossi-ran-helm`, gitignored) | deploys every RAN stack through Helm charts |
| SMO deploy agent | `nms185/smo-agent` (copied to `smo/smo-agent`, gitignored), [deps/smo](deps/smo) | installs and watches the O-RAN SC SMO (`it/dep`, `smo-install`) on this server's Kubernetes, or on another server the agents reach over SSH (listed by the master, reached with the agents' key: nothing is pre-installed there); plain Python, no model |
| SMO ops agent | `nms185/smo-ops-agent` (copied to `smo-ops/smo-ops-agent`, gitignored), [deps/smo-ops](deps/smo-ops) | watches the SMO the deploy agent installed, lets the model debug what is wrong and fixes it as the autonomy level allows (L1 at install: proposes only); waits while the deploy agent works |
| Near-RT RIC deploy agent | `nms185/ric-agent` (copied to `ric/ric-agent`, gitignored), [deps/ric](deps/ric) | installs and watches the O-RAN SC Near-RT RIC (`ric-plt/ric-dep`, the M release) on this server's Kubernetes, or on another server the agents reach over SSH; tells the SMO deploy agent where the RIC's A1 interface is, so the SMO's PMS can manage it; plain Python, no model |
| O1 integration agent | `nms185/o1-agent` (copied to `o1/o1-agent`, gitignored), [deps/o1](deps/o1) | connects each RAN to the SMO over O1: one pod per RAN (the NETCONF server and the O1 adapter) on the RAN's own cluster, the RAN mounted in the SMO's SDNC, and a check of the data path from the gNB to the PM consumer; plain Python, no model. Runs on the SMO server |
| RAN services | `ran-services` image, [deps/ran](deps/ran) | live backend for the RAN pages (`ran-live`) |
| gNB | `OCUDU-RAN` (OCUDU 26.10 + TOSSI changes) | the RAN images (`tossi-ran-*`) are built from it |
| TOSSI KB (optional) | `tossikb` image | the agents' knowledge base: 3GPP specs, core and RAN code, known quirks |

## Architecture

```mermaid
flowchart LR
  B[Browser] -->|:5000| NMS

  DA["TOSSI Core deploy agent<br/>tossi-deploy.service :8095"]
  RDA["RAN deploy agent<br/>tossi-ran-deploy.service :8096"]
  SDA["SMO deploy agent<br/>tossi-smo-deploy.service :8097"]
  NDA["Near-RT RIC deploy agent<br/>tossi-ric-deploy.service :8102"]
  OA["O1 integration agent<br/>tossi-o1-agent.service :8098"]

  subgraph K8s["Kubernetes (kubeadm, Calico, Multus)"]
    subgraph nmsns["tossi-nms"]
      NMS["TOSSI NMS<br/>UI + Go backend<br/>MongoDB"]
      LIVE["ran-live :8102"]
    end
    subgraph an["tossi-anaf"]
      MA["master-agent<br/>judge, fleet supervisor<br/>status :30890"]
      IA["infra-agent<br/>the executor"]
      SA["core + RAN agents<br/>cp, upf, ran-layers"]
      TG["toolgateway :8181"]
      REG["tossi-anaf-registry<br/>tossi-anaf-orchestration"]
      TEI["tei-embed (bge-m3)"]
      SB["sandbox (optional)"]
    end
    PROM["monitoring<br/>Prometheus :9090"]
    SMO["O-RAN SC SMO<br/>onap, nonrtric, smo"]
    subgraph core["tossi-core"]
      CP["AMF SMF NRF AUSF UDM UDR<br/>NSSF PCF NEF LMF NWDAF MCX"]
      UPF["UPF (BESS or eUPF)"]
      DB["MongoDB, Kafka"]
    end
    subgraph ran["RAN stacks (Helm)"]
      GNB["gNB / CU / DU<br/>remote control :8001"]
      UE["UEs, ISAC node, LEO tracker"]
    end
  end

  NMS -->|deploy core| DA -->|Ansible + Helm| core
  NMS -->|/api/ran/deploy*| RDA -->|helm| ran
  NMS -->|/api/smo*| SDA -->|helm, kubectl| SMO
  NMS -->|/api/ric*| NDA -->|helm, kubectl| RIC["O-RAN SC Near-RT RIC<br/>ricplt, ricinfra, ricxapp"]
  NDA -.->|where the RIC's A1 is| SDA
  NMS -->|/api/o1*| OA -->|RESTCONF, VES| SMO
  OA -->|one O1 pod per RAN, kubectl| GNB
  NMS -->|/api/ran/*| LIVE -->|WebSocket metrics| GNB
  NMS -->|/api/ran/agents*| LA -->|typed tools| GNB
  CP -->|/nfconfig :5001| NMS
  NMS -->|agents API| MA
  MA --> SA
  MA --> IA
  SA --> TG
  IA --> TG
  TG -->|acts| core
  MA --> REG
  SA --> PROM
  SA --> TEI
  PROM -->|scrapes prometheus-exporter ports| core
  MA -->|facts, agent cards| LA
  GNB -->|N2 SCTP 38412| CP
  GNB -->|N3 GTP-U| UPF
  GNB --- UE
```

### How a dashboard request flows

The browser only talks to the NMS. Every `/api/ran/X` call is checked against the NMS session cookie (`user_token`) and
then routed, with the target's token added on the way:

| Path | Goes to | Configured by |
|---|---|---|
| `/api/ran/deploy*` | RAN deploy agent (:8096) | `TOSSI_RAN_DEPLOY_URL`, `TOSSI_RAN_DEPLOY_TOKEN` |
| `/api/smo*` | SMO deploy agent (:8097); any signed-in user reads, only admins deploy, reinstall, keep or stop | `TOSSI_SMO_URL`, `TOSSI_SMO_TOKEN` |
| `/api/smo-ops*` | SMO ops agent (:8101) | `TOSSI_SMO_OPS_URL`, `TOSSI_SMO_OPS_TOKEN` |
| `/api/ric*` | Near-RT RIC deploy agent (:8102); any signed-in user reads, only admins deploy, reinstall, keep or stop | `TOSSI_RIC_URL`, `TOSSI_RIC_TOKEN` |
| `/api/o1*` | O1 integration agent (:8098); any signed-in user reads and asks for a check, only admins add or change a RAN (its body carries the RAN cluster's kubeconfig), deploy, stop, set the PM consumer, verify (the deep verify writes to the gNB) or take the support bundle | `TOSSI_O1_URL`, `TOSSI_O1_TOKEN` |
| everything else under `/api/ran` | RAN live backend (:8102), which reads each gNB's remote-control WebSocket | `TOSSI_RAN_URL`, `TOSSI_RAN_LIVE_TOKEN` |
| core deploy, servers, links, TOSSI KB | TOSSI Core deploy agent (:8095, `/api/deploy/...`) | platform install |
| agents, incidents, changes, intent, models | TOSSI ANAF master (status API, NodePort 30890) | platform install |

The deployed NMS routes the RAN paths in `backend/backend/webui_service/ran_proxy.go`. In development,
`npm run dev:live` runs a gate on 127.0.0.1:4011 that does the same. All tokens live in `/etc/tossi/secrets.env`
(root only); the NMS gets them through the Secret `nms-env`, the agents through `tossi-anaf-tokens`.

### What the install runs

`./tossi install` runs `sudo tossi-core platform`: the deploy agent's platform steps
(`deploy_agent/defaults/platform.yaml`), in order:

`target → kubernetes → images → nms → monitoring → learning → agents → ran-agent → smo-agent → smo-ops-agent → ric-agent → o1-agent → ran-services → nms-address`

Each step is skipped when its fingerprint (in `/var/lib/tossi/deploy/platform/`) still matches, so rerunning is safe.
Logs go to `/var/lib/tossi/deploy/platform/logs/`. TOSSI Core is not part of this: it is deployed afterwards from the
NMS Deploy page, on this server or any connected one. A last step, `aif`, runs only where AIF for the TOSSI Agents was turned on.

### Namespaces and ports

| Namespace / unit | What | Ports |
|---|---|---|
| `tossi-nms` | NMS, its MongoDB, `ran-live` | 5000 (UI + API), 5001 (`/nfconfig` for the NFs), 8102 |
| `tossi-anaf` | TOSSI ANAF agents, tool gateway, A2A-T spine, TEI, sandbox | 30890 (master status, NodePort), 8000 (each agent's A2A), 8181, 5000/5001 (registry/orchestration, in-cluster) |
| `tossi-nms-aif` | AIF for the TOSSI Agents, only while it is turned on | 18080/18081 (Keycloak), 18082 (identity service), 19090/19091 (gateway, metrics); its proxy for the host agents (in `tossi-anaf`) on 127.0.0.1:19096/19097 |
| `monitoring` | Prometheus | 9090 |
| `tossi-core` | TOSSI Core NFs, UPF, MongoDB, Kafka | 38412/SCTP (AMF N2), 8805 (PFCP), 2152 (GTP-U) |
| `tossi-deploy.service` | TOSSI Core deploy agent (`/opt/tossi/deploy-agent`) | 8095 |
| `tossi-ran-deploy.service` | RAN deploy agent (`/opt/tossi/ran-agent`, state `/var/lib/tossi/ran-agent`) | `<node IP>:8096`, token required |
| `tossi-smo-deploy.service` | SMO deploy agent (`/opt/tossi/smo-agent`, state `/var/lib/tossi/smo-agent`) | `<node IP>:8097`, token required |
| `tossi-smo-ops.service` | SMO ops agent (`/opt/tossi/smo-ops-agent`, state `/var/lib/tossi/smo-ops-agent`) | `<node IP>:8101`, token required |
| `tossi-ric-deploy.service` | Near-RT RIC deploy agent (`/opt/tossi/ric-agent`, state `/var/lib/tossi/ric-agent`) | `<node IP>:8102`, token required |
| `tossi-o1-agent.service` | O1 integration agent (`/opt/tossi/o1-agent`, state `/var/lib/tossi/o1-agent`, settings `/etc/tossi/o1-agent.env`) | `<node IP>:8098`, token required |

---

## TOSSI Core: the core side

### Network functions

All in the `tossi-core` namespace, from TOSSI Core's own chart (`deps/5gc/roles/core/files/tossi-core-chart`) with TOSSI's
images and patches (`deps/5gc/roles/core/files/`).

| NF | What it does here | TOSSI additions |
|---|---|---|
| AMF | N2 to the gNBs (SCTP 38412), registration, mobility | LCS for the LMF: Namf_Location, LPP over NAS, NRPPa over NGAP; SMS over NAS |
| SMF | PDU sessions, PFCP to the UPF | usage reporting rules (URR) to the eUPF; event exposure for the NWDAF |
| NRF | NF discovery | keeps an LMF's `lmfInfo` and default notification subscriptions |
| AUSF, UDM, UDR | authentication and subscriber data | TOSSI Core log format |
| NSSF | slice selection | |
| PCF | policy | mission-critical QoS: an app session naming an MCPTT ID gets voice 5QI 65, video 67, signalling 69, ARP 1 |
| NEF | network exposure ([deps/nef](deps/nef)) | certificate issued from the live core CA; optional |
| LMF | UE positioning for the AMF: Cell ID and NR E-CID | stable NF instance ID (from the machine ID), site cells in `core.lmf.cells`, E-CID quantities `cell-ID`, `rSRP` |
| NWDAF | analytics: NF_LOAD, SLICE_LOAD_LEVEL, NSI_LOAD_LEVEL, UEs per slice | patched into the chart (chart checksum is checked) |
| MCX | MCPTT, MCData, MCVideo + IdMS ([deps/mcx](deps/mcx)) | SIP domain from the PLMN's IMS domain; CA and users kept in `/var/lib/tossi/mcx`; takes over a hand-run MCX once |
| UPF | user plane | BESS (default) or eUPF; see below |
| MongoDB, Kafka | the core's database and message bus | Bitnami legacy images |

Every image is pinned in [release.yaml](release.yaml); the core values, NEF, eUPF and MCX all read their image from it.
An image is taken from the container runtime if that exact tag is already there, else pulled, else taken from a
`bundle/*.tar` (offline).

### User planes

| Mode | Datapath | Needs |
|---|---|---|
| BESS `af_packet` (default) | UPF pod with two macvlans, `access` (N3) and `core` (N6) | any server; uses the default-route NIC |
| BESS `af_xdp` | XDP sockets | kernel ≥ 5.4; native XDP driver to beat af_packet |
| BESS `dpdk` | DPDK poll-mode | a spare NIC with a DPDK driver, 4 GB hugepages, SSE4.2 |
| BESS `cndp` | CNDP | kernel ≥ 5.4, 2 GB hugepages |
| eUPF | eBPF/XDP on the pod interface | bpf filesystem; adds UE-pool route (table 200), NAT, MSS clamp 1360, URR |

One BESS image carries every mode. The deploy agent probes the host (`upf_modes.py`) and gives a verdict per mode
before anything changes. It never takes the server's own default-route NIC for DPDK, never edits the kernel command
line and never reboots: those are the operator's, and it says so. The fast modes pick two spare NICs after a
confirmation; a PF that already has VFs is never re-carved.

The UPF's host network (interfaces, gateways, UE-pool route, NAT, forwarding, static neighbours, a boot unit to put
it back) is planned by `netplan.py` from what the host is, shown to the operator, then applied and undone on destroy.

### How a core is deployed

The TOSSI Core deploy agent deploys from a **blueprint**: `defaults/tossi-core.yaml`, overridden only by the keys a
site file or the NMS Deploy form sets. One blueprint gives one fingerprint, so the same blueprint always deploys the
same core, a second deploy changes nothing, and a run that stopped halfway resumes where it stopped.

| Step | What | Undone on destroy |
|---|---|---|
| target | the release's inventory for the server (address, SSH user, interfaces) | no |
| kubernetes | kubeadm, Calico, Multus (skipped if a Ready cluster with Multus exists) | no |
| images | the release's images, stamped with the `release.yaml` checksum | no |
| upf-network | the UPF's host network (built-in planner) | yes |
| carry | subscribers from an earlier NMS moved into this one (once) | no |
| core | the network functions; healthy only when **every container of every pod** is Ready (up to 15 min) | yes |
| nms-address | the NMS's fixed address, kept at boot | yes |
| nms | waits for the NMS to answer | no |
| network-config | PLMN, slice, device group, gNB/UPF inventory and subscribers written through the NMS API | yes |
| nef, mcx | the extras; optional, so a failure does not roll the core back | yes |

Each step has a `check` (skip if done), `apply`, `health` (waited for) and, if owned, `undo`. Destroy runs the undos in
reverse and never touches the cluster, the NMS or the agents.

**Questions.** The CLI wizard and the NMS Deploy form render the same schema (`questions.py`). Only three are asked up
front: PLMN, subscribers, UPF mode. The rest sit behind "advanced settings", and every question has a recommended
answer, so accepting them all deploys a working core.

**Defaults:**

| Setting | Default |
|---|---|
| PLMN | 001-01 |
| Slice | `tossi-slice`, SST 1, SD 010203 |
| DNN | `internet` |
| UE pool | 172.250.0.0/16, DNS 8.8.8.8 / 1.1.1.1, MTU 1400 |
| QoS | 200 Mbps up, 1000 Mbps down, 5QI 9, ARP 6 |
| TAC | 1 |
| Extras | NEF, MCX and LMF on; CU/DU agents off unless chosen |
| Preflight | 4 CPUs, 8 GB RAM, 40 GB disk |

**Subscribers** (`subscribers.py`): enter your own SIMs, pick a public test SIM preset (TOSSI Core or OAI test SIM),
import the SIM vendor's CSV, or skip. Up to 5000. Keys are typed without echo and never printed or logged. Writing
goes through the NMS API the same way its own pages do: read first, write only what differs, never overwrite an
existing subscriber.

**The NMS is the core's configuration server.** The NFs read their configuration from it (`/nfconfig` on 5001), and
subscribers live in its database. One NMS serves every core.

**Self-update.** The release folder's `bundle/tossi-deploy-agent.tar.gz` is the deploy agent of that release. When it
differs from the running one, the new code must import in a separate process first, then it replaces the old one
(kept as `deploy_agent.prev`). Nothing swaps while a deploy runs.

### More than one server

- **Servers.** Every server the deploy agent reaches over SSH is listed on the NMS Servers page. Its Kubernetes
  (kubeadm, RKE2 or K3s) becomes a context in the RAN deploy agent's kubeconfig (`ran_contexts.py`), so the TOSSI RAN
  Deploy tab can put a RAN on any of them while the RAN deploy agent runs once, with the platform.
- **Core ↔ RAN link** (`ranlink.py`). It finds every deployed TOSSI Core and every RAN stack, says for each pair whether
  they work together, and offers to connect them, naming every change and the server it is made on. The RAN takes the
  core's values (AMF address, PLMN, TAC, SST/SD), never the other way round. It also adds the UPF's route back to the
  gNB's server and the SIMs simulated UEs need. Success is checked by the AMF holding an N2 association from the RAN's
  server.

### Verify and test

- `verify-core.yml` (`make tossi-verify`): node Ready; every `tossi-core` pod Ready; UPF ↔ SMF PFCP association
  (recycles `upf-0` on the pfcp-agent "datapath down" startup race); no restarting pods; AMF N2 exposed on the node
  address; NMS provisioning API answers; NEF registered with the NRF.
- `./tossi test`: the core health check (pods ready, UPF-SMF PFCP, AMF N2, subscriber API).

---

## The agentic side

There are two families of agents. All of them change nothing on their own unless the operator lets them.

| Family | Watches | Runs in | Driven by |
|---|---|---|---|
| **TOSSI ANAF** | TOSSI Core, the cluster and each RAN stack (its CU, DUs and layers) | `tossi-anaf` namespace | measured facts; an LLM for open diagnoses |
| **Deploy agent chat** | the RAN stacks and their deploy jobs | RAN deploy agent | the operator's questions |

### TOSSI ANAF components

| Component | Role |
|---|---|
| `master-agent` | the judge (`MASTER_MODE=judge`, every 30 s): collects facts from every agent, opens and closes incidents, decides what may act, keeps leases and act tokens. Its **fleet supervisor** starts the core/RAN agent templates for each stack it watches, on whichever server. Serves the status API the NMS reads (NodePort 30890) and the A2A endpoint. |
| `infra-agent` | **the executor**: the one agent allowed to change things (`TOSSIANAF_EXECUTORS=infra-agent`). Privileged with host PID, so it can `nsenter` for `crictl` / `systemctl`. Reads nodes, pods, logs and events cluster-wide; can delete pods. Runs the LAN scan for new servers. |
| `tossicore-cp-agent` | watches the control-plane NFs (readiness, registrations, KPIs) |
| `tossicore-upf-agent` | watches the user plane (PFCP association, data path, routes host vs UPF pod) |
| `ran-layers-agent` | one RAN stack: its CUs and DUs (pods, ConfigMaps, remote control) and their layers; repairs and layer changes with their undo, the AMF's readiness from the cp-agent as a dependency (see RAN layers agent below) |
| `toolgateway` | every tool call from every agent goes through it (`TOSSIANAF_TOOLGATEWAY_MANDATORY=1`), checked against the agent and operator tokens, and audited to `gateway-audit.jsonl` |
| `tossi-anaf-registry`, `tossi-anaf-orchestration` | the A2A-T spine: agent cards and discovery, and multi-agent orchestration (with its own LLM chat settings) |
| `tei-embed` | the embedding model (bge-m3 on CPU) the agents' learning memory uses |
| `tossi-anaf-sandbox` | optional: runs small stdlib-only programs an investigation asks for, over evidence it already read. No network (not even DNS), no cluster token, non-root, read-only root, 64 MB in-memory `/tmp` |
| Prometheus (`monitoring`) | scrapes every endpoint whose port is named `prometheus-exporter` (every NF and the UPF); the agents' KPIs read it; 7 days / 4 GB retention |

The core, UPF, CU and DU agents ship as Deployments at **0 replicas**: templates. The fleet supervisor scales them when
the operator watches a stack on a server, or when the deploy agent deploys one. An install keeps whatever the fleet is
running (its replica counts and per-site ConfigMaps).

All agents share a state folder on the control-plane node (`/var/lib/tossi-anaf`): memory, vectors, audit logs, the
downloaded embedding model.

### AIF for the TOSSI Agents (optional, off by default)

An admin turns it on in the NMS, on the AIF tab of the TOSSI Agents page. Each agent with a model then has its own identity (certificate, Keycloak
client, delegation on a ledger), and every tool call it makes goes through the AIF gateway to `toolgateway` on port 8443.
While it is on, `toolgateway` refuses calls that do not come from that gateway. The SMO ops agent and the RAN deploy
agent's chat, which run on the host, go through a local proxy (`aif-proxy`).

- It is a platform step of the deploy agent (`aif`, `deps/aif/aif.yml`; `make tossi-aif-install`, `-uninstall`, `-restart`,
  `-stop`, `-agent`, `-test`).
  `./tossi install` never turns it on; once on, it keeps it.
- It is separate from the AIF that UNMS's agents use, which the SMO page manages: own namespace, ports, folder
  (`/var/lib/tossi-nms-aif`), Keycloak and ledger. Nothing done to one changes the other.
- AIF itself (`smo/tossi-aif`) is used as released and never changed here. `deps/aif` works on its own copy, as the SMO agent does for UNMS: it adds
  the seven agents (`deps/aif/agents`) and gives that copy its own ports and folder (`deps/aif/files/own-ports.sh`).
- Turning it on needs 2 GB of free memory. If anything fails on the way, it is taken away again and the agents work as before.
- Turning on, renewing and repairing are the same fresh install. Its certificates last one year; from day 330 on the page
  shows that it must be renewed, and the next `./tossi install` renews it. Turning it off deletes everything it had, the
  ledger's history included; `toolgateway`'s own audit log stays.
- A restart restarts its pods in order (ledger, chaincode, services, proxy) and keeps every credential. The agents' tool calls
  are refused until it is back. A part that does not come back is named; renew AIF or turn it off then.
- One agent can be blocked: its identity is withdrawn on the ledger and AIF refuses every tool call it makes. A renewal blocks it
  again, but while the renewal runs (some minutes) no agent is checked, the blocked one neither. Turning AIF off ends every block.
  Restoring gives the agent a new identity and touches no other. Deleting an agent's credentials would not stop it: without them it
  works without AIF.
- A test lets every agent make one harmless call with its own identity and says for each whether AIF accepted or refused it.

**In an emergency** (the agents are stuck because of AIF, or turning it on hangs): the emergency stop on the AIF tab, or on the
server, also when the NMS or the deploy agent is down, in the release folder (it asks for sudo itself):

    make tossi-aif-stop KIND=disconnect

`disconnect` lets every agent work without AIF and leaves AIF's pods and logs for a look at the cause, `remove` also removes AIF, and
`job` ends the AIF job that runs now and undoes it. Each one first ends a running AIF job and needs nothing but `kubectl`. Its last
line says that the agents work as before AIF, or what is left. AIF then stays off until an admin turns it on again.

### How an incident is handled

```mermaid
flowchart LR
  F["facts<br/>NF ready, KPIs,<br/>PFCP, N2, pods"] --> M["master: judge"]
  M -->|"incident opened"| D["diagnose<br/>measured causes first,<br/>learned fixes, then the LLM"]
  D -->|"confidence ≥ threshold"| P["proposed fix"]
  P -->|"freeze off, not protected,<br/>within blast window"| X["infra-agent executes<br/>via toolgateway"]
  P -->|"needs an admin"| C["Changes: request<br/>for the operator"]
  X --> V["verify against facts"]
  V -->|"cleared"| L["learned fix stored<br/>(embedded, recalled next time)"]
  V -->|"not cleared"| D
```

1. **Detect.** Each agent self-monitors (every 20–60 s) and reports facts such as `nf-ready:amf` or a KPI.
2. **Judge.** The master opens an incident when facts fail. If the same problem comes back within a day of closing, it
   reopens the same incident; from the fifth time the incident is tagged as recurring: whatever closes it is not
   removing the cause.
3. **Diagnose.** Measured causes and learned fixes first. The LLM is used only for open diagnoses, and only through
   typed tools (`TOSSIANAF_LLM_TYPED_ONLY=on`). Without a model configured, the agents still work on measured causes and
   learned fixes. Tool results from an older agent build are not treated as evidence.
4. **Act.** Only the executor acts, and only if all of these hold:
   - actions are not frozen (`TOSSI ANAF.freeze: "off"`; `on` = watch and diagnose only);
   - the diagnosis confidence is at least 0.7 (0.8 for infra and the RAN agents);
   - the target is not protected (MongoDB, NRF, etcd, the registry and orchestration center);
   - it stays inside the blast window (600 s) and the state-change limit.
   
   A repair that needs an admin first (provisioning a SIM, for example) becomes a request on the Changes page instead.
5. **Verify.** A fix counts only when it changed something and the facts clear. An incident that clears by itself ends
   "Cleared, no fix", never with a fix that did not happen.
6. **Learn.** Every incident and fix is embedded (`AGENT_SEMANTIC_MEMORY=on`) into `vectors.db` and recalled for the
   next similar incident: the NMS shows these as Learned fixes.

**Never a gap during an update.** An agent update runs the new copy next to the old one (`maxSurge 1,
maxUnavailable 0`). The old one keeps acting until the new one has perceived once, then finishes its repairs and
hands over (stop grace 150 s). The master is `Recreate`: there is only ever one, because its leases and act tokens are
one file.

### Intent and change requests

- **Intent** (NMS › Intent): the operator writes what they want in plain words ("give slice X more downlink"). The
  master reads it (`understand.py`) into a change request, answering with the facts it cites (`Sources: [kpi:x,
  nf-ready:amf]`).
- **Change request**: one sentence, then exactly the parameter changes (`ocudu-cu: cu_cp.amf.addrs: A → B`), what
  stays as it is, "change nothing else", and the operator's own words. It carries its impact ("Active sessions drop for
  about 1 min 30 s" or "No interruption expected"), how it is checked, and how it is undone.
- **Run**: once confirmed, the executor applies it step by step (facts checked before, applied, checked after), rolls
  back on failure, and the NMS shows each step live and keeps the run log.

### Models, memory and knowledge

| What | Where it is set | Notes |
|---|---|---|
| LLM | NMS › AI model (Secret `tossi-anaf-models`), install default `TOSSI ANAF.llm` | any OpenAI-compatible server; tested before it is saved; saving restarts the agents. Empty = no model. |
| Model slots | `TOSSI ANAF.model_slots` (default 2) | concurrent calls per model server. Measured: 2 diagnosis-sized calls run as fast as one; 3–4 slow each down and diagnoses time out |
| Learning memory | `skillhub.db` (SQLite), `vectors.db`, `audit.jsonl` in `/var/lib/tossi-anaf` | embeddings from TEI; the bge-m3 model (~2 GB) downloads once on the first install, and TEI needs ~12 GB RAM |
| TOSSI KB | install question (`off` / `local` / `online`), then NMS › Knowledge base | packs: `base` (always), `core` (3GPP 23/24/29/33, SBI/PFCP/NAS/GTP-U/NGAP, core source code and quirks), `ran` (3GPP 36/38, O-RAN, FAPI, RAN source code and quirks). Local mode downloads the packs and runs TOSSI KB on this server. A wrong address or key keeps it off. |

Settings for TOSSI ANAF at install are under `TOSSI ANAF:` in [vars/main.yml](vars/main.yml): namespace, `freeze`,
`sandbox`, `llm`, the core's namespace and database, and the CU/DU names the RAN agents watch.

### RAN layers agent

One agent per RAN stack, in `tossi-anaf` beside the core agents (`ran-layers-agent`, a further stack's
`ran-layers-agent-<server>`, started by the master's fleet supervisor). Since 2026-12-07 it does what the CU agent, the
DU agent and the RAN team's layer agents (`ran-agents`) did; they are retired and removed on upgrade, and what the CU and
DU agents learned is its own (`AGENT_FORMER_NAMES`).

- **Watches:** every CU (combined or split CU-CP / CU-UP) and DU of its stack (N2, F1, E1, N3, cells, HARQ, BLER, RACH,
  fronthaul timing, the radio, the host prerequisites), and each layer: PHY, MAC, RLC, PDCP, RRC, slice, RU, on the
  layer agents' thresholds. A failing layer gets an AI specialist's recommendation (System › AI model).
- **Changes:** the CU and DU repairs, and the layer changes: bar/unbar and lock/unlock cells, slice ratio, SSB power, RU
  gain and TX time offset, UE scheduling, UE release, handover, mobility reports, link adaptation policy, gNB start-up
  settings, dApp state and config; the operator's own link adaptation reset and console command. Each returns its undo.
- **Safety:** every change goes through the tool gateway; changes that remove service, cannot be undone or restart the
  gNB need an admin's approval (Agents › Changes). A change with an expected effect is measured and undone when it made
  things worse, and its layer then needs approval for 6 hours. Every change and refusal is in a hash-chained log.
- **Brakes** (Agents › RAN layers agent): the autonomy level (observe, recommend, act) and the kill switch, which stops
  every change of its own, drops the autonomy to observe, puts link adaptation back off, deactivates every active dApp
  and declines its waiting requests. An admin's own action and the undo of its own change still run.

### RAN deploy agent chat

An LLM chat on the RAN deploy agent. It can read the environment, list and check stacks, read and save settings, pick
a core profile, run actions, follow jobs, read pods and logs, describe resources, diagnose and restart NFs. It changes
nothing without the operator's approval.

---

## The dashboard

Sidebar (`frontend/components/tossi/Sidebar.tsx`). Labelled sections fold; the Find box in the top bar searches every
page and opens a SIM by IMSI. A server picker in the top bar scopes the pages to one server.

| Section | Pages |
|---|---|
| Start | Overview, Alarms, Deploy, AI model, Knowledge base |
| TOSSI Core | Subscribers, gNB inventory, Core KPIs |
| TOSSI RAN | KPIs, Alarms & events, Logs, UE simulator · Scenario builder, Scenes · ISAC, AI studio |
| TOSSI Agents | Agents, Incidents, Changes, Intent |
| ML Training | Training runs, Datasets, Evaluations |
| System | Servers, Users (admin only) |

The page rules everywhere: data is read live from the deploy agents, the NMS backend, TOSSI Agents and the RAN
backend, never made up. Health counts only when measured: a silent agent reads "Not measured", never "Healthy". Times
are 24-hour in the operator's chosen zone. Exports never contain keys.

### Start

- **Overview:** is the network OK, where along the service path it breaks, and what waits for the operator. Leads with
  the service: active alarms, UEs, traffic, gNBs on N2, core functions. A "Build your network" row offers TOSSI Core,
  TOSSI RAN and the agents' setup at any time.
- **Alarms:** every fault from every source in one list, worst first: what, where, since when, who is on it, and a
  link to the page that acts on it. Exports to CSV. A source that does not answer reads "not connected", not as an
  outage.
- **Deploy:** tabs **TOSSI Core** and **TOSSI RAN**.
  - TOSSI Core: the deploy form (PLMN, subscribers, UPF mode, then advanced settings), checked before it is sent (a UE
    pool must be a valid private IPv4 network, outside reserved ranges). The UPF mode list says what each datapath is
    and what it needs from the server. The deploy agent's log shows as a terminal, each step named.
  - TOSSI RAN: see [Deploying a RAN stack](#deploying-a-ran-stack).
- **AI model:** the model server the agents use, tested before saving; how busy it is (calls in flight, investigations
  holding model time, how many wait); fine-tuned versions made here.
- **Knowledge base:** TOSSI KB off, local or online; in local mode pick the packs (core and RAN preselected for what the
  server runs), and the deploy agent downloads them and starts TOSSI KB.

### TOSSI Core

- **Subscribers:** the SIMs the core serves, with device groups and slices. The list never holds a key: Ki and OPc are
  read one SIM at a time on request. Shows where each SIM is attached on TOSSI RAN now (`PCI 1 · RNTI 0x4603`). CSV
  export of identities and groups only.
- **gNB inventory:** the gNBs connected over N2 now, and the tracking areas the core serves.
- **Core KPIs:** the core agents' live readings for the control plane and user plane.

### TOSSI Agents

- **Agents:** **Overview**: how every agent stands, the topology (the MDO, a column per family headed by its domain's
  MAO, the shared services) and what the agents may do. Then a tab per family: **Core agents**, **RAN agents** (with the
  RAN layers agent's autonomy level, kill switch, layers and change log), **Infrastructure agents**, **SMO agents** (the
  SMO team's six). Each family tab: its requests for an admin (approved or declined there), every agent with all its
  checks (failing first; a silent agent's are its last report) and recent actions, and its open incidents. **Control**:
  install, reinstall and turn on and off every part.
- **Incidents:** every incident's steps as the agents recorded them, how long it took and how it ended (fixed, cleared
  without a fix, still open), the recurring tag, and a summary of what is open and what was resolved in 24 h.
- **Changes:** change requests with their exact parameter changes, impact, plan, check and undo, and the executor's
  run log; requests that need an admin; **Learned fixes** and **History** (the journal).
- **Intent:** write an intent, see how the agents read it, confirm, and follow the run step by step. An intent in
  progress survives leaving the page.

### System

- **Servers:** every server TOSSI reaches: what it is, how and since when, its stacks, the agents on it and its first
  problem. Tick which stacks the agents watch (stacks the deploy agent installed are always watched). A LAN scan,
  run by the infra agent, finds new servers.
- **Users:** accounts and roles. Admins can deploy, add servers and manage accounts; an admin account is never deleted
  here. The first person to open a new NMS creates the admin account.

### ML Training

Training runs, Datasets, Evaluations: the models fine-tuned for the agents (shared with the AI model page).

---

## TOSSI RAN

### Dashboard pages

- **KPIs:** tabs Overview, KPIs, Cells, UEs. Each tab is its own route, so links like `/ran/cells?pci=1` work.
- **Alarms & events:** one-shot RAN events (process and UE starts, error lines).
- **Logs:** live layer telemetry and log files; every run's files are kept.
- **UE simulator:** set a UE count and add UEs; a Config tab with the SIMs (IMSI, K, OPc), PDU session, radio and image;
  Ping and Speed (iperf3) tests from the UE's tunnel; a handover button; one console pane per gNB.
- **ISAC:** Live stack (range-Doppler map), Simulation, RT simulation.
- **AI studio** (`components/tossi/ai`), the AI-RAN model lifecycle collect → train → shadow → closed loop:
  - **Datalake:** every dataset the RAN runs left behind. The RAN live backend copies each RAN pod's files every minute
    into `TOSSI_RAN_RUNS_DIR` (`/var/lib/tossi/ran-runs`); AI studio lists the DU's ML datasets (`bsr_ml_dataset_*`,
    `csi_ml_dataset_*`, `ul_mcs_dataset_*`), ISAC recordings and the simulation's files, with preview, download, keep
    (never pruned) and delete. API: `/api/ran/ai/...` (`frontend/live/ran-ai.mjs`).
  - **ML model training:** pick datasets and train. The RAN deploy agent runs a Kubernetes Job of the `tossi-ran-ml`
    image (OCUDU's `ml/training`, tossi-ran-helm `images/tossi-ran-ml`) on the selected cluster, a GPU node for the CSI
    GRU when there is one; datasets are copied in and the model out. Models (with the trainer's held-out metrics),
    uploads, benchmarks against baselines, and **Use on stack** (shadow or closed loop: the model reaches the DU as a
    ConfigMap). The **ML agent** beside it does the same on request, each change after an admin's approval. API:
    `/api/ran/deploy/ml/...`, chat `/api/ran/deploy/agent/ml`.
  - **Simulation:** an AI-RAN stack over a scene's Sionna channel: export the scene's channel (paths, KPIs), run the
    stack's CU + DU + UEs over the gNB → UE link (the sionna DU image, `LIVE_CHANNEL`), record the DU's per-UE metrics
    beside the link's numbers. Scenes are drawn on Scenario builder. Runs on the ISAC simulation service
    (`isac-sim`, `/api/ran/isac-sim/api/ai/...`).
  - The stacks: `ai-ran-bsr`, `ai-ran-csi`, `ai-ran-mcs` (Deploy › TOSSI RAN, AI-RAN row), settings `ML_MODE`,
    `MODEL`, `SIM_UE`.
- Scenario builder and Scenes are the ported Sionna twin; the ISAC simulation tabs are placeholders for now.

### Deploying a RAN stack

- **Deploy › TOSSI RAN › RAN stacks:** a flowchart picker over RADIO, SPLIT, OPTION, NTN, L1, TOSSI L1 and AI-RAN.
  **ISAC** has its own tab.
- A picked stack has the buttons **Check, pull & deploy**, **Check**, **Pull images**, **Deploy**, **Stop**, and the tabs
  **Readiness**, **Configs**, **Job log**, **Components**, **History** (ISAC adds **Visualizer**).
- **Configs › Edit** opens a drawer editor on the stack's values or config file. Saves are YAML-checked, the old version
  is backed up, and the change applies at the next deploy.
- The target cluster (any connected server's kubeconfig context) is picked here.

### Stacks

Every RAN process runs from an image through Helm charts (`tossi-ran`, `tossi-ran-cu`, `tossi-ran-du`,
`tossi-ran-rfsim-testbed`, `oai-nrue-rfsim`, `srsue-zmq`, `leo-tracker`, `isac-node`, `tossi-ran-ru-emulator`). The
deploy agent discovers the core, AMF, node and bind address on each cluster; any of them can be overridden per stack.

| Group | Stacks |
|---|---|
| Simulation | rfsim gNB, rfsim CU/DU over F1, rfsim Xn handover, NTN GEO, NTN LEO, NTN intra- and inter-gNB handover, NTN positioning (NRPPa/PRS to the LMF) |
| UE simulator | simulated OAI UEs on a running rfsim gNB |
| Radio & RAN | split 8 with USRP B210 / X310 / N310 (gNB or CU+DU); split 7.2x with an O-RU over DPDK and PTP (gNB, CU+DU, ACC100 FEC, GPU fronthaul, socket and SR-IOV examples) |
| ISAC | LiteON gNB + ISAC node on a USRP X410 with live range-Doppler; replay from a recording |

The image is picked from `radio.mode` × `image.variant` (rfsim, sionna, SDR, commercial, ACC100, GPU PRACH, GPU inline).
Images need an x86-64-v4 (AVX-512) CPU.

Core profiles: `oai-cn5g`, `tossicore`, `open5gs` (and TOSSI Core through the core ↔ RAN link). Inter-gNB handover needs
NGAP Path Switch (TOSSI Core or Open5GS).

### gNB features the dashboard relies on

- remote-control endpoints and JSON metrics per layer (DU low, RLC, PDCP, RRC, NGAP, RU);
- an in-DU link-adaptation policy hook (`agent_policy_set`), reported back in the scheduler metrics;
- NTN configs with E-CID and TOSSI core overlays.

---

## TOSSI SMO

The O-RAN SC SMO (ONAP, the Non-RT RIC and the SMO's own services) is deployed from the NMS, **TOSSI SMO › Deploy**, by the SMO
deploy agent, as TOSSI Core is by the core's. `./tossi install` only installs the agent (the optional `smo-agent` step); it
installs no SMO.

- **What it installs:** `it/dep`'s `smo-install` at the commit [release.yaml](release.yaml) pins (`release.smo`: the `n-release`
  branch, which has no tag). The operator chooses the components (the Full SMO is preselected).
- **How it behaves:** one click installs everything. It judges the pods only after the install has ended, gives errors 10 minutes to
  clear, then cleans up and installs once more. After that the SMO is `healthy`, `up with problems` (the operator keeps it or
  reinstalls it) or `failing`. Once it has been healthy the agent only watches it.
- **What it never does:** touch a namespace or a volume it did not make, adopt or remove an SMO it did not install, run
  `uninstall-all.sh`'s `kubectl delete pv --all` on this shared cluster, or change the firewall.
- **Needs:** about 20 CPUs and 64 GB of memory free beyond the platform, and Kubernetes 1.30 or newer (the platform installs 1.36).
- **Copy it in for a release:** `rsync -a nms185/smo-agent/ <release>/smo/smo-agent/` (the folder is gitignored, like `ran/`).

## TOSSI NRT RIC

The O-RAN SC Near-RT RIC (the platform's appmgr, e2mgr, e2term, A1 and O1 mediators, Kong and the rest) is deployed from the NMS,
**Deploy › TOSSI NRT RIC**, by the Near-RT RIC deploy agent, as TOSSI Core and the SMO are. `./tossi install` only installs the agent
(the optional `ric-agent` step); it installs no RIC.

- **What it installs:** `ric-plt/ric-dep` at the commit [release.yaml](release.yaml) pins (`release.ric`: the `m-release` branch; the N
  release of the Near-RT RIC does not exist, N reuses M), in the namespaces `ricplt`, `ricinfra` and `ricxapp`, with its own Kong
  ports (32180 and 32543) and ingress class so that it never takes the ports of the SMO's Kong.
- **Where:** on this server or on any server the agents reach over SSH (the Servers page); nothing has to be installed there first.
  The RIC may share a server with the SMO. **It never goes on a server that runs the RAN**, and the agent refuses one.
- **How it behaves:** like the SMO agent: it checks the server first and changes nothing if a check fails, installs, judges the pods
  and then asks the RIC itself (appmgr, the A1 mediator and e2mgr through Kong) before it says `healthy`, heals the first install
  once, and after that only watches. It never touches a namespace or a volume it did not make, and never adopts a RIC it did not install.
- **Link to the SMO:** the agent reports where the RIC's A1 interface is (`GET /api/ric/registration`); the SMO deploy agent
  (`TOSSI_SMO_RIC_URL`, `TOSSI_SMO_RIC_TOKEN`, set by [deps/smo](deps/smo)) puts it into the PMS, using the in-cluster address when the
  RIC is in the SMO's cluster and the Kong address when it is not.
- **Copy it in for a release:** `rsync -a nms185/ric-agent/ <release>/ric/ric-agent/` (the folder is gitignored, like `smo/`).

## O1 integration

The O1 integration agent connects a RAN to the SMO over O1 and keeps checking that it works. It runs on the **platform's
server**, next to the other deploy agents, and reaches an SMO on that server or on any other (SDNC on NodePort 30267, the VES collector on
30417, and the SMO's cluster over SSH with the agents' key). It is installed by the optional `o1-agent` step
([deps/o1](deps/o1)), and is used from the NMS, **TOSSI O1** (Overview, Setup), through `/api/o1`. `./tossi install` installs only the
agent; it connects no RAN.

- **What it does for each RAN:** puts one pod on **the RAN's own cluster** (the NETCONF server and the O1 adapter, both from
  `docker.io/tossifoundation`, pinned in [release.yaml](release.yaml) `release.o1`), mounts the RAN in SDNC, and checks the data path
  link by link: gNB, pod, adapter, SDNC mount, configuration (CM), faults (FM, over VES) and performance data (PM). The first broken link
  is the one it reports, with its cause, the fix and who does it (the agent, the RAN's operator, the SMO's or an admin).
- **What it touches on the RAN:** one namespace of its own (`tossi-o1`, reached with a kubeconfig of an account that can work only there;
  `tools/onboard-ran.sh` makes it). The gNB is not restarted or reconfigured, with **one documented exception: the deep verify** writes a
  slice policy value (`RRMPolicyRatio`) through SDNC to the live gNB, waits for the gNB to acknowledge it and puts the old value back. The
  NMS asks an admin to confirm it.
- **Which SMO:** the agent asks the SMO deploy agent which servers have an SMO; no address is configured. With one SMO every RAN uses it.
  With several, each RAN's SMO is chosen on the Setup page (`smo` in `/api/o1/rans`), and a deploy without a choice stops at the check. A
  connected RAN stays on its SMO: stop it, choose another, deploy.
- **Next to the RAN rule:** the only thing it puts on a RAN's cluster is the O1 pod. The SMO and the Near-RT RIC are never installed on
  a server that runs the RAN (their agents refuse one).
- **Settings:** `/etc/tossi/o1-agent.env` (root only: the tokens, and `TOSSI_O1_SDNC_PASSWORD` and `TOSSI_O1_VES_HOST`, which are
  only about an SMO on this server). If `o1-agent/start.sh`
  already runs the agent, the playbook takes the same unit name over, keeps that file and adopts its token, and the agent's state in
  `/var/lib/tossi/o1-agent` (the RANs and their kubeconfigs) stays. No SDNC password needs setting: the agent reads it from
  the SMO's own Secret (`o1_agent.sdnc_password` in `vars/local.yml` overrides it for an SMO on this server).
- **Copy it in for a release:** `rsync -a nms185/o1-agent/ <release>/o1/o1-agent/` (the folder is gitignored, like `smo/`).

## Known gaps

- The FAPI split (L1 + xFAPI + L2) has no image yet.
- Every `ntn-*` stack ran on 26.10 (2026-11-15); `ntn-ho-inter` needs a core with NGAP Path Switch. Most split 8, ACC100, GPU and live ISAC stacks are untested.
- The RAN deploy agent service sets no `TOSSI_OCUDU_RAN`, so stacks that read OCUDU configs (rfsim-ho, every ntn-*)
  fail their check until it points at an OCUDU-RAN tree.
- `what_if` waits on the digital twin.
- A core on another server than the NMS (`nms.remote_cores`) is not supported yet.
- The BESS UPF build with NWDAF event exposure (`upf-pfcp …-nwdaf2`) is ready but not pinned until tested.
- A new `kubeadm init` drops the relaxed kubelet eviction and image-GC thresholds; they are not in the installer's
  `KubeletConfiguration` yet.
