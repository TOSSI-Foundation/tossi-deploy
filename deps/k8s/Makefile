#### Variables ####

export ROOT_DIR ?= $(PWD)
export K8S_ROOT_DIR ?= $(ROOT_DIR)

export EXTRA_VARS ?= ""

#### a. Debugging ####
k8s-debug:
	ansible-playbook -i $(HOSTS_INI_FILE) $(K8S_ROOT_DIR)/debug.yml \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)

#### b. Provision k8s ####
k8s-install: k8s-kubeadm-install k8s-helm-install
k8s-uninstall: k8s-helm-uninstall k8s-kubeadm-uninstall

#### c. Provision kubeadm (Calico, Multus) ####
k8s-kubeadm-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(K8S_ROOT_DIR)/kubeadm.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
k8s-kubeadm-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(K8S_ROOT_DIR)/kubeadm.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)

#### d. Provision helm ####
k8s-helm-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(K8S_ROOT_DIR)/helm.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
k8s-helm-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(K8S_ROOT_DIR)/helm.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
