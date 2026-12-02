"""Deterministic selection input. This is not a production scoring test."""
from datetime import datetime, timezone
import json
from pathlib import Path

scores=json.loads(Path('/opt/seed.json').read_text())
now=datetime.now(timezone.utc).isoformat()
for score in scores:
    score['computed_at']=now
    score['dips_info_available']=True
    score['last_known_slashable_stake']=100000.0
    score['total_query_fees']=100.0
    score['dips_supported_networks']=json.dumps(['hardhat'])
    score['dips_min_grt_per_30_days']=json.dumps({'hardhat':1.0})
    score['dips_min_grt_per_billion_entities_per_30_days']=1.0
root=Path('/app/scores'); root.mkdir(parents=True,exist_ok=True)
(root/'indexer_scores.json').write_text(json.dumps(scores))
(root/'sync_status.json').write_text(json.dumps({s['indexer']:{'fetched_at':now,'deployments':[]} for s in scores}))
print('Wrote deterministic local IISA fixture for one indexer.')
