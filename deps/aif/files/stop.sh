#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
set -u
kind=${1:-} state=${2:-}
[ "$(id -u)" = 0 ] || exec sudo "$0" "$kind" "$state"
trap '' HUP
here=$(dirname "$(readlink -f "$0")")
export KUBECTL="kubectl --kubeconfig /etc/kubernetes/admin.conf --request-timeout=15s"
ns=tossi-anaf
secrets="secret/aif-proxy secret/aif-master-agent secret/aif-infra-agent secret/aif-tossicore-cp-agent secret/aif-tossicore-upf-agent
	secret/aif-ran-layers-agent secret/aif-smo-ops-agent secret/aif-ran-deploy-agent"

step() { printf '\nTASK [%s] ***\n' "$1"; }
ok() { echo "ok: [host]${1:+ => $1}"; }
stop() {
	printf 'fatal: [host]: FAILED! => {"msg": "%s"}\n' "$(printf %s "$1" | tr '"\\\n\t' "'/  ")"
	exit 1
}
k() { timeout 30 $KUBECTL -n $ns "$@"; }
thrice() { "$@" || { sleep 2; "$@"; } || { sleep 5; "$@"; }; }
job_pids() {
	local tops
	tops=$(grep -lzE '^TOSSI_NMS_AIF_JOB=' /proc/[0-9]*/environ 2>/dev/null | cut -d/ -f3 | xargs)
	ps -eo pid=,ppid= | awk -v tops="$tops" '
		BEGIN { n = split(tops, t, " "); for (i = 1; i <= n; i++) ours[t[i]] = 1 }
		{ parent[$1] = $2 }
		END {
			do { more = 0; for (p in parent) if (!(p in ours) && (parent[p] in ours)) { ours[p] = 1; more = 1 } } while (more)
			for (p in ours) if (p in parent) print p
		}' | sort -n
}
job_kinds() { for p in $(job_pids); do tr '\0' '\n' <"/proc/$p/environ" | sed -n 's/^TOSSI_NMS_AIF_JOB=//p'; done 2>/dev/null | sort -u | xargs; }
end_job() {
	local i p pids seen="" sig=TERM
	for i in $(seq 60); do
		seen=$(printf '%s\n' $seen $(job_pids) | sort -nu)
		pids=$(for p in $seen; do grep -qs '^State:[[:space:]]*[^[:space:]ZX]' "/proc/$p/status" && echo "$p"; done)
		[ -n "$pids" ] || return 0
		[ "$i" -le 20 ] || sig=KILL
		kill -STOP $pids 2>/dev/null
		kill -$sig $pids 2>/dev/null
		kill -CONT $pids 2>/dev/null
		sleep 0.5
	done
	return 1
}
forget() {
	rm -rf /etc/tossi/aif
	rm -f "$state/aif.done" "$state/aif.blocked"
	[ ! -e /etc/tossi/aif ] && [ ! -e "$state/aif.done" ]
}
not_required() {
	local s
	s=$(k get secret aif-toolgateway -o name --ignore-not-found) || return 1
	[ -z "$s" ] || k patch "$s" --type=merge -p '{"data":{"enforce":null}}'
}
requires() {
	local said
	for _ in $(seq 30); do
		said=$(timeout 30 $KUBECTL get --raw "/api/v1/namespaces/$ns/services/toolgateway:8181/proxy/" 2>&1)
		case "$said" in
		*'"enforced"'*) why="toolgateway still requires AIF" ;;
		*'"service"'* | *"not found"*) return 1 ;;
		*) why="toolgateway does not answer" ;;
		esac
		sleep 2
	done
}

case "$kind" in job | disconnect | remove) ;; *) stop "KIND is job, disconnect or remove" ;; esac
[ -d "$state" ] || stop "STATE is the platform's state folder, usually /var/lib/tossi/deploy/platform"

exec 9>/run/lock/tossi-nms-aif.stop
if ! flock -n 9; then
	[ "$kind" != job ] || stop "an emergency stop is running already"
	step "Let the emergency stop that is running finish"
	flock -w 600 9 || stop "another emergency stop does not end"
	ok
fi

jobs=$(job_kinds)
if [ "$kind" = job ]; then
	case " $jobs " in
	*" install "*) kind=remove ;;
	*" restart "*) kind=disconnect ;;
	*" agent "* | *" test "*) kind="" ;;
	*" uninstall "*) stop "AIF is being turned off, there is nothing to stop" ;;
	*) stop "no AIF job is running" ;;
	esac
fi
left=""
if [ -n "$jobs" ]; then
	step "End the AIF job that is running"
	if end_job; then ok; else
		left="processes of the AIF job do not end ($(job_pids | xargs)). "
		echo "$left"
	fi
fi
if [ -z "$kind" ]; then
	[ -z "$left" ] || stop "$left"
	step "AIF stays on as it is, run the stopped job again if it is still needed"
	ok
	exit 0
fi

step "Let every agent work without AIF"
forget || left="$left$state/aif.done or /etc/tossi/aif could not be deleted. "
if ! { thrice not_required && thrice k delete deploy/aif-proxy $secrets --ignore-not-found --wait=false; }; then
	stop "${left}Kubernetes does not answer. The SMO ops agent and the RAN deploy agent work without AIF, the other agents still depend on it. Stop again when Kubernetes answers"
fi
[ -n "$left" ] || ok

step "Make the agents notice it at once"
k annotate pods --all --overwrite "tossi.org/aif-stop=$(date +%s)" >/dev/null 2>&1
ok

step "Check that every agent works without AIF"
said=$("$here/credentials.sh" gone $ns 180) || left="$left$said. "
if requires; then left="$left$why. "; fi
[ -z "$left" ] || stop "${left}AIF's pods were left as they are"
ok

if [ "$kind" = remove ]; then
	step "Remove AIF with its ledger and all keys"
	if ! { thrice k delete secret aif-toolgateway --ignore-not-found &&
		timeout 330 $KUBECTL delete namespace tossi-nms-aif --ignore-not-found --timeout=300s --request-timeout=0 &&
		rm -rf /var/lib/tossi-nms-aif; }; then
		stop "the agents work as before AIF, but AIF was not removed completely: stop again with remove"
	fi
	ok
fi

step "The agents work as before AIF"
forget
ok "$([ "$kind" = remove ] && echo "AIF is removed" || echo "AIF's pods, ledger and logs are still there")"
