#### Variables ####

export ROOT_DIR ?= $(PWD)
export TOSSI_ROOT_DIR ?= $(ROOT_DIR)

export SDRAN_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/sdran
export 5GC_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/5gc
export 4GC_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/4gc
export AMP_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/amp
export GNBSIM_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/gnbsim
export OAI_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/oai
export OSCRIC_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/oscric
export SRSRAN_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/srsran
export OCUDU_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/ocudu
export UERANSIM_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/ueransim
export N3IWF_ROOT_DIR ?= $(TOSSI_ROOT_DIR)/deps/n3iwf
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
tossi-amp-install: amp-install
tossi-amp-uninstall: amp-uninstall
tossi-sdran-install: sdran-install
tossi-sdran-uninstall: sdran-uninstall
tossi-ueransim-install: ueransim-install
tossi-ueransim-uninstall: ueransim-uninstall
tossi-oai-gnb-install: oai-gnb-install
tossi-oai-gnb-uninstall: oai-gnb-uninstall
tossi-oai-uesim-start: oai-uesim-start
tossi-oai-uesim-stop: oai-uesim-stop
tossi-srsran-gnb-install: srsran-gnb-install
tossi-srsran-gnb-uninstall: srsran-gnb-uninstall
tossi-srsran-uesim-start: srsran-uesim-start
tossi-srsran-uesim-stop: srsran-uesim-stop
tossi-ocudu-gnb-install: ocudu-gnb-install
tossi-ocudu-gnb-uninstall: ocudu-gnb-uninstall
tossi-ocudu-uesim-start: ocudu-uesim-start
tossi-ocudu-uesim-stop: ocudu-uesim-stop
tossi-oscric-ric-install: oscric-ric-install
tossi-oscric-ric-uninstall: oscric-ric-uninstall
tossi-n3iwf-install: n3iwf-install
tossi-n3iwf-uninstall: n3iwf-uninstall

#### Shortcut for QuickStart Only ####
tossi-install: k8s-install 5gc-install gnbsim-install amp-install
tossi-uninstall: amp-uninstall gnbsim-uninstall 5gc-uninstall k8s-uninstall

#### TOSSI Core (used by ./tossi) ####
tossi-images:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/images.yml \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-nef-install:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/nef/nef.yml --tags install \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-nef-uninstall:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/deps/nef/nef.yml --tags uninstall \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)
tossi-verify:
	ansible-playbook -i $(HOSTS_INI_FILE) $(TOSSI_ROOT_DIR)/verify-core.yml \
		--extra-vars "ROOT_DIR=$(ROOT_DIR)" --extra-vars $(EXTRA_VARS)


#### Provision TOSSI for 4G ####
#### 4G/5G share router role ####
tossi-4gc-install: 4gc-core-install 5gc-router-install
tossi-4gc-uninstall: 4gc-core-uninstall 5gc-router-uninstall

#### Other Useful Targets ####
tossi-5gc-reset: 5gc-core-reset
tossi-4gc-reset: 4gc-core-uninstall 4gc-core-install
tossi-gnbsim-run: gnbsim-simulator-run
tossi-add-upfs: 5gc-upf-install
tossi-remove-upfs: 5gc-upf-uninstall
tossi-ueransim-run: ueransim-run
tossi-ueransim-stop: ueransim-stop

# Rules:
#	amp-install: amp-monitor-install amp-monitor-load
#	amp-uninstall: amp-monitor-uninstall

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

### Provision  AMP ####
# amp-install: k8s-install amp-monitor-install amp-monitor-load
# amp-uninstall: amp-monitor-uninstall k8s-uninstall

### Provision and load Monitoring ###
# amp-monitor-install
# amp-monitor-load
# amp-monitor-uninstall

### Provision and run gnbsim ###
# 	gnbsim-docker-install
# 	gnbsim-docker-uninstall

# 	gnbsim-docker-router-install
# 	gnbsim-docker-router-uninstall

# 	gnbsim-docker-start
# 	gnbsim-docker-stop

# 	gnbsim-simulator-start

### Provision and run ueransim     ###
# 	ueransim-install
# 	ueransim-run
# 	ueransim-uninstall


#include at the end so rules are not overwritten
include $(K8S_ROOT_DIR)/Makefile
include $(GNBSIM_ROOT_DIR)/Makefile
include $(OAI_ROOT_DIR)/Makefile
include $(SRSRAN_ROOT_DIR)/Makefile
include $(OCUDU_ROOT_DIR)/Makefile
include $(5GC_ROOT_DIR)/Makefile
include $(4GC_ROOT_DIR)/Makefile
include $(AMP_ROOT_DIR)/Makefile
include $(SDRAN_ROOT_DIR)/Makefile
include $(UERANSIM_ROOT_DIR)/Makefile
include $(OSCRIC_ROOT_DIR)/Makefile
include $(N3IWF_ROOT_DIR)/Makefile
