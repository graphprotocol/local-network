"""Evidence lifecycle and assertions for the local DIPS checks. No import side effects."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import subprocess
import urllib.request
from uuid import uuid4

from prepare import validate_sources

SCHEMA_VERSION = 1
FIELDS = {
    'smoke': ('deployment', 'indexingMode', 'agreements', 'ticks', 'network', 'version'),
    'serving': ('gatewayTicks', 'servingBoundary', 'payment', 'collectionProof'),
    'feedback': ('studioObservation', 'observationMetadata', 'indexerStatus', 'feedbackFailures'),
    'restart': ('restart',),
}


def now():
    return datetime.now(timezone.utc).isoformat()


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Timestamp must include a timezone')
    return parsed.timestamp()


def write_result(path, evidence):
    # A process interruption leaves either the previous complete JSON or the new one.
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(evidence, indent=2) + '\n')
    temporary.replace(path)


def invalidate(evidence, name):
    for field in FIELDS[name]:
        evidence.pop(field, None)
    evidence['stages'].pop(name, None)


@contextmanager
def stage(root, name, fresh=False):
    """Persist running before work. Exceptions remove success data and persist fail.

    A killed process retains running, which never counts as a pass. Run sequentially.
    A fresh smoke replaces the entire run. Legacy evidence requires a new smoke.
    """
    path = root / '.dips/smoke-result.json'
    if fresh:
        evidence = {'schemaVersion': SCHEMA_VERSION, 'runId': str(uuid4()),
                    'startedAt': now(), 'stages': {}}
    else:
        evidence = json.loads(path.read_text())
        if evidence.get('schemaVersion') != SCHEMA_VERSION or not evidence.get('runId'):
            raise RuntimeError('Legacy evidence is not valid. Run smoke.py again.')
    invalidate(evidence, name)
    if name == 'serving':
        invalidate(evidence, 'restart')  # Restart relies on the serving receipt proof.
    record = {'status': 'running', 'startedAt': now()}
    evidence['stages'][name] = record
    write_result(path, evidence)
    try:
        yield evidence
    except BaseException as error:
        for field in FIELDS[name]:
            evidence.pop(field, None)
        record.update(status='fail', finishedAt=now(), error=str(error))
        write_result(path, evidence)
        raise
    else:
        record.update(status='pass', finishedAt=now())
        write_result(path, evidence)
        print(f'PASS: {name}; run {evidence["runId"]}; evidence {path}', flush=True)


def source_pins(root):
    """Record actual checkout HEADs, not just the desired versions file."""
    pins = json.loads((root / 'dips/versions.json').read_text())
    actual = {}
    for name, pin in pins.items():
        source = root / '.dips/sources' / name
        def git(*args):
            return subprocess.check_output(['git', '-C', str(source), *args], text=True).strip()
        head = git('rev-parse', 'HEAD')
        if head != pin['revision']:
            raise RuntimeError(f'Source pin mismatch: {name}: {head}')
        try:
            validate_sources(source, name)
        except SystemExit as error:
            raise RuntimeError(str(error)) from error
        actual[name] = head
    return actual


def rpc(method, params):
    request = urllib.request.Request('http://127.0.0.1:8545',
        data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}).encode(),
        headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=10) as response:
        body = json.load(response)
    if body.get('error'):
        raise RuntimeError(body['error'])
    return body['result']


def block(tag='latest', call=rpc):
    data = call('eth_getBlockByNumber', [hex(tag) if isinstance(tag, int) else tag, False])
    if not data or not data.get('hash'):
        raise RuntimeError(f'Chain block unavailable: {tag}')
    return {'number': int(data['number'], 16), 'hash': data['hash']}


def same_block(expected, call=rpc):
    if block(expected['number'], call) != expected:
        raise RuntimeError('Chain checkpoint changed')


def local_chain(call=rpc):
    if int(call('eth_chainId', []), 16) != 1337:
        raise RuntimeError('Refusing a non-local chain')


def verify_run(evidence, root, prerequisites=('smoke',), call=rpc):
    for name in prerequisites:
        if evidence['stages'].get(name, {}).get('status') != 'pass':
            raise RuntimeError(f'{name} must pass in this run first')
    if source_pins(root) != evidence['testedSources']:
        raise RuntimeError('Sources changed since smoke')
    local_chain(call)
    same_block(evidence['chain']['checkpoint'], call)


def deployment_hex(deployment):
    alphabet = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
    value = 0
    for char in deployment:
        value = value * 58 + alphabet.index(char)
    cid = value.to_bytes(34, 'big')
    if cid[:2] != bytes([0x12, 0x20]):
        raise RuntimeError('Expected sha256 CIDv0')
    return '0x' + cid[2:].hex()


def advanced_tick(ticks, boundary, live_head):
    """A tick must cross the live boundary and cannot claim a future chain block."""
    if not ticks or len(ticks) != 1 or ticks[0].get('id') != 'latest':
        return False
    height = int(ticks[0]['block'])
    return boundary < height <= live_head


def healthy(progress):
    return (not progress.get('error') and progress.get('synced') is True
            and progress.get('health') == 'healthy' and progress.get('paused') is False)


def valid_observation(row, expected, since, current):
    """Do not accept retained events, old cron results, or a different agreement."""
    if not row or row.get('lastError') or not row.get('observedAt'):
        return False
    observed_at = timestamp(row['observedAt'])
    if not max(since, current - 180) <= observed_at <= current:
        return False
    if not row.get('submittedAt') or timestamp(row['submittedAt']) > observed_at:
        return False
    data = row.get('observation') or {}
    if (data.get('error') or data.get('eventError') or data.get('observedTargetCount') != 1
            or row.get('submittedCount') != 1 or data.get('requestStatus') != 'OPEN'
            or not data.get('requestId') or data['requestId'] != row.get('requestId')):
        return False
    wanted = {a['id'].lower(): a['indexer'].lower() for a in expected}
    accepted = {a['id'].lower(): a for a in data.get('agreements', [])
                if a.get('status') == 'ACCEPTED_ON_CHAIN'}
    events = data.get('eventEvidence') or {}
    event_agreements = {a['id'].lower(): a for a in events.get('agreements', [])}
    if (not wanted or set(accepted) != set(wanted) or set(event_agreements) != set(wanted)
            or events.get('state') != 'accepted'
            or not 0 < events.get('timestamp', 0) <= current * 1000):
        return False
    for agreement_id, indexer in wanted.items():
        agreement = accepted[agreement_id]
        if (agreement.get('indexer_id', '').lower() != indexer
                or agreement.get('indexing_request_id') != data['requestId']
                or event_agreements[agreement_id].get('indexerId', '').lower() != indexer):
            return False
        for progress in (data.get('progress') or [], events.get('progress') or []):
            matches = [p for p in progress if p.get('indexerId', '').lower() == indexer]
            if len(matches) != 1 or not healthy(matches[0]):
                return False
    return True


# Signature/layout from indexing-payments-subgraph/abis/SubgraphService.json.
COLLECTION_EVENT = ('IndexingFeesCollectedV1(address,address,bytes16,address,bytes32,'
                    'uint256,uint256,uint256,bytes32,uint256,bytes)')


def collection_proof(collection, agreement, deployment, service, call=rpc):
    """Bind a positive collection to its successful canonical receipt and exact log."""
    tx = collection['transactionHash'].lower()
    receipt = call('eth_getTransactionReceipt', [tx])
    if not receipt or receipt.get('status') != '0x1':
        raise RuntimeError('Collection receipt missing or unsuccessful')
    height = int(collection['blockNumber'])
    canonical = block(height, call)
    if (receipt.get('transactionHash', '').lower() != tx
            or int(receipt['blockNumber'], 16) != height
            or receipt['blockHash'] != canonical['hash']):
        raise RuntimeError('Collection receipt is not canonical')
    collection_id = bytes.fromhex(collection['id'][2:])
    if len(collection_id) != 36 or '0x' + collection_id[:32].hex() != tx:
        raise RuntimeError('Collection ID does not match transaction')
    log_index = int.from_bytes(collection_id[32:], 'little')
    topic = call('web3_sha3', ['0x' + COLLECTION_EVENT.encode().hex()])
    agreement_topic = '0x' + agreement['id'][2:].lower().ljust(64, '0')
    indexer_topic = '0x' + agreement['indexer'][2:].lower().rjust(64, '0')
    logs = [entry for entry in receipt.get('logs', [])
            if int(entry['logIndex'], 16) == log_index]
    if len(logs) != 1:
        raise RuntimeError('Collection log missing')
    entry = logs[0]
    topics = [t.lower() for t in entry.get('topics', [])]
    data = entry.get('data', '')[2:]
    tokens = int(collection['tokensCollected'])
    if (entry.get('removed') or entry.get('address', '').lower() != service.lower()
            or entry.get('transactionHash', '').lower() != tx
            or entry.get('blockHash') != canonical['hash']
            or len(topics) != 4 or topics[0] != topic.lower()
            or topics[1] != indexer_topic or topics[3] != agreement_topic
            or len(data) < 256 or '0x' + data[64:128].lower() != deployment_hex(deployment)
            or '0x' + data[24:64].lower() != agreement['allocationId'].lower()
            or tokens <= 0 or int(data[192:256], 16) != tokens):
        raise RuntimeError('Collection log does not match agreement/payment')
    return {'transactionHash': tx, 'status': receipt['status'], 'blockNumber': height,
            'blockHash': canonical['hash'], 'logIndex': log_index,
            'agreementId': agreement['id'], 'tokensCollected': str(tokens),
            'service': service, 'verifiedAt': now()}
