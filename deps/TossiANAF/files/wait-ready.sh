#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
#
# wait-ready.sh <namespace> <kind/name> <seconds>
# Ready: exit 0. A pod that cannot start (crash loop, image not pulled, bad config) stops the wait at once; the time
# running out stops it too. Either way the reason is printed: the pods, the failing one's last log lines and events.
# With STOP_FILE (a loop waiting for several in turn), the first that cannot start leaves its name there and the ones
# after it stop at once, instead of each waiting out its own time for something that is not coming.
set -u
ns=$1 obj=$2 limit=${3:-300}
kc=${KUBECTL:-kubectl --kubeconfig /etc/kubernetes/admin.conf}
stop=${STOP_FILE:-}
if [ -n "$stop" ] && [ -s "$stop" ]; then
	echo "${obj#*/} not waited for: $(cat "$stop") could not start first"
	exit 1
fi
# WAIT_UNTIL (seconds since 1970): a time shared by several waits (the core's add-ons), never waited past
if [ -n "${WAIT_UNTIL:-}" ]; then
	left=$((WAIT_UNTIL - $(date +%s)))
	[ "$left" -ge "$limit" ] || limit=$((left > 1 ? left : 1))
fi
end=$((SECONDS + limit))
# time up while a pod still downloads its image: that is progress, not a fault (live 2026-12-05 seven: Kafka's image took
# 14 min 35 s on a slow line, the wait gave up at 15 min and the core deploy stopped, a minute before Kafka ran). Waited
# for WAIT_PULL_EXTRA seconds more at most (the step's own time limit stays above limit + extra)
hard=$((end + ${WAIT_PULL_EXTRA:-600}))
sel=$($kc -n "$ns" get "$obj" -o go-template='{{range $k, $v := .spec.selector.matchLabels}}{{$k}}={{$v}},{{end}}' 2>/dev/null)
sel=${sel%,}

# the pods of the current revision only: during a rollout the old pods (perhaps the crashing ones being replaced) do
# not count. "" while that revision has no ReplicaSet yet: a Recreate rollout (one copy at a time, the master agent's)
# makes it only after every old pod is gone, and until then there is nothing new to judge (live 2026-11-13: the old
# master, Terminating with 12 restarts from five days before, was read as the new one that "cannot start").
current() {
	local rev hash
	case ${obj%%/*} in
	deploy | deployment | deployments | deployment.apps)
		rev=$($kc -n "$ns" get "$obj" -o jsonpath='{.metadata.annotations.deployment\.kubernetes\.io/revision}' 2>/dev/null)
		hash=$($kc -n "$ns" get rs -l "$sel" -o jsonpath="{range .items[?(@.metadata.annotations.deployment\.kubernetes\.io/revision=='$rev')]}{.metadata.labels.pod-template-hash}{end}" 2>/dev/null)
		[ -n "$hash" ] && echo "$sel,pod-template-hash=$hash" ;;
	sts | statefulset | statefulsets | statefulset.apps)
		rev=$($kc -n "$ns" get "$obj" -o jsonpath='{.status.updateRevision}' 2>/dev/null)
		echo "$sel${rev:+,controller-revision-hash=$rev}" ;;
	*) echo "$sel" ;;
	esac
}
# the image a pod of it is downloading now (its latest event is "Pulling"), "" when none is
pulling() {
	local c p
	c=$(current)
	[ -n "$c" ] || return 0
	for p in $($kc -n "$ns" get pods -l "$c" --no-headers 2>/dev/null | awk '{split($2, r, "/"); if (r[1] != r[2]) print $1}'); do
		$kc -n "$ns" get events --field-selector "involvedObject.name=$p" --sort-by=.lastTimestamp \
			-o jsonpath='{range .items[*]}{.reason}{" "}{.message}{"\n"}{end}' 2>/dev/null |
			tail -1 | awk '$1 == "Pulling" {sub(/^Pulling Pulling image /, ""); print; exit}'
	done | head -1
}
# "<container> <exit code> <reason>" lines -> the ones that say why it stopped, in words
ended() {
	awk 'NF >= 2 && $2 != "" {
		m = ""
		if ($2 == 132) m = "illegal instruction: the image was built for CPU features this server does not have (AVX-512?)"
		else if ($2 == 137) m = ($3 == "OOMKilled" ? "out of memory (OOMKilled)" : "killed (SIGKILL)")
		else if ($2 == 139) m = "crashed (segmentation fault)"
		else if ($2 == 134) m = "aborted (SIGABRT)"
		if (m != "") print "  " $1 " stopped: exit " $2 ", " m
	}'
}
why=""
unplaced=0       # since when (SECONDS) the scheduler refuses a pod of it; 0 = not refused
while :; do
	if [ $SECONDS -ge $end ]; then
		[ $SECONDS -lt $hard ] && [ -n "$(pulling)" ] || break
	fi
	$kc -n "$ns" rollout status "$obj" --timeout=2s >/dev/null 2>&1 && exit 0
	cur=$(current)
	# a pod that cannot start: one that waits on a crash or an image it cannot have, or one NOT Ready that restarted 3
	# times or more. A pod being deleted (Terminating) never counts, nor a Ready one's old restarts.
	bad=""
	# init containers too: a start-up step that crashes keeps the pod at Init:CrashLoopBackOff (live 2026-12-03: the UPF's
	# route set-up on another network plugin), and its main containers never report anything
	[ -n "$cur" ] && bad=$($kc -n "$ns" get pods -l "$cur" -o go-template='{{range .items}}{{if not .metadata.deletionTimestamp}}{{range .status.initContainerStatuses}}{{.restartCount}} {{.ready}} {{if .state.waiting}}{{.state.waiting.reason}}{{end}}{{"\n"}}{{end}}{{range .status.containerStatuses}}{{.restartCount}} {{.ready}} {{if .state.waiting}}{{.state.waiting.reason}} {{.state.waiting.message}}{{end}}{{"\n"}}{{end}}{{end}}{{end}}' 2>/dev/null |
		# an image pull error stops the wait only when it can never come (no such image or tag, no access): a slow or broken
		# download shows ErrImagePull / ImagePullBackOff too and Kubernetes retries it (live 2026-12-03 .62: a 401 MB image
		# still downloading stopped the agents step, and with it everything after it)
		awk '$3 ~ /CrashLoopBackOff|CreateContainerConfigError|InvalidImageName/ ||
			($3 ~ /ImagePullBackOff|ErrImagePull/ && tolower($0) ~ /not found|manifest unknown|unauthorized|denied|insufficient_scope|invalid reference|does not exist/) ||
			($1 >= 3 && $2 == "false") {print; exit}')
	if [ -n "$bad" ]; then why="it cannot start"; break; fi
	# a pod no node takes (node labels, resources, taints): refused for 2 minutes running = it is not coming by itself
	# (live 2026-12-03: the UPF Pending 15 min for a node label the cluster did not have)
	refused=""
	[ -n "$cur" ] && refused=$($kc -n "$ns" get pods -l "$cur" -o go-template='{{range .items}}{{if not .metadata.deletionTimestamp}}{{range .status.conditions}}{{if and (eq .type "PodScheduled") (eq .reason "Unschedulable")}}x{{end}}{{end}}{{end}}{{end}}' 2>/dev/null)
	if [ -n "$refused" ]; then
		[ $unplaced -gt 0 ] || unplaced=$SECONDS
		if [ $((SECONDS - unplaced)) -ge 120 ]; then why="no node can take it"; break; fi
	else
		unplaced=0
	fi
	sleep 3
done
if [ -z "$why" ]; then
	img=$(pulling)
	if [ -n "$img" ]; then
		why="still downloading $img after $((limit + ${WAIT_PULL_EXTRA:-600})) s (a slow line): the download goes on; deploy again when it is done"
	else
		why="not ready after ${limit} s"
	fi
fi
[ -z "$stop" ] || echo "${obj#*/}" > "$stop"
cur=$(current)
sel=${cur:-$sel}
echo "$obj in $ns: $why"
$kc -n "$ns" get pods -l "$sel" --no-headers 2>&1 | sed 's/^/  /'
pod=$($kc -n "$ns" get pods -l "$sel" --no-headers 2>/dev/null | awk '{split($2, r, "/"); if (r[1] != r[2]) {print $1; exit}}')
if [ -n "$pod" ]; then
	# how its containers last ended: the reason a log may not say (live 2026-12-08 VM: bessd died of an illegal
	# instruction without a line, and the UPF's other containers' "BESS not reachable" lines read as the cause)
	$kc -n "$ns" get pod "$pod" -o jsonpath='{range .status.containerStatuses[*]}{.name}{" "}{.lastState.terminated.exitCode}{" "}{.lastState.terminated.reason}{"\n"}{end}' 2>/dev/null | ended
	echo "  its last lines:"
	$kc -n "$ns" logs "$pod" --all-containers --tail=4 2>&1 | sed 's/\x1b\[[0-9;]*m//g' | sed 's/^/    /'
	$kc -n "$ns" get events --field-selector "involvedObject.name=$pod" --sort-by=.lastTimestamp --no-headers 2>/dev/null |
		tail -2 | awk '{$1=$2=""; print "    event:" $0}'
fi
exit 1
