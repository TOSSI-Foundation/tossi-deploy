#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
set -u
home=$1 role=$2 tls=$1/identity-service/tls
id=$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["agent_id"])' "$home/agents/provisioned/$role/agent.json") || exit 1
api() { curl -sS -m 30 --cert "$tls/client.crt" --key "$tls/client.key" --cacert "$tls/client-ca.crt" "$@" "https://localhost:18082/agents/$id${path:-}"; }
revoked() { path="" api | grep -q '"status": *"revoked"'; }
revoked && exit 0
said=$(path=/revoke api -f -X POST -H "Content-Type: application/json" -d '{"reason": "blocked by an admin"}' 2>&1)
for _ in 1 2 3 4 5; do
	revoked && exit 0
	sleep 2
done
echo "the identity of $role could not be withdrawn: ${said:-it is still active}"
exit 1
