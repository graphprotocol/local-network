#!/usr/bin/env python3
"""Wait for indexer registration in both Dipper's and IISA's discovery sources."""
import json
import os
import time
import urllib.request

query = '{indexer(id:"' + os.environ['RECEIVER_ADDRESS'].lower() + '"){url}}'
expected = 'http://indexer-service:7601'
subgraphs = ('indexing-payments', 'graph-network')
deadline = time.monotonic() + 180
while time.monotonic() < deadline:
    try:
        urls = []
        for subgraph in subgraphs:
            request = urllib.request.Request(
                'http://graph-node:8000/subgraphs/name/' + subgraph,
                data=json.dumps({'query': query}).encode(),
                headers={'Content-Type': 'application/json'},
            )
            with urllib.request.urlopen(request, timeout=5) as response:
                body = json.load(response)
            urls.append(body.get('data', {}).get('indexer', {}).get('url'))
        if all(url == expected for url in urls):
            print('Local indexer registration is visible to Dipper and IISA.')
            break
    except (OSError, ValueError, AttributeError):
        pass
    time.sleep(2)
else:
    raise SystemExit('Indexer registration did not reach both subgraphs within 180 seconds.')
