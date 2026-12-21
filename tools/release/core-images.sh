#!/bin/bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
#
# Every TOSSI Core image, built from the committed main branch of its repository, under one version:
#   tools/release/core-images.sh <tag>              e.g.  tools/release/core-images.sh 1.0.0-rc1
#   PUSH=1 tools/release/core-images.sh <tag>       ... and upload them
#   PROMOTE=<tag> tools/release/core-images.sh <new tag>   the images of <tag> get <new tag> too (no rebuild: what was
#                                                          tested is what ships), and are uploaded
#
# The repositories sit next to TOSSI-DEPLOY (the TOSSI-Foundation layout). Each build gets tossi-libs (every repository's
# go.mod: replace => ../tossi-libs) as its second input, and the version written into the binaries (TOSSI_LDFLAGS).
# The UPF's BESS is built for CPU=haswell (AVX2): a build for this machine's own CPU (native) stops with SIGILL on an
# older one. Settings: BUILDX_BUILDER (default: docker's own), JOBS (builds at once, default 4), ONLY ("a b": these images).
set -euo pipefail

tag=${1:?usage: tools/release/core-images.sh <tag>}
R=$(cd "$(dirname "$0")/../.." && pwd); F=$(dirname "$R")
reg=$(sed -n 's|^ *webui: *\([^ ]*\)/nms:.*|\1|p' "$R/release.yaml" | head -1)
[ -n "$reg" ] || { echo "release.yaml names no NMS image (webui): no registry" >&2; exit 1; }
docker_() { if docker info >/dev/null 2>&1; then docker "$@"; else sudo -n docker "$@"; fi; }
# image : repository : Dockerfile target ("-" = its last one) [: Dockerfile, when not the top one]
IMAGES="amf:tossi-amf:- ausf:tossi-ausf:- nrf:tossi-nrf:- nssf:tossi-nssf:- pcf:tossi-pcf:- smf:tossi-smf:- udm:tossi-udm:-
udr:tossi-udr:- nef:tossi-nef:- lmf:tossi-lmf:- senf:tossi-senf:senf senf-af:tossi-senf:af 5gc-nwdaf:tossi-nwdaf:-
eupf:tossi-eupf:runtime mcx:tossi-mcx:mcx upf-bess:tossi-upf:bess upf-pfcp:tossi-upf:pfcp
kamailio-ims:kamailio:-:tossi/Dockerfile setu:setu:-:deploy/Dockerfile.build"

if [ -n "${PROMOTE:-}" ]; then
	for x in $IMAGES; do
		n=${x%%:*}
		docker_ tag "$reg/$n:$PROMOTE" "$reg/$n:$tag" && docker_ push -q "$reg/$n:$tag" >/dev/null && echo "   $n:$PROMOTE -> $n:$tag" ||
			{ echo "   FAILED $n" >&2; exit 1; }
	done
	exit 0
fi

work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
logs=${LOGS:-$R/logs/core-images-$tag}; mkdir -p "$logs"
for r in tossi-libs $(echo "$IMAGES" | tr ' ' '\n' | cut -d: -f2 | sort -u); do
	[ "$(git -C "$F/$r" branch --show-current)" = main ] || { echo "$r is not on main" >&2; exit 1; }
	[ -z "$(git -C "$F/$r" status --porcelain --untracked-files=no)" ] || { echo "$r has uncommitted changes" >&2; exit 1; }
	mkdir -p "$work/$r"; git -C "$F/$r" archive main | tar -x -C "$work/$r"         # main's committed files only
done
# what a repository generates before its image build (git-ignored, so not in main): the NWDAF's 3GPP types and its
# vendored modules (its Makefile's docker-build does the same)
export PATH=$PATH:/usr/local/go/bin
prepare() { # $1 image  $2 repository
	case "$1" in
	5gc-nwdaf) (cd "$work/$2" && make generate && go mod vendor) >"$logs/$1.prepare.log" 2>&1 ;;
	esac
}
X=github.com/TOSSI-Foundation/Tossi-libs/util/logger
build_one() { # $1 image  $2 repository  $3 target  $4 Dockerfile (optional)
	local c t=()
	c=$(git -C "$F/$2" rev-parse --short=7 main)
	[ "$3" = - ] || t=(--target "$3")
	[ -z "${4:-}" ] || t+=(-f "$work/$2/$4")
	prepare "$1" "$2" || { echo "   FAILED $1 (preparing: $logs/$1.prepare.log)"; return; }
	docker_ buildx build ${BUILDX_BUILDER:+--builder "$BUILDX_BUILDER"} --load -q "${t[@]}" \
		--build-context tossilibs="$work/tossi-libs" --build-arg VERSION="$tag" --build-arg CPU=haswell \
		--build-arg MAKEFLAGS="-j$(nproc)" --build-arg TOSSI_LDFLAGS="-X $X.version=$tag -X $X.build=$c" \
		-t "$reg/$1:$tag" "$work/$2" >"$logs/$1.log" 2>&1 && echo "   built $1:$tag ($2 $c)" || echo "   FAILED $1 (log: $logs/$1.log)"
}
[ -z "${ONLY:-}" ] || IMAGES=$(for x in $IMAGES; do case " $ONLY " in *" ${x%%:*} "*) echo "$x" ;; esac; done)
echo "== $(date +%T) building $(echo "$IMAGES" | wc -w) images as $tag (logs: $logs)"
for x in $IMAGES; do
	IFS=: read -r n r t df <<<"$x"
	while [ "$(jobs -rp | wc -l)" -ge "${JOBS:-4}" ]; do wait -n; done
	build_one "$n" "$r" "$t" "$df" &
done
wait
failed=$(for x in $IMAGES; do n=${x%%:*}; docker_ image inspect "$reg/$n:$tag" >/dev/null 2>&1 || echo "$n"; done)
[ -z "$failed" ] || { echo "== not built: $failed" >&2; exit 1; }
echo "== $(date +%T) all built"
if [ "${PUSH:-}" = 1 ]; then
	for x in $IMAGES; do n=${x%%:*}; docker_ push -q "$reg/$n:$tag" >/dev/null && echo "   uploaded $n:$tag" || { echo "   upload FAILED $n" >&2; exit 1; }; done
	echo "== $(date +%T) all uploaded"
fi
