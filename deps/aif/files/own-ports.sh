#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
cd "$1"
fixed='\b(8080|8082|9090|9091)\b|/var/lib/tossi-aif\b'
in=(deploy cmd/provision-agents --include=*.yaml --include=*.yml --include=*.tpl --include=*.go --exclude=*_test.go)
files=$(grep -rlE "$fixed" "${in[@]}") || { echo "AIF names its ports and its folder in another way now, deps/aif has to follow"; exit 1; }
sed -i -E 's/\b(8080|8082|9090|9091)\b/1\1/g; s#/var/lib/tossi-aif\b#/var/lib/tossi-nms-aif#g' $files
umask 077
printf '%s\n' KEYCLOAK_ADMIN=admin "KEYCLOAK_ADMIN_PASSWORD=$(openssl rand -hex 24)" KC_HTTP_PORT=18080 "JAVA_OPTS_KC_HEAP=-Xms128m -Xmx512m" > oauth/.env
