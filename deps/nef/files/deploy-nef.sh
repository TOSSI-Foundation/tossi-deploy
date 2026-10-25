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
$K rollout status deployment/nef -n "$NS" --timeout=180s | sed 's/^/    /'

echo
echo "registration:"
$K logs -n "$NS" deploy/nef -c nef 2>/dev/null \
  | grep -iE 'register to NRF|x509|nfInstID' | tail -3 | sed 's/^/    /'
