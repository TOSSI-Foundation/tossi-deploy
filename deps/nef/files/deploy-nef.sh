#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0

# Deploy the NEF into a running TOSSI Core.
#
#   IMAGE=docker.io/tossi/nef:<tag> deploy/deploy-nef.sh
#
# IMPORTANT: TOSSI Core mints a NEW private CA on every fresh `helm install`. Any
# NEF cert issued from a previous install is therefore invalid, and so is the
# ca.crt the NEF mounts to trust TOSSI Core. This script re-issues the NEF cert
# from whatever CA is live right now, so it is safe (and required) to re-run
# after any TOSSI Core reinstall.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
NS=${NS:-tossi-core}
IMAGE=${IMAGE:?set IMAGE, e.g. docker.io/tossi/nef:1.2.5-abc1234}
K="kubectl"
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
cd "$WORK"

echo "[1/4] extract TOSSI Core's live private CA"
$K get secret 5g-control-plane-ca-private -n "$NS" -o jsonpath='{.data.ca\.crt}' | base64 -d > ca.crt
$K get secret 5g-control-plane-ca-private -n "$NS" -o jsonpath='{.data.ca\.key}' | base64 -d > ca.key
[ -s ca.crt ] && [ -s ca.key ] || { echo "[-] could not read the CA - is TOSSI Core installed?"; exit 1; }
echo "    CA: $(openssl x509 -in ca.crt -noout -subject | sed 's/^subject=//')"

echo "[2/4] issue a NEF cert from that CA"
openssl genrsa -out nef.key 2048 2>/dev/null
cat > nef.cnf <<'EOF'
[req]
distinguished_name=dn
req_extensions=v3
prompt=no
[dn]
CN=nef
[v3]
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth,clientAuth
subjectAltName=DNS:nef,DNS:nef.tossi-core,DNS:nef.tossi-core.svc,DNS:nef.tossi-core.svc.cluster.local
EOF
openssl req -new -key nef.key -out nef.csr -config nef.cnf 2>/dev/null
openssl x509 -req -in nef.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
    -out nef.crt -days 3650 -sha256 -extfile nef.cnf -extensions v3 2>/dev/null
openssl verify -CAfile ca.crt nef.crt | sed 's/^/    /'

echo "[3/4] (re)create the nef-certs secret"
$K create secret tls nef-certs --cert=nef.crt --key=nef.key -n "$NS" \
    --dry-run=client -o yaml | $K apply -f - | sed 's/^/    /'

echo "[4/4] apply the NEF manifests"
sed "s#docker.io/tossi/nef:TAG#$IMAGE#" "$HERE/nef.yaml" | $K apply -f - | sed 's/^/    /'
# if the Deployment already existed, force it to pick up the new cert
$K rollout restart deployment/nef -n "$NS" >/dev/null 2>&1 || true
$K rollout status deployment/nef -n "$NS" --timeout=900s | sed 's/^/    /'

echo
echo "registration:"
# shown, never a failure: a NEF that has just started registers with the NRF a few seconds later (live 2026-11-14: grep
# found nothing yet, `set -o pipefail` made that the script's exit 1, and the whole core deploy was rolled back)
# done at its "Registered with the NRF" line (the TOSSI Core log; colours taken out first). Live 2026-11-14 the old
# words never matched the TOSSI Core log, so every deploy waited the full 60 s.
REG="" LOG=""
for _ in $(seq 1 12); do
  LOG=$($K logs -n "$NS" deploy/nef -c nef 2>/dev/null | sed 's/\x1b\[[0-9;]*m//g' || true)
  REG=$(echo "$LOG" | grep -iE 'Registered with the NRF|register to NRF' | tail -1 || true)
  [ -n "$REG" ] && break
  sleep 5
done
if [ -n "$REG" ]; then
  echo "    $REG"
else
  LAST=$(echo "$LOG" | grep -iE 'NRF registration failed|x509' | tail -1 || true)
  echo "    not registered with the NRF after 60 s (it keeps trying by itself)${LAST:+; its last try: $LAST}"
fi
