#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
set -u
ns=$1
shift
kc=${KUBECTL:-kubectl --kubeconfig /etc/kubernetes/admin.conf}
$kc -n "$ns" rollout restart "${@/#/deployment/}" >/dev/null || exit 1
for d in "$@"; do
	$kc -n "$ns" rollout status "deployment/$d" --timeout=600s >/dev/null 2>&1 && continue
	echo "$d did not come back in 10 minutes: $($kc -n "$ns" get pods -l "app=$d" --no-headers 2>&1 | tr -s ' \n' ' ')"
	exit 1
done
