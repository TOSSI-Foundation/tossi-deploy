<!-- SPDX-FileCopyrightText: 2026 TOSSI Foundation -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

<p align="center">
  <img src="docs/images/tossi_logo.webp" width="96" alt="TOSSI logo">
</p>

<h1 align="center">TOSSI Deploy</h1>

<p align="center">
  One-command installer for the TOSSI platform and TOSSI Core, an open 5G standalone core.
</p>

<p align="center">
  <a href="https://tossi.org/docs/"><b>Documentation</b></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/TOSSI-Foundation/TOSSI-CORE">TOSSI Core</a>
  &nbsp;·&nbsp;
  <a href="#quick-start">Quick start</a>
</p>

## Overview

`./tossi install` takes a plain Ubuntu machine to a running TOSSI platform in a few
minutes: Kubernetes (kubeadm, Calico, Multus), the TOSSI NMS, the TOSSI agents and the
deploy agents. You then deploy TOSSI Core from the NMS, on this server or on any server
you connect to it.

The installer is built on Ansible and started from
[Aether OnRamp](https://github.com/opennetworkinglab/aether-onramp); the `make` targets,
`hosts.ini` and the roles under `deps/` keep the OnRamp layout.
[PLATFORM.md](PLATFORM.md) describes what is installed and how the pieces work together.

## What gets installed

| Part | What it does |
|---|---|
| Kubernetes | kubeadm, Calico and Multus, unless the server already runs a cluster (see `--k8s`) |
| TOSSI NMS | the web console, at `http://<this server's address>:5000` |
| TOSSI agents | watch the network, find faults and repair them |
| Deploy agents | deploy TOSSI Core, the RAN, the SMO and the Near-RT RIC from the NMS |
| Learning memory | the agents' knowledge search (only when the server has 7 GB of memory free for it) |

TOSSI Core itself (AMF, SMF, NRF, AUSF, UDM, UDR, NSSF, PCF, NEF, the UPF, MongoDB and
Kafka, and optionally our IMS and MCX) is deployed from the NMS **Deploy > TOSSI Core**
page into the `tossi-core` namespace. Every image is pinned in `release.yaml`.

## Requirements

- Ubuntu 22.04, 24.04 or 26.04, kernel 5.15 or newer
- 4 or more CPUs with AVX (MongoDB needs it), 16 GB RAM, 15 GB free disk
- sudo, no active host firewall (ufw), IPv6 not disabled
- For the eUPF: the bpf filesystem (standard on these kernels)

`./tossi preflight` checks all of this without changing anything.

## Quick start

```bash
git clone https://github.com/TOSSI-Foundation/tossi-deploy.git
cd tossi-deploy
./tossi install
```

If sudo asks for a password, export it first. It is read from the environment
and never written to disk:

```bash
export TOSSI_SUDO_PASS='<sudo password>'
./tossi install
```

The install prints one line per step and ends with the NMS address. The agents,
the metrics and the learning memory finish in the background a few minutes later.
Then open the NMS, go to **Deploy > TOSSI Core**, choose your network (PLMN, slice,
data networks, user plane) and press **Deploy**. Point a gNB at the AMF address the
NMS shows.

## Install options

| Option | Meaning |
|---|---|
| `--core`, `--ran`, `--smo` | install only those deploy agents (the core's always); a new server gets all of them |
| `--all` | every deploy agent |
| `--nms-ip <address>` | open the NMS at another address of this server |
| `--k8s use\|replace\|stop` | another Kubernetes already runs here: use it, replace it, or stop it (asked only then) |
| `-v`, `--verbose` | show every task, command output and image download as it happens |

Running `./tossi install` again is safe: it updates what the release changed and
leaves the rest alone. An agent you turned off in the NMS stays off.

## Commands

| Command | What it does |
|---|---|
| `./tossi install [options]` | Install or update the platform (see above) |
| `./tossi add --ran \| --smo` | Add a product's deploy agent later |
| `./tossi test` | Core health check (pods, PFCP, N2, subscriber API) |
| `./tossi status` | Pods, user plane, images and the deploy agent's view |
| `./tossi uninstall` | Remove the platform (NMS, agents, deploy agents); it stops while TOSSI Core still runs on a server |
| `./tossi uninstall --with-stacks` | The same, removing the deployed stacks first |
| `./tossi uninstall --all` | Also remove Kubernetes from this server |
| `./tossi bundle` | Save the TOSSI images to `bundle/` for offline installs |
| `./tossi preflight` | Check this host only, changing nothing |
| `./tossi version` | Print the release version |

## Releases and images

`release.yaml` is the release. It pins every image the installer deploys, and the
core values, the eUPF and the NEF all read their images from it. To ship a new
build of a network function, change its line in `release.yaml`.

Each image is taken from the first place it is found:

1. the cluster's container runtime (already loaded)
2. an image bundle in `bundle/*.tar`
3. its registry

For a machine without registry access, run `./tossi bundle` on a machine that has
the images, copy the repo together with `bundle/`, then run `./tossi install`.

## User planes

**BESS** (default) runs the UPF as a pod with two macvlan interfaces, `access`
(N3) and `core` (N6), on the node's data interface. The node routes the UE pool
to the UPF's core interface and NATs it to the internet.

**eUPF** runs the UPF datapath in XDP on the pod interface. The installer adds what
it needs on the node:

- a route for the UE pool to the eUPF pod (routing table 200, so the CNI does not remove it)
- NAT for the UE pool, and no NAT for GTP-U towards the RAN subnet
- a TCP MSS clamp (`core.upf.eupf.mss`, default 1360), because XDP cannot fragment
- Calico set to accept pod traffic from the UE pool
- systemd-networkd set to keep routing rules it did not create

The SMF sends usage reporting rules to the eUPF. Thresholds and quotas are in
`core.upf.eupf.urr` in `vars/main.yml`; per-subscriber usage is stored in MongoDB
(`tossi_smf`, collection `smf.data.subUsage`).

## Configuration

`vars/main.yml` holds the defaults. The installer copies it to `vars/local.yml`,
fills in this host's values and uses that copy, so `vars/main.yml` stays as
shipped. Settings you may want to change:

| Key | Meaning |
|---|---|
| `core.upf.type` | `bess` or `eupf` (the NMS Deploy page chooses it for a deploy from the NMS) |
| `core.upf.default_upf.ue_ip_pool` | UE address pool, default `192.168.100.0/24` |
| `core.upf.mode` | BESS mode, `af_packet` or `dpdk` |
| `core.upf.eupf.attach` | XDP mode, `generic` or `native` |
| `core.mongodb.probe_timeout` | Raise on slow or busy hosts if MongoDB restarts |
| `nef.enabled` | NEF on or off |
| `proxy`, `airgapped` | HTTP proxy and offline apt settings, see below |

Other deployment layouts (external gNB, multiple UPFs,
SR-IOV/DPDK, IMS DNN) are in `vars/main-*.yml`, described in
[vars/README.md](vars/README.md). These run through `make` targets
(`make tossi-k8s-install`, `make tossi-5gc-install`, ...) and `hosts.ini`.

### Behind a proxy

```yaml
proxy:
  enabled: true
  http_proxy: "http://proxy.example.com:3128"
  https_proxy: "http://proxy.example.com:3128"
  no_proxy: "localhost,127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,10.42.0.0/16,10.43.0.0/16,.svc,.svc.cluster.local,.cluster.local"
```

The proxy is applied to Ansible downloads, Docker and the containerd
container runtime.

### Without upstream apt mirrors

```yaml
airgapped:
  enabled: true
```

This skips every `apt update`. The required packages must already be installed.

## Repository layout

| Path | Contents |
|---|---|
| `tossi` | The installer |
| `release.yaml` | Image pins for this release |
| `images.yml` | Loads the release images into the cluster |
| `verify-core.yml` | Health checks run after install |
| `vars/` | Settings and deployment layouts |
| `deps/k8s` | kubeadm (Calico, Multus) and Helm |
| `deps/5gc` | Core chart values, host networking (router role), BESS UPF and eUPF |
| `deps/nef` | NEF deployment |
| `deps/common` | Shared preflight checks |
| `deps/TossiANAF` | The TOSSI agents (TOSSI ANAF), their metrics and learning memory |
| `deps/agent-control` | Turns the deploy agents on and off for the NMS |
| `deps/ims`, `deps/mcx`, `deps/senf` | Optional TOSSI Core parts: IMS, MCX and the sensing function |
| `deps/ran`, `deps/smo`, `deps/ric`, `deps/o1`, `deps/smo-ops` | The RAN, SMO, Near-RT RIC, O1 and SMO ops agents on this server |
| `ran/`, `smo/`, `ric/`, `o1/`, `smo-ops/`, `ims/` | The release's copies of those agents and their charts, and of the IMS configuration |
| `bundle/` | The deploy agent of this release; image bundles from `./tossi bundle` |
| `catalog/` | Component catalog for external tooling (not read by the installer) |
| `tools/` | Release and migration scripts |

## Notes

- The installer replaces `~/.kube/config` with the cluster's kubeconfig. Save your
  own first if you have one.
- Hosts that were set up with Aether OnRamp before have `aether-*` network units;
  the installer removes them and creates the `tossi-*` ones.
- Kubernetes runs as a single node. Multi-node clusters work through `hosts.ini`
  and the `make` targets, but `./tossi` configures node1 only.

## License

TOSSI Deploy is licensed under the Apache License, Version 2.0 (see [LICENSE](LICENSE)). It is derived from
Aether OnRamp (Apache-2.0); files from OnRamp keep their notices. The release copies under `ran/` and `ims/`
contain files under BSD-3-Clause-Open-MPI, BSD-3-Clause-Clear and GPL-2.0-or-later. Each file states its own
licence in its header, in a `.license` file next to it or in [REUSE.toml](REUSE.toml) (the repository follows the
[REUSE](https://reuse.software) specification), and [NOTICE](NOTICE) lists the third-party material. The images and
charts the installer downloads keep their own licences.

## References

| Project | Use in this repository | Licence |
|---|---|---|
| [Aether OnRamp](https://github.com/opennetworkinglab/aether-onramp) | Base of the installer: Ansible roles, `make` targets, inventory and variables | Apache-2.0 |
| [TOSSI Core](https://github.com/TOSSI-Foundation/TOSSI-CORE) | The 5G core it installs | Apache-2.0 |
| [TOSSI RAN Helm](https://github.com/TOSSI-Foundation/tossi-ran-helm) | RAN charts and the RAN deploy agent (`ran/`) | Apache-2.0, BSD-3-Clause-Open-MPI |
| [TOSSI ANAF](https://github.com/TOSSI-Foundation/TOSSI-ANAF) | The TOSSI agents and the RIC, SMO, O1 and SMO ops agents | Apache-2.0 |
| [TOSSI AIF](https://github.com/TOSSI-Foundation/tossi-aif) | Agent Identity Fabric (`smo/tossi-aif`) | Apache-2.0 |
| [TOSSI Kamailio](https://github.com/TOSSI-Foundation/kamailio) | IMS P-, I- and S-CSCF configuration (`ims/`) and image | GPL-2.0-or-later |
| [Ansible](https://github.com/ansible/ansible) | Runs the installer's playbooks | GPL-3.0 |
| [Kubernetes](https://github.com/kubernetes/kubernetes) (kubeadm) | The cluster | Apache-2.0 |
| [RKE2](https://github.com/rancher/rke2) | Optional Kubernetes distribution (`k8s.distribution: rke2`) | Apache-2.0 |
| [Calico](https://github.com/projectcalico/calico) | Cluster network (CNI) | Apache-2.0 |
| [Multus CNI](https://github.com/k8snetworkplumbingwg/multus-cni) | Extra interfaces for the UPF | Apache-2.0 |
| [Helm](https://github.com/helm/helm) | Installs the charts | Apache-2.0 |
| [SD-Core Helm charts](https://github.com/omec-project/sdcore-helm-charts) | Base of the TOSSI Core chart (`deps/5gc/roles/core/files/tossi-core-chart`) | Apache-2.0 |
| [Bitnami charts](https://github.com/bitnami/charts) | MongoDB and Kafka sub-charts of the TOSSI Core chart | Apache-2.0 |
| [MongoDB](https://github.com/mongodb/mongo) | TOSSI Core and NMS database | SSPL-1.0 |
| [Apache Kafka](https://github.com/apache/kafka) | Message bus of the TOSSI Core chart | Apache-2.0 |
| [eUPF](https://github.com/edgecomllc/eupf) (Edgecom) | eUPF Helm chart (`deps/5gc/roles/core/files/eupf-chart`) | Apache-2.0 |
| [Kamailio](https://github.com/kamailio/kamailio) | IMS CSCFs | GPL-2.0-or-later |
| [rtpengine](https://github.com/sipwise/rtpengine) | IMS media relay | GPL-3.0 |
| [Prometheus](https://github.com/prometheus/prometheus) | Metrics the agents read | Apache-2.0 |
| [Text Embeddings Inference](https://github.com/huggingface/text-embeddings-inference) | Embedding server of the agents' learning memory | Apache-2.0 |
| [O-RAN SC ric-dep](https://github.com/o-ran-sc/ric-plt-ric-dep) | Near-RT RIC installed by the RIC agent | Apache-2.0 |
| [O-RAN SC it/dep](https://github.com/o-ran-sc/it-dep) | SMO (O-RAN SC and ONAP components) installed by the SMO agent | Apache-2.0 |
| [ONAP](https://www.onap.org/) | SMO components installed through it/dep | Apache-2.0 |
| [OCUDU](https://gitlab.com/ocudu/ocudu) | Base of TOSSI RAN; upstream of the RAN charts | BSD-3-Clause-Open-MPI |
| [OpenAirInterface](https://gitlab.eurecom.fr/oai/openairinterface5g) | Simulated UEs in the RAN test charts (images only) | OAI Public License |
| [srsRAN 4G](https://github.com/srsran/srsRAN_4G) | srsUE in the RAN test charts (images only) | AGPL-3.0 |
