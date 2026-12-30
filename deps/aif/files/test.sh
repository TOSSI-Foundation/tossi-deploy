#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
set -u
state=$1
shift
[ "$(id -u)" = 0 ] || exec sudo "$0" "$state" "$@"
here=$(dirname "$(readlink -f "$0")")
kc="kubectl --kubeconfig /etc/kubernetes/admin.conf --request-timeout=15s"
ns=tossi-anaf
call='
import base64, json, ssl, sys, time
from TossiANAF_core import toolgateway as t
def say(line): print("  " + line, flush=True)
a = t._aif()
if not a: sys.exit("it has no AIF credentials")
try:
    c = ssl._ssl._test_decode_cert(a._cfg.cert_path)
    say("✓ It holds the certificate " + dict(x[0] for x in c["subject"])["commonName"] + ", valid until " + c["notAfter"])
    at = time.time()
    p = a._tokens.token(force_refresh=True).split(".")[1]
    p = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
    say("✓ Keycloak gave it a token for %s, valid %d s, %s (%d ms)" % (p.get("azp"), p["exp"] - p["iat"],
        "tied to its own key" if (p.get("cnf") or {}).get("jkt") else "not tied to a key", (time.time() - at) * 1000))
    say("→ It asks the AIF gateway at " + a._cfg.gateway_url + " for the tool call aif-check")
except Exception as e:
    say("✗ %s: %s" % (type(e).__name__, e))
at = time.time()
no = t.identified("aif-check", {})
say(("✗ " + no if no else "✓ AIF let the call through, and toolgateway allowed it") + " (%d ms)" % ((time.time() - at) * 1000))
sys.exit(no or None)'
gate='
import json, sys, time
from smo_ops_agent import aif_gate as g
def say(line): print("  " + line, flush=True)
say("→ It runs on the server itself, so it asks for the tool call aif-check through its proxy at " + json.loads((g.DIR / (sys.argv[1] + ".json")).read_text())["url"])
at = time.time()
no = g.refused(sys.argv[1], "aif-check", {}, False)
say(("✗ " + no if no else "✓ The proxy showed its certificate and token, AIF let the call through, and toolgateway allowed it") + " (%d ms)" % ((time.time() - at) * 1000))
sys.exit(no or None)'
record='
import json, sys
r = json.loads(json.loads(sys.stdin.readlines()[-1])["record"])
no = r.get("failed_check")
print("  → AIF wrote it down and signed it: " + r["decision"] + (", stopped at the check " + no if no else "") + ", " + r["ts"][11:19] + " UTC, for " + r["agent_did"])'

alone=$#
if [ $alone = 0 ]; then exec 3>&1; else exec 3>/dev/null; fi
live() { while IFS= read -r l; do case "$l" in "  "*) echo "$l" >&3 ;; *) echo "$l" ;; esac; done; }
step() { [ $alone != 0 ] || printf '\nTASK [%s] ***\n' "$1"; }
stop() {
	[ $alone = 0 ] || { [ -n "${2:-}" ] || { echo "$1"; exit 1; }; return; }
	printf 'fatal: [host]: FAILED! => {"msg": "%s"}\n' "$(printf %s "$1" | tr '"\\\n\t' "'/  ")"
	[ -n "${2:-}" ] || exit 1
}
ask() {
	local pod
	case "$1" in
	smo-ops-agent | ran-deploy-agent)
		[ -s "/etc/tossi/aif/$1.json" ] || { echo "it has no AIF credentials"; return 1; }
		TOSSI_AIF_DIR=/etc/tossi/aif PYTHONPATH="$here/../../../smo-ops/smo-ops-agent" python3 -B -c "$gate" "$1" 2>&1
		;;
	*)
		pod=$($kc -n $ns get pods -o go-template='{{range .items}}{{$pod := .}}{{if not .metadata.deletionTimestamp}}{{range .spec.volumes}}{{if eq .name "aif"}}{{$name := .secret.secretName}}{{range $pod.status.containerStatuses}}{{if .state.running}}{{$name}} {{$pod.metadata.name}}{{"\n"}}{{end}}{{end}}{{end}}{{end}}{{end}}{{end}}' 2>&1) ||
			{ echo "Kubernetes does not answer"; return 1; }
		pod=$(printf '%s\n' "$pod" | sed -n "s/^aif-$1 //p" | head -1)
		[ -n "$pod" ] || return 3
		echo "  → It runs in the pod $pod"
		timeout 90 $kc -n $ns exec "$pod" -- python3 -c "$call" 2>&1
		;;
	esac
}

exec 9>/run/lock/tossi-nms-aif.stop
flock -n 9 || stop "an emergency stop of AIF is running, try again when it has finished"
flock -u 9
$kc get --raw "/api/v1/namespaces/$ns/services/toolgateway:8181/proxy/" 2>/dev/null | grep -q '"enforced"' || stop "AIF is off, there is nothing to test"

[ $# -gt 0 ] || set -- master-agent infra-agent tossicore-cp-agent tossicore-upf-agent ran-layers-agent smo-ops-agent ran-deploy-agent
bad=""
cat >&3 <<-END

	Each agent now makes one tool call named aif-check, on the same way as its real tool calls. It changes nothing.
	For each call AIF checks: 1. the certificate, 2. the proof that the caller holds the key of its token, 3. the token,
	4. on the ledger, that the agent is known and not blocked, 5. the policy, whether it may use this kind of tool.
END
for role in "$@"; do
	printf '\n%s\n' "$role" >&3
	said=$(set -o pipefail; ask "$role" | live)
	rc=$?
	[ $alone != 0 ] || $kc -n tossi-nms-aif logs deploy/gateway -c gateway --since=20s 2>/dev/null | grep -F decision_record |
		grep -F "anaf.${role//-/_}." | python3 -c "$record" 2>/dev/null
	said=$(printf '%s\n' "$said" | grep -v '^command terminated' | tail -1)
	blocked=$(grep -sx "$role" "$state/aif.blocked")
	case "$rc${blocked:+blocked} $said" in
	3*) step "$role: not running now" ;;
	"0 "*) step "$role: accepted" ;;
	[1-9]*blocked*"(HTTP 40"[13]")"*) step "$role: refused, because it is blocked" ;;
	*)
		if [ "$rc" = 0 ]; then why="accepted although it is blocked"; else why="refused although it should not be"; fi
		step "$role: $why"
		stop "$said" go-on
		bad="$bad$role $why${said:+ ($said)}. "
		continue
		;;
	esac
	[ $alone != 0 ] || echo "ok: [host]"
done
[ -z "$bad" ] || { step "Result"; stop "$bad"; }
