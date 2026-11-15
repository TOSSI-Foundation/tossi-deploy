# tossi-deploy

One-command installer for TossiCore, an open 5G standalone core.

`./tossi install` takes a plain Ubuntu machine to a running, tested 5G core:
it installs Kubernetes (kubeadm, Calico, Multus), loads the TossiCore images, deploys the core,
checks every network function and runs an end-to-end test with simulated UEs.
On a 16 GB VM this takes about 12 minutes.

## What gets installed

| Function | Image (from `release.yaml`) |
|---|---|
| AMF | `tossi/amf:3.3.2` |
| SMF (with usage reporting, URR) | `tossi/smf:4.3.3` |
| NRF | `tossi/nrf:3.1.3` |
| AUSF, UDM, UDR, NSSF | `tossi/ausf`, `tossi/udm`, `tossi/udr`, `tossi/nssf:3.1.2` |
| PCF | `tossi/pcf:3.2.2` |
| NEF | `tossi/nef:1.2.5` |
| UPF, default | BESS UPF, `tossi/upf-bess` + `tossi/upf-pfcp:2.6.3` |
| UPF, optional | eUPF (eBPF/XDP), `tossi/eupf` |

MongoDB and Kafka run alongside the core. Everything goes into the `tossi-core`
Kubernetes namespace.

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

A successful run ends with:

```
TOSSI CORE VERIFY: PASS
Ue's Passed: 5, Ue's Failed: 0
TEST PASS
TossiCore 0.1.0-dev installed in 12 min 23 s (AMF N2 at <node IP>:38412)
```

Point a gNB at the AMF address printed on the last line.

## Install options

```bash
./tossi install --upf eupf     # eBPF user plane instead of BESS
./tossi install --no-nef       # skip the NEF
./tossi install --no-test      # skip the gnbsim end-to-end test
```

The installer detects the network settings of the machine it runs on. Override
them with environment variables:

| Variable | Default |
|---|---|
| `IFACE` | interface on the default route |
| `NODE_IP` | IPv4 address of that interface (the AMF N2 address) |
| `RAN_SUBNET` | `172.20.0.0/16`, or `172.30.0.0/16` if 172.20 is already in use |

```bash
IFACE=ens18 NODE_IP=10.0.0.5 ./tossi install
```

### TossiKB (optional)

TossiKB is the agents' knowledge base for the 5G core and RAN: the 3GPP
specifications, how the core and RAN software implement them, and their code and
logs. On a terminal, the first install asks once:

```
TossiKB [off/local/online] (off):
```

`off` installs nothing and the agents work as they do without it. `local` (a
TossiKB on your own network) and `online` (one run for you, over the internet) ask
for its address and key, and test them before keeping them; a wrong address or key
keeps TossiKB off and the install goes on. Change it later on the NMS Knowledge
base page; the agents pick it up by themselves. Without a terminal nothing is
asked. To answer on the command line (the key from the environment, never on the
command line):

```bash
TOSSI_KB_KEY=<key> ./tossi install --kb local --kb-url 100.64.0.5:16080
```

Running `./tossi install` again is safe. Healthy parts are left alone, and a core
release left half installed by an earlier run is removed and installed again.
Switching between `--upf bess` and `--upf eupf` on an installed core swaps the
user plane in place.

## Commands

| Command | What it does |
|---|---|
| `./tossi install [options]` | Install or update everything (see above) |
| `./tossi test` | Run the gnbsim end-to-end test again |
| `./tossi status` | Show the release, the user plane and every pod with its image |
| `./tossi uninstall` | Remove the core, keep Kubernetes |
| `./tossi uninstall --all` | Remove the core and Kubernetes |
| `./tossi bundle` | Save the TOSSI images to `bundle/tossi-images.tar` |
| `./tossi preflight [bess\|eupf]` | Check this host only |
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
| `core.upf.type` | `bess` or `eupf` (same as `--upf`) |
| `core.upf.default_upf.ue_ip_pool` | UE address pool, default `192.168.100.0/24` |
| `core.upf.mode` | BESS mode, `af_packet` or `dpdk` |
| `core.upf.eupf.attach` | XDP mode, `generic` or `native` |
| `core.mongodb.probe_timeout` | Raise on slow or busy hosts if MongoDB restarts |
| `nef.enabled` | NEF on or off (same as `--no-nef`) |
| `proxy`, `airgapped` | HTTP proxy and offline apt settings, see below |

Other deployment layouts (external gNB, separate gnbsim servers, multiple UPFs,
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

The proxy is applied to Ansible downloads, Docker on the gnbsim host and the containerd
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
| `deps/gnbsim` | gnbsim, used by `./tossi test` |
| `deps/common` | Shared preflight checks |

## Notes

- The installer replaces `~/.kube/config` with the cluster's kubeconfig. Save your
  own first if you have one.
- Hosts that were set up with Aether OnRamp before have `aether-*` network units;
  the installer removes them and creates the `tossi-*` ones.
- Kubernetes runs as a single node. Multi-node clusters work through `hosts.ini`
  and the `make` targets, but `./tossi` configures node1 only.

## License

Apache-2.0, see [LICENSE](LICENSE). tossi-deploy is based on
[Aether OnRamp](https://github.com/opennetworkinglab/aether-onramp); upstream
copyright notices are kept in the files they came with.
