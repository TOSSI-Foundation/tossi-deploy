#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
set -u
want=$1 ns=$2 end=$((SECONDS + $3))
kc=${KUBECTL:-kubectl --kubeconfig /etc/kubernetes/admin.conf}
look=(test -e /etc/aif/agent.env)
[ "$want" = there ] || look=(test ! -e /etc/aif/agent.env)
while :; do
	left=""
	if pods=$($kc -n "$ns" get pods -o go-template='{{range .items}}{{$pod := .}}{{if not .metadata.deletionTimestamp}}{{range .spec.volumes}}{{if eq .name "aif"}}{{if ne .secret.secretName "aif-toolgateway"}}{{range $pod.status.containerStatuses}}{{if .state.running}}{{$pod.metadata.name}}{{"\n"}}{{end}}{{end}}{{end}}{{end}}{{end}}{{end}}{{end}}'); then
		for p in $pods; do timeout 20 $kc -n "$ns" exec "$p" -- "${look[@]}" >/dev/null 2>&1 || left="$left $p"; done
	else
		left=" (the pods could not be read)"
	fi
	[ -n "$left" ] || exit 0
	[ $SECONDS -lt "$end" ] || break
	$kc -n "$ns" annotate pods --all --overwrite "tossi.org/aif=$(date +%s)" >/dev/null 2>&1
	sleep 2
done
echo "after $3 s the AIF credentials are not $want in:$left"
exit 1
