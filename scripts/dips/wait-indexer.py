#!/usr/bin/env python3
"""Wait for the on-chain registration that Dipper uses to resolve the indexer URL."""
import json
import os
import time
import urllib.request

query='{indexer(id:"'+os.environ['RECEIVER_ADDRESS'].lower()+'"){url}}'
deadline=time.monotonic()+180
while time.monotonic()<deadline:
    try:
        request=urllib.request.Request('http://graph-node:8000/subgraphs/name/indexing-payments',data=json.dumps({'query':query}).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=5) as response: body=json.load(response)
        if body.get('data',{}).get('indexer',{}).get('url') == 'http://indexer-service:7601':
            print('Local indexer registration is visible to Dipper.')
            break
    except (OSError,ValueError,AttributeError): pass
    time.sleep(2)
else:
    raise SystemExit('Local indexer registration did not reach the payments subgraph within 180 seconds.')
