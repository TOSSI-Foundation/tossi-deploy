#### Variables ####

export ROOT_DIR ?= $(PWD)
export TOSSI_ROOT_DIR ?= $(ROOT_DIR)

export 5GC_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/5gc
export GNBSIM_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/gnbsim
export K8S_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/k8s

export ANSIBLE_NAME ?= ansible-tossi
export ANSIBLE_CONFIG ?= $(TOSSI_ROOT_DIR)/ansible.cfg
export HOSTS_INI_FILE ?= $(TOSSI_ROOT_DIR)/hosts.ini

export EXTRA_VARS ?= "@$(TOSSI_ROOT_DIR)/vars/main.yml" --extra-vars "@$(TOSSI_ROOT_DIR)/release.yaml"


#### Validate Ansible Configuration ####
tossi-pingall:
	echo $(TOSSI_ROOT_DIR)
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/pingall.yml \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)

#### Provision TOSSI Components for 5G ####
tossi-k8s-install: k8s-install
tossi-k8s-uninstall: k8s-uninstall
tossi-5gc-install: 5gc-install
tossi-5gc-uninstall: 5gc-uninstall
tossi-gnbsim-install: gnbsim-install
tossi-gnbsim-uninstall: gnbsim-uninstall

#### Shortcut for QuickStart Only ####
tossi-install: k8s-install 5gc-install gnbsim-install
tossi-uninstall: gnbsim-uninstall 5gc-uninstall k8s-uninstall

#### TossiCore (used by ./tossi) ####
tossi-images:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/images.yml \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-platform-images:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/images.yml \
		--extra-vars "ROOT_DIR=$(ROOT_DIR) image_set=platform" --extra-vars $(EXTRA_VARS)
tossi-nef-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/nef/nef.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-nef-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/nef/nef.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-senf-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/senf/senf.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-senf-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/senf/senf.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-ran-agent-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/ran/ran-agent.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-ran-agent-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/ran/ran-agent.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-smo-agent-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/smo/smo-agent.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-smo-agent-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/smo/smo-agent.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-smo-ops-agent-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/smo-ops/smo-ops-agent.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-smo-ops-agent-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/smo-ops/smo-ops-agent.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-ric-agent-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/ric/ric-agent.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-ric-agent-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/ric/ric-agent.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-o1-agent-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/o1/o1-agent.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-o1-agent-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/o1/o1-agent.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-ran-services-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/ran/ran-services.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-ran-services-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/ran/ran-services.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-mcx-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/mcx/mcx.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-mcx-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/mcx/mcx.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-verify:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/verify-core.yml \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)

#### TossiANAF platform: the agents and the NMS (the deploy agent's platform steps) ####
TossiANAF-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/TossiANAF/TossiANAF.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-learning-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/TossiANAF/TossiANAF.yml --tags learning \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-learning-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/TossiANAF/TossiANAF.yml --tags learning-uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-monitoring-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/TossiANAF/TossiANAF.yml --tags monitoring \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-monitoring-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/TossiANAF/TossiANAF.yml --tags monitoring-uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-nms-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/TossiANAF/TossiANAF.yml --tags nms \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-nms-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/TossiANAF/TossiANAF.yml --tags nms-uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
TossiANAF-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/TossiANAF/TossiANAF.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)



#### Other Useful Targets ####
tossi-5gc-reset: 5gc-core-reset
tossi-gnbsim-run: gnbsim-simulator-run
tossi-add-upfs: 5gc-upf-install
tossi-remove-upfs: 5gc-upf-uninstall

# Rules:

#	5gc-install: 5gc-router-install 5gc-core-install
#	5gc-uninstall: 5gc-core-uninstall 5gc-router-uninstall

## run gnbsim-docker-install before running setup
#	gnbsim-install: gnbsim-docker-router-install gnbsim-docker-start
#	gnbsim-uninstall:  gnbsim-docker-stop gnbsim-docker-router-uninstall


###  Provision k8s ####
#	k8s-install
#	k8s-uninstall

### Provision router ####
#	5gc-router-install
#	5gc-router-uninstall

### Provision core ####
#	5gc-core-install
#	5gc-core-uninstall
#	5gc-core-reset

### Provision and run gnbsim ###
# 	gnbsim-docker-install
# 	gnbsim-docker-uninstall

# 	gnbsim-docker-router-install
# 	gnbsim-docker-router-uninstall

# 	gnbsim-docker-start
# 	gnbsim-docker-stop

# 	gnbsim-simulator-start



#include at the end so rules are not overwritten
include $(K8S_ROOT_DIR)/Makefile
include $(GNBSIM_ROOT_DIR)/Makefile
include $(5GC_ROOT_DIR)/Makefile
