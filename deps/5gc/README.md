# 5gc

Installs TOSSI Core on a Kubernetes cluster (see `deps/k8s`): the router role
sets up host networking for the user plane, the core role deploys the core
chart, the BESS UPF or the eUPF, and the multi-UPF role adds extra UPFs.

`./tossi install` runs this for you. To run it by hand you need:

1. Node addresses in `hosts.ini` (master and worker nodes).
2. Settings such as `core.data_iface` in `vars/main.yml`.

### Step-by-Step Installation
To install the 5g-core, follow these steps:
1. Set the configuration variables in the `vars/main.yml` file.
   - Specify the "data_iface" parameter as the network interface name of the machine.
   - Set the "values_file" parameter:
      - Use "roles/core/templates/tossi-5g-values.yaml" for a stateful 5g core.
      - Set `core.upf.mode` to `dpdk` when you want the built-in UPF rendered with SR-IOV, hugepages, and `vfioveth` networking.
   - If the `core.ran_subnet` parameter is left empty, the core will use the subnet of "data_iface" for UPF.
2. Add the hosts to `hosts.ini`.
3. Make sure a Kubernetes cluster is running (`make k8s-install`).
4. Install the core:
   - Run `make 5gc-install`.
   - It creates networking interfaces for UPF, such as access/core, using `5gc-router-install`.
   - Finally, it installs the 5g core using the values specified in `5gc-core-install`.
   - When `core.upf.mode` is set to `dpdk`, the core and additional UPF install roles validate that `core.data_iface` has at least two VFs bound to the `vfio-pci` driver before deploying the UPF workload. The chart's SR-IOV device-plugin selector only exposes `vfio-pci`-bound VFs, so VFs bound to any other driver are ignored (they can never be allocated to the UPF pod).
      - If `core.upf.access_resource_name` and `core.upf.core_resource_name` are different, the chart pins access/core to `vf 0` and `vf 1` specifically, so those two VFs must be bound to `vfio-pci` and have non-zero MAC addresses.
      - If `core.upf.access_resource_name` and `core.upf.core_resource_name` are the same, access/core share one SR-IOV resource pool whose selector exposes every `vfio-pci`-bound VF on `core.data_iface`. The allocator may hand the UPF any of them, so **all** `vfio-pci`-bound VFs on the interface must have non-zero MAC addresses.
     - The installation process may take up to 3 minutes.

#### One-Step Installation
To install 5gc in one go, run `make 5gc-install`.
#### Uninstall
   - run `make 5gc-uninstall`
