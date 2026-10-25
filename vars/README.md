# tossi-deploy Variables

File `main.yml` specifies global variables used to configure how TOSSI is deployed.
By default, it is configured for the Quick Start deployment. The other files define
common configurations (also called blueprints), any one of which you can copy to
`main.yml`, and then edit to account for your local details. The current set of
blueprints include:

* `main-quickstart.yml`: Configures the RAN emulator (gNBsim) to run in the same
   server as the Core. Equivalent to `main.yml` by default.

* `main-gnbsim.yml`: Configures the RAN emulator (gNBsim) to run in one or more
   servers, independent of the Core.

* `main-gNB.yml`: Configures the Core to work with an external 5G radio (gNB), with
   the Core running independent of AMP.

* `main-eNB.yml`: Configures the Core to work with an external 4G radio (eNB), with
   the Core running independent of AMP.

* `main-upf.yml`: Configures the Core with two UPFs and programs AMP
   with two slices, each associated with a distinct UPF.

* `main-sdran.yml`: Configures the Core and SD-RAN in tandem, with
  RANSIM (running in the same Kubernetes namespace as SD-RAN)
  emulating various RAN elements.

* `main-ueransim.yml`: Configures UERANSIM in place of gNBsim,
  providing a second way to direct workload at the Core.

* `main-sriov.yml`: Configures UPF in DPDK/SRIOV mode. It will help to improve
  UPF packet processing performance.

* `main-oai.yml`: Configures the Core with an OAI-based 5G RAN,
  supporting another gNB option. Boolean variable `simulation` selects
  emulated or physical UE.

* `main-srsran.yml`: Configures the TOSSI Core with a srsRAN-based 5G RAN,
  supporting another gNB option. Boolean variable `simulation` selects
  emulated or physical UE.

* `main-ocudu.yml`: Configures the TOSSI Core with an OCUDU-based 5G RAN,
  supporting another gNB option. Boolean variable `simulation` selects
  emulated or simulated UE workload via the bundled srsRAN UE container.

* `main-n3iwf.yml`: Configures the TOSSI Core with a N3IWF entity for non-3GPP access.

## Proxy Configuration

All blueprint files include an optional `proxy` section for deploying TOSSI
behind an HTTP proxy. Set `proxy.enabled` to `true` and fill in the proxy URLs
to activate it. When disabled (the default), proxy settings have no effect on the
deployment. See the top-level `README.md` for details.
