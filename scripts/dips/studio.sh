#!/bin/bash
set -euo pipefail
source /opt/config/dips-studio.env
cd /app
case "${1:?Studio component required}" in
  migrate)
    # The local bundled API resolves its test keys from packages/keys.
    # Generate a dedicated pair for this isolated checkout.
    node --input-type=module -e '
      import { generateKeyPairSync } from "node:crypto";
      import { mkdirSync, existsSync, writeFileSync } from "node:fs";
      const dir="/app/packages/keys";
      mkdirSync(dir,{recursive:true});
      if (!existsSync(dir+"/test-private.pem")) {
        const {privateKey,publicKey}=generateKeyPairSync("rsa",{modulusLength:2048,
          privateKeyEncoding:{type:"pkcs8",format:"pem"},publicKeyEncoding:{type:"spki",format:"pem"}});
        writeFileSync(dir+"/test-private.pem",privateKey,{mode:0o600});
        writeFileSync(dir+"/test-public.pem",publicKey);
      }
    '
    cd packages/shared; exec bun run db:setup ;;
  seed-user) shift; exec node /opt/dips/seed-user.cjs "$@" ;;
  api) cd packages/api; exec node . ;;
  deployment-router) cd packages/deployment-router; exec node . ;;
  query-proxy) cd packages/query-proxy; exec node dist/server.mjs ;;
  consumer) cd packages/dips-agreement-consumer; exec node . ;;
  cron) cd packages/cron; exec node . ;;
  ui) cd packages/ui; exec bun run dev ;;
  *) echo 'Unknown Studio component' >&2; exit 1 ;;
esac
