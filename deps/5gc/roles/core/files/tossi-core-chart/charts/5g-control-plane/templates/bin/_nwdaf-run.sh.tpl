#!/bin/sh

# Copyright 2026 coRAN LABS Private Limited
# Copyright 2024-present Intel Corporation
# Copyright 2020-present Open Networking Foundation
#
# SPDX-License-Identifier: Apache-2.0

set -xe

{{- if .Values.config.coreDump.enabled }}
cp /usr/local/bin/nwdaf /tmp/coredump/
{{- end }}

CFGPATH=/tmp
FILENAME=nwdafcfg.yaml
# copy config file from configmap (/opt) to a directory a non-root user can write (/tmp)
cp /opt/$FILENAME $CFGPATH/$FILENAME
cat $CFGPATH/$FILENAME
echo ""

# exec, so that the NWDAF replaces this shell and receives the SIGTERM Kubernetes sends on
# a delete or a rollout: readiness turns false, it deregisters from the NRF, drains the SBI
# server within shutdownGracePeriod and exits.
exec env GOTRACEBACK=crash nwdaf -cfg $CFGPATH/$FILENAME
