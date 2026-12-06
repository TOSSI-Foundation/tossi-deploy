#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
#
# A TOSSI release, from the committed main branch of every repository it is made of:
#   tools/release/release.sh <version> ["what changed"]     e.g.  tools/release/release.sh 1.0.1 "MCX add-on"
# One version for the NMS, the agents and the deploy agent. A version already on the registry is refused: a server
# that has that tag would keep its old image (ALLOW_EXISTING=1 only to redo a release that never reached a server).
#
# Run from any folder; the repositories sit side by side in one folder (the TOSSI-Foundation layout):
#   TOSSI-DEPLOY (this one), TOSSI-ANAF, tossi-nms, tossi-libs, tossi-ran-helm, tossi-aif, TOSSI-MCX-ANDROID,
#   kamailio
#
# It builds, uploads and pins, in this order, and pins only when every upload went through (a clone must never name an
# image that is not on the registry):
#   0  every repository on main with nothing uncommitted; every playbook the install runs loads
#   1  the agents and the RAN package into this release folder (what the playbooks copy): smo, smo-ops, ric, o1 from
#      TOSSI-ANAF, tossi-aif, ran/tossi-ran-helm from tossi-ran-helm
#   2  the NMS image: its tossi-libs from the tossi-libs repository, the TOSSI MCX app built from TOSSI-MCX-ANDROID
#   3  the agents image and the deploy agent (TOSSI-ANAF deploy/bundle.sh), under a new agents tag
#   4  the deploy agent into bundle/, beside ran/ smo/ smo-ops/ ric/ o1/ ims/ (step 1): committed with the pins, so a
#      clone holds every file of the release and fetches nothing
#   5  upload the NMS and agents images; then release.yaml and those files are committed. Any failure: all put back.
#
# Every copy is `git archive` of main: an uncommitted or git-ignored file never reaches a release.
# Settings (environment, all optional):
#   MCX_APK          the TOSSI MCX app to serve (default: the one TOSSI-MCX-ANDROID's tools/gradle-build.sh made,
#                    app/build/outputs/apk/release/, else $MCX_APK_DIR/tossi-mcx-<its version>.apk). Its version must be
#                    TOSSI-MCX-ANDROID's versionName.
#   BUILDX_BUILDER   a docker buildx builder (default: docker's own)
#   NO_PUSH=1        build only: nothing uploaded, release.yaml put back at the end
set -euo pipefail

nms_tag=${1:?usage: tools/release/release.sh <version> ["what changed"]}   # the NMS, the agents and the deploy agent
what=${2:-release}
R=$(cd "$(dirname "$0")/../.." && pwd)               # TOSSI-DEPLOY
F=$(dirname "$R")                                  # the folder with every repository
N=$F/tossi-nms; A=$F/TOSSI-ANAF; L=$F/tossi-libs; H=$F/tossi-ran-helm; I=$F/tossi-aif; M=$F/TOSSI-MCX-ANDROID
K=$F/kamailio
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
say() { echo "== $(date +%T) $*"; }
# the files a release commits besides release.yaml (a clone has them: nothing is fetched)
files="ran smo smo-ops ric o1 ims bundle/tossi-deploy-agent.tar.gz"
# shellcheck disable=SC2086  # $files: several paths on purpose
putback() { (cd "$R" && git checkout -q -- release.yaml $files 2>/dev/null) || true; }
stop() { echo "   STOP: $*" >&2; putback; exit 1; }
docker_() { if docker info >/dev/null 2>&1; then docker "$@"; else sudo -n docker "$@"; fi; }
from_main() { # $1 repository, $2 path in it ("." = all), $3 destination: main's committed files only
	rm -rf "$3"; mkdir -p "$3"
	git -C "$1" archive main "$2" | tar -x -C "$3" ${4:+--strip-components=$4}
}
# the registry and account the release names its images with (release.yaml, never written here)
reg=$(sed -n 's|^ *webui: *\([^ ]*\)/nms:.*|\1|p' "$R/release.yaml" | head -1)
[ -n "$reg" ] || stop "release.yaml names no NMS image (webui)"
# the agents' registry and account: their own (they moved to the TOSSI Foundation's Docker Hub before the NMS)
agreg=$(sed -n 's|^ *TossiANAF_agents: *\([^ ]*\)/tossi-anaf-agents:.*|\1|p' "$R/release.yaml" | head -1)
[ -n "$agreg" ] || stop "release.yaml names no agents image (TossiANAF_agents)"

say "0 every repository on main and committed; every playbook loads; the version is new"
if [ "${ALLOW_EXISTING:-}" != 1 ]; then
	for img in "$reg/nms:$nms_tag" "$agreg/tossi-anaf-agents:$nms_tag"; do
		docker_ manifest inspect "$img" >/dev/null 2>&1 && stop "$img is on the registry already: a release needs a new version"
	done
fi
# who commits the pins: checked now, not after the uploads (live 2026-12-03: exit 128 at the last step)
git -C "$R" config user.email >/dev/null || [ -n "${GIT_AUTHOR_EMAIL:-}" ] ||
	stop "git does not know who commits here: set git config user.name and user.email (or GIT_AUTHOR_NAME, GIT_AUTHOR_EMAIL, GIT_COMMITTER_NAME, GIT_COMMITTER_EMAIL)"
for r in "$R" "$A" "$N" "$L" "$H" "$I" "$M" "$K"; do
	[ -d "$r/.git" ] || stop "$(basename "$r") is not next to TOSSI-DEPLOY"
	[ "$(git -C "$r" branch --show-current)" = main ] || stop "$(basename "$r") is not on main"
	[ -z "$(git -C "$r" status --porcelain --untracked-files=no)" ] ||
		stop "$(basename "$r") has uncommitted changes (a release is made of what is committed)"
done
for p in $(cd "$R" && git ls-files "*.yml" | xargs grep -l "hosts:"); do
	(cd "$R" && ansible-playbook -i hosts.ini "$p" --syntax-check >/dev/null 2>&1) ||
		{ (cd "$R" && ansible-playbook -i hosts.ini "$p" --syntax-check 2>&1 | grep -m3 ERROR); stop "$p does not load"; }
done
echo "   all load"
# every shell command of the playbooks and the scripts, under the shell they really run in (live 2026-12-05 five: bash's
# $SECONDS under dash made a 900 s wait give up after 15 s)
sc=${SHELLCHECK:-$(command -v shellcheck || echo "$HOME/tossi-build/venv-tests/bin/shellcheck")}
[ -x "$sc" ] || stop "ShellCheck is needed for the release check (pip install shellcheck-py, or set SHELLCHECK)"
python3 "$R/tools/release/shell-check.py" "$R" "$sc" || stop "a shell command above would fail where it runs: fix it first"

say "1 agents and the RAN package into the release folder"
for p in smo:smo/smo-agent smo-ops:smo/smo-ops-agent ric:ric/ric-agent o1:smo/o1-agent; do
	d=${p%%:*}; s=${p#*:}; a=${s#*/}
	from_main "$A" "agents/$s" "$work/$a" 3
	mkdir -p "$R/$d"; rsync -a --delete "$work/$a/" "$R/$d/$a/"
	echo "   $d/$a <- TOSSI-ANAF $(git -C "$A" rev-parse --short main)"
done
from_main "$I" . "$work/aif"; rsync -a --delete "$work/aif/" "$R/smo/tossi-aif/"
echo "   smo/tossi-aif <- tossi-aif $(git -C "$I" rev-parse --short main)"
from_main "$H" . "$work/ran"; mkdir -p "$R/ran"; rsync -a --delete "$work/ran/" "$R/ran/tossi-ran-helm/"
echo "   ran/tossi-ran-helm <- tossi-ran-helm $(git -C "$H" rev-parse --short main)"
# only the TOSSI IMS configs (tossi/config of the official Kamailio + our commits), not all of Kamailio
from_main "$K" tossi/config "$work/kam" 2; mkdir -p "$R/ims/kamailio"; rsync -a --delete "$work/kam/" "$R/ims/kamailio/config/"
echo "   ims/kamailio <- kamailio $(git -C "$K" rev-parse --short main)"

say "2 NMS image"
from_main "$L" . "$work/libs"; rsync -a --delete "$work/libs/" "$N/tossi-libs/"   # backend/go.mod: replace => ../tossi-libs
echo "   tossi-nms/tossi-libs <- tossi-libs $(git -C "$L" rev-parse --short main)"
ver=$(sed -n 's/.*versionName *= *"\([^"]*\)".*/\1/p' "$M/app/build.gradle.kts" | head -1)
apk=${MCX_APK:-}
[ -n "$apk" ] || apk=$(ls -t "$M"/app/build/outputs/apk/release/*.apk 2>/dev/null | head -1 || true)
[ -n "$apk" ] || apk=${MCX_APK_DIR:+$MCX_APK_DIR/tossi-mcx-$ver.apk}
[ -n "$apk" ] && [ -f "$apk" ] || stop "no TOSSI MCX app $ver: build it in TOSSI-MCX-ANDROID (tools/gradle-build.sh :app:assembleRelease) or set MCX_APK"
case "$(basename "$apk")" in *"$ver"*.apk | app-release.apk) ;; *) stop "the MCX app $(basename "$apk") is not version $ver (TOSSI-MCX-ANDROID)";; esac
mkdir -p "$N/frontend/public/mcx"; rm -f "$N/frontend/public/mcx/"*.apk
cp "$apk" "$N/frontend/public/mcx/tossi-mcx-$ver.apk"
# what the NMS's MCX page reads (Get the app): the file, its version, size and checksum
printf '{"file":"tossi-mcx-%s.apk","version":"%s","size":%s,"sha256":"%s"}\n' "$ver" "$ver" "$(stat -c %s "$apk")" \
	"$(sha256sum "$apk" | cut -d' ' -f1)" >"$N/frontend/public/mcx/app.json"
echo "   the TOSSI MCX app $ver <- TOSSI-MCX-ANDROID $(git -C "$M" rev-parse --short main)"
X=github.com/TOSSI-Foundation/Tossi-libs/util/logger
build=$(git -C "$N" rev-parse --short=7 main)
docker_ buildx build ${BUILDX_BUILDER:+--builder "$BUILDX_BUILDER"} --load -q \
	--build-arg TOSSI_LDFLAGS="-X $X.version=$nms_tag -X $X.build=$build" -t "$reg/nms:$nms_tag" "$N" >/dev/null
mkdir -p "$R/bundle"; docker_ save -o "$R/bundle/nms-$nms_tag.tar" "$reg/nms:$nms_tag"
[ -O "$R/bundle/nms-$nms_tag.tar" ] || sudo -n chown "$(id -u):$(id -g)" "$R/bundle/nms-$nms_tag.tar"
say "NMS $nms_tag (tossi-nms $build)"

say "3 agents image and deploy agent"
ag_tag=$nms_tag                                     # one version for the NMS, the agents and the deploy agent
sed -i -E "s|(TossiANAF_agents: [^ ]*/tossi-anaf-agents:)[^ #]+|\\1$ag_tag|" "$R/release.yaml"
grep -q "tossi-anaf-agents:$ag_tag" "$R/release.yaml" || stop "the agents tag was not set in release.yaml"
from_main "$A" . "$work/anaf"
staging=$work/staging; mkdir -p "$staging"
if docker info >/dev/null 2>&1; then
	AGENT_OUT=$staging sh "$work/anaf/deploy/bundle.sh" "$R" | tee "$work/bundle.txt" || stop "the agents build failed"
else                                               # docker through sudo: its files given back to this user
	sudo -n env AGENT_OUT="$staging" sh "$work/anaf/deploy/bundle.sh" "$R" | tee "$work/bundle.txt" || stop "the agents build failed"
	sudo -n chown -R "$(id -u):$(id -g)" "$staging" "$R/bundle" "$R/release.yaml"
fi
dsha=$(sha256sum "$staging/tossi-deploy-agent.tar.gz" | cut -d' ' -f1)
say "agents $ag_tag (TOSSI-ANAF $(git -C "$A" rev-parse --short main))"

say "4 the deploy agent into the release folder (committed with the pins: a clone has every file)"
cp "$staging/tossi-deploy-agent.tar.gz" "$R/bundle/tossi-deploy-agent.tar.gz"
# shellcheck disable=SC2086  # $files: several paths on purpose
say "release files: $(cd "$R" && du -shc $files | tail -1 | cut -f1) (deploy agent ${dsha:0:12})"

if [ "${NO_PUSH:-}" = 1 ]; then
	putback
	say "NO_PUSH: built only; release.yaml and the release files put back"; exit 0
fi

say "5 upload, then pin"
for img in "$reg/nms:$nms_tag" "$agreg/tossi-anaf-agents:$ag_tag"; do
	docker_ push -q "$img" >/dev/null 2>"$work/push.err" || { tail -2 "$work/push.err"; stop "upload of $img failed (is docker logged in?)"; }
	echo "   uploaded $img"
done
python3 - "$R/release.yaml" "$nms_tag" "$ag_tag" "$dsha" <<'PY'
import re, sys
p, nms, ag, dsha = sys.argv[1:]
s = open(p).read()
s, n1 = re.subn(r"(webui: [^ ]*/nms:)[^ #\n]+", r"\g<1>" + nms, s, count=1)   # its tag, and a digest pin with it
s, n2 = re.subn(r"(TossiANAF_agents: [^ ]*/tossi-anaf-agents:)[^ #\n]+", r"\g<1>" + ag, s, count=1)
s, n3 = re.subn(r"(deploy_agent:\n(?:.*\n)*?    version: \")[^\"]+", r"\g<1>" + ag, s, count=1)
s, n4 = re.subn(r"(\n    sha256: )[0-9a-f]{64}", r"\g<1>" + dsha, s, count=1)
assert (n1, n2, n3, n4) == (1, 1, 1, 1), (n1, n2, n3, n4)
open(p, "w").write(s)
PY
# shellcheck disable=SC2086  # $files: several paths on purpose
# -f: a repository's own .gitignore may hide files it commits (tossi-aif: agents/*.yaml); caches never go in
(cd "$R" && find $files -name __pycache__ -prune -exec rm -rf {} + && git add -A -f -- release.yaml $files)
git -C "$R" commit -qm "Release: NMS $nms_tag, agents $ag_tag ($what)"
say "PINNED $(git -C "$R" log --oneline -1)"
