#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
set -uo pipefail
ns=$1 home=$2 address=$3 role=$4 want=$5
kc=${KUBECTL:-kubectl --kubeconfig /etc/kubernetes/admin.conf}
inside='umask 077
d=$(mktemp -d) || exit 1
trap "rm -rf $d" EXIT HUP INT TERM
tar -xf - -C "$d" || exit 1
printf "AGENT_CERT_PATH=%s/agent.crt\nAGENT_KEY_PATH=%s/agent.key\nGATEWAY_CA_PATH=%s/server.crt\nGATEWAY_URL=https://%s:19090\n" "$d" "$d" "$d" "$1" >> "$d/agent.env"
AGENT_NAME=$3 timeout 60 python3 -c "$2" "$d/agent.env" "$4"'
tier=namespace
[ "$role" != infra-agent ] || tier=host-privileged
said=$(tar -C "$home/agents/provisioned/$role" -cf - agent.env agent.crt agent.key -C "$home/gateway/tls" server.crt |
	$kc -n "$ns" exec -i deploy/infra-agent -- sh -c "$inside" sh "$address" "$CALL" "$role" $tier 2>&1)
rc=$?
case "$want $rc $said" in
"accepted 0 "* | "refused "[1-9]*"(HTTP 40"[13]")"*) exit 0 ;;
"refused 0 "*) echo "AIF still accepts $role" ;;
*) echo "$said" | grep -v '^command terminated' | tail -1 ;;
esac
exit 1
