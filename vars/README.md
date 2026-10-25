# tossi-deploy Variables

`main.yml` holds the default settings used by `./tossi install`. The installer
copies it to `local.yml` (not tracked) and fills in the values of the host it
runs on.

The other files are blueprints for layouts that run through the `make`
targets and `hosts.ini` instead of `./tossi`. Copy one over `main.yml` and edit
it for your site:

* `main-quickstart.yml`: gnbsim runs on the same server as the core.
  Equivalent to `main.yml` without the TOSSI additions (NEF, eUPF).

* `main-gnbsim.yml`: gnbsim runs on one or more servers separate from the core.

* `main-gNB.yml`: the core works with an external 5G radio (gNB).

* `main-upf.yml`: the core with two UPFs, each serving its own slice.

* `main-sriov.yml`: the BESS UPF in DPDK/SR-IOV mode for higher packet rates.

* `main-ims.yml`: the core with an IMS DNN.

These blueprints come from the upstream installer and have not yet been tested
with TOSSI Core.

## Proxy Configuration

All blueprint files include an optional `proxy` section for deploying TOSSI
behind an HTTP proxy. Set `proxy.enabled` to `true` and fill in the proxy URLs
to activate it. When disabled (the default), proxy settings have no effect on the
deployment. See the top-level `README.md` for details.
