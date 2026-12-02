"""Offline negative tests. No Docker, service requests, or repository mutations."""
import copy
from datetime import datetime, timezone
import json
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import verification as verify

DEPLOYMENT = 'QmQN5D31JRqNktSQeLukUXDPiJDPXXqW4DbrD4qRw2d3XR'
AGREEMENT = {'id': '0x45b4dd066dadbb13aa0d55f4f8633217',
             'indexer': '0x' + '11' * 20, 'allocationId': '0x' + '22' * 20}


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / '.dips').mkdir()
        self.path = self.root / '.dips/smoke-result.json'

    def read(self):
        return json.loads(self.path.read_text())

    def seed(self):
        with verify.stage(self.root, 'smoke', fresh=True) as evidence:
            evidence['deployment'] = DEPLOYMENT
        return evidence

    def test_fresh_smoke_removes_previous_run_before_work(self):
        old = self.seed()
        with verify.stage(self.root, 'smoke', fresh=True) as evidence:
            current = self.read()
            self.assertNotEqual(current['runId'], old['runId'])
            self.assertNotIn('deployment', current)
            self.assertEqual(current['stages']['smoke']['status'], 'running')

    def test_failed_rerun_clears_old_success_and_downstream_restart(self):
        self.seed()
        with verify.stage(self.root, 'serving') as evidence:
            evidence.update(payment={'old': True}, gatewayTicks=[{'block': '4'}])
        with verify.stage(self.root, 'restart') as evidence:
            evidence['restart'] = {'old': True}
        with self.assertRaisesRegex(RuntimeError, 'failure'):
            with verify.stage(self.root, 'serving') as evidence:
                current = self.read()
                self.assertNotIn('payment', current)
                self.assertNotIn('restart', current)
                self.assertNotIn('restart', current['stages'])
                evidence['payment'] = {'partial': True}
                raise RuntimeError('failure')
        current = self.read()
        self.assertEqual(current['stages']['serving']['status'], 'fail')
        self.assertNotIn('payment', current)
        self.assertIn('finishedAt', current['stages']['serving'])

    def test_keyboard_interrupt_marks_failure(self):
        self.seed()
        with self.assertRaises(KeyboardInterrupt):
            with verify.stage(self.root, 'feedback'):
                raise KeyboardInterrupt()
        self.assertEqual(self.read()['stages']['feedback']['status'], 'fail')

    def test_legacy_evidence_requires_fresh_smoke(self):
        self.path.write_text(json.dumps({'deployment': DEPLOYMENT}))
        with self.assertRaisesRegex(RuntimeError, 'Run smoke.py again'):
            with verify.stage(self.root, 'feedback'):
                self.fail('Legacy evidence must not enter the stage')

    def test_running_stage_never_satisfies_prerequisite(self):
        evidence = self.seed()
        evidence['stages']['smoke']['status'] = 'running'
        with self.assertRaisesRegex(RuntimeError, 'smoke must pass'):
            verify.verify_run(evidence, self.root)

    def test_source_pins_require_actual_matching_clean_head(self):
        (self.root / 'dips').mkdir()
        (self.root / 'dips/versions.json').write_text(json.dumps({'studio': {'revision': 'a' * 40}}))
        with patch.object(verify.subprocess, 'check_output', side_effect=['b' * 40]):
            with self.assertRaisesRegex(RuntimeError, 'pin mismatch'):
                verify.source_pins(self.root)
        with patch.object(verify.subprocess, 'check_output', side_effect=['a' * 40, ' M source.ts']):
            with self.assertRaisesRegex(RuntimeError, 'tracked changes'):
                verify.source_pins(self.root)
        with patch.object(verify.subprocess, 'check_output', side_effect=['a' * 40, '', '']):
            self.assertEqual(verify.source_pins(self.root), {'studio': 'a' * 40})


    def test_source_pins_reject_untracked_or_ignored_sources(self):
        (self.root / 'dips').mkdir()
        (self.root / 'dips/versions.json').write_text(json.dumps({'studio': {'revision': 'a' * 40}}))
        for path in ('src/added.ts', 'src/ignored.ts', 'packages/keys/extra.pem'):
            with self.subTest(path=path), patch.object(verify.subprocess, 'check_output',
                    side_effect=['a' * 40, '', path + '\0']):
                with self.assertRaisesRegex(RuntimeError, 'unexpected untracked'):
                    verify.source_pins(self.root)

    def test_source_pins_reuse_preparation_validation(self):
        (self.root / 'dips').mkdir()
        (self.root / 'dips/versions.json').write_text(json.dumps({'subgraph-studio': {'revision': 'a' * 40}}))
        with patch.object(verify.subprocess, 'check_output', return_value='a' * 40), \
                patch.object(verify, 'validate_sources') as validate:
            verify.source_pins(self.root)
        validate.assert_called_once_with(self.root / '.dips/sources/subgraph-studio', 'subgraph-studio')


class ObservationTests(unittest.TestCase):
    def setUp(self):
        progress = {'indexerId': AGREEMENT['indexer'], 'health': 'healthy', 'paused': False,
                    'synced': True, 'error': None}
        self.row = {'observedAt': iso(1000), 'submittedAt': iso(800), 'submittedCount': 1,
                    'requestId': 'request', 'lastError': None, 'observation': {
                        'observedTargetCount': 1, 'requestId': 'request', 'requestStatus': 'OPEN',
                        'error': None, 'eventError': None,
                        'agreements': [{'id': AGREEMENT['id'], 'indexer_id': AGREEMENT['indexer'],
                            'status': 'ACCEPTED_ON_CHAIN', 'indexing_request_id': 'request'}],
                        'progress': [copy.deepcopy(progress)], 'eventEvidence': {
                            'state': 'accepted', 'timestamp': 800000,
                            'agreements': [{'id': AGREEMENT['id'], 'indexerId': AGREEMENT['indexer']}],
                            'progress': [copy.deepcopy(progress)]}}}

    def valid(self):
        return verify.valid_observation(self.row, [AGREEMENT], since=990, current=1010)

    def test_fresh_observation_can_confirm_an_existing_event(self):
        self.assertTrue(self.valid())

    def test_stale_future_and_missing_observation_timestamps_fail(self):
        for value in (iso(989), iso(1011), None):
            with self.subTest(value=value):
                self.row['observedAt'] = value
                self.assertFalse(self.valid())

    def test_retained_event_on_redis_failure_does_not_pass(self):
        self.row['observation']['eventError'] = 'Redis unavailable'
        self.assertFalse(self.valid())

    def test_database_or_rpc_errors_fail(self):
        self.row['lastError'] = 'observer failed'
        self.assertFalse(self.valid())
        self.row['lastError'] = None
        self.row['observation']['error'] = 'RPC failed'
        self.assertFalse(self.valid())

    def test_wrong_event_or_rpc_agreement_fails(self):
        for container in (self.row['observation'], self.row['observation']['eventEvidence']):
            original = container['agreements'][0]['id']
            container['agreements'][0]['id'] = '0x' + 'ff' * 16
            self.assertFalse(self.valid())
            container['agreements'][0]['id'] = original

    def test_old_request_and_newer_submission_fail(self):
        self.row['requestId'] = 'other-request'
        self.assertFalse(self.valid())
        self.row['requestId'] = 'request'
        self.row['submittedAt'] = iso(1001)
        self.assertFalse(self.valid())

    def test_paused_unhealthy_or_missing_progress_fails(self):
        for container in (self.row['observation'], self.row['observation']['eventEvidence']):
            original = copy.deepcopy(container['progress'])
            for change in ({'paused': True}, {'health': 'failed'}, {'synced': False}, {'error': 'failed'}):
                container['progress'] = [{**original[0], **change}]
                self.assertFalse(self.valid())
            container['progress'] = []
            self.assertFalse(self.valid())
            container['progress'] = original


class ChainTests(unittest.TestCase):
    def test_pre_restart_or_frozen_or_future_tick_cannot_pass(self):
        # Pre-stop head was 100, but the node reached 103 before shutdown.
        # The post-restart boundary is 103, so block 101 proves no recovery.
        for height in (99, 100, 101, 103, 106):
            self.assertFalse(verify.advanced_tick([{'id': 'latest', 'block': str(height)}], 103, 105))
        self.assertTrue(verify.advanced_tick([{'id': 'latest', 'block': '104'}], 103, 105))
        self.assertFalse(verify.advanced_tick([], 103, 105))

    def test_same_height_on_another_fork_fails(self):
        with self.assertRaisesRegex(RuntimeError, 'checkpoint changed'):
            verify.same_block({'number': 20, 'hash': 'old'},
                              lambda *args: {'number': '0x14', 'hash': 'new'})

    def test_restart_allows_saved_chain_reload_longer_than_180_seconds(self):
        path = Path(__file__).with_name('verify-restart.py')
        spec = importlib.util.spec_from_file_location('verify_restart', path)
        restart = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(restart)
        elapsed = [0]

        def advance(seconds):
            elapsed[0] += seconds

        with patch.object(restart.smoke.time, 'monotonic', side_effect=lambda: elapsed[0]), \
                patch.object(restart.smoke.time, 'sleep', side_effect=advance):
            result = restart.smoke.wait('simulated saved-chain reload',
                lambda: {'number': 20} if elapsed[0] >= 181 else None,
                timeout=restart.CHAIN_READY_TIMEOUT)
        self.assertEqual(result, {'number': 20})
        self.assertGreater(elapsed[0], 180)

    def test_missing_historical_block_fails(self):
        with self.assertRaisesRegex(RuntimeError, 'unavailable'):
            verify.same_block({'number': 20, 'hash': 'old'}, lambda *args: None)


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.tx = '0x' + 'ab' * 32
        self.hash = '0x' + 'cd' * 32
        self.topic = '0x' + 'ef' * 32
        self.service = '0x' + '33' * 20
        self.collection = {'transactionHash': self.tx, 'blockNumber': '20', 'tokensCollected': '17',
                           'id': self.tx + (7).to_bytes(4, 'little').hex()}
        self.log = {'logIndex': '0x7', 'address': self.service, 'transactionHash': self.tx,
                    'blockHash': self.hash, 'removed': False,
                    'topics': [self.topic, '0x' + AGREEMENT['indexer'][2:].rjust(64, '0'),
                               '0x' + '00' * 32, '0x' + AGREEMENT['id'][2:].ljust(64, '0')],
                    'data': '0x' + AGREEMENT['allocationId'][2:].rjust(64, '0')
                            + verify.deployment_hex(DEPLOYMENT)[2:]
                            + format(1, '064x') + format(17, '064x')}
        self.receipt = {'status': '0x1', 'transactionHash': self.tx, 'blockNumber': '0x14',
                        'blockHash': self.hash, 'logs': [self.log]}

    def rpc(self, method, params):
        if method == 'eth_getTransactionReceipt':
            self.assertEqual(params, [self.tx])
            return self.receipt
        if method == 'eth_getBlockByNumber':
            self.assertEqual(params, ['0x14', False])
            return {'number': '0x14', 'hash': self.hash}
        if method == 'web3_sha3':
            return self.topic
        self.fail('Unexpected RPC: ' + method)

    def proof(self):
        return verify.collection_proof(self.collection, AGREEMENT, DEPLOYMENT, self.service, self.rpc)

    def test_existing_positive_collection_with_canonical_log_passes(self):
        proof = self.proof()
        self.assertEqual(proof['logIndex'], 7)
        self.assertEqual(proof['agreementId'], AGREEMENT['id'])

    def test_missing_or_failed_receipt_fails(self):
        for receipt in (None, {**self.receipt, 'status': '0x0'}):
            with self.subTest(receipt=receipt):
                self.receipt = receipt
                with self.assertRaisesRegex(RuntimeError, 'missing or unsuccessful'):
                    self.proof()

    def test_orphaned_receipt_fails(self):
        self.receipt['blockHash'] = 'old-fork'
        with self.assertRaisesRegex(RuntimeError, 'not canonical'):
            self.proof()

    def test_unrelated_successful_transaction_cannot_prove_collection(self):
        for key, value in (('address', 'wrong-service'), ('topics', [self.topic] * 4),
                           ('removed', True), ('data', '0x'), ('logIndex', '0x8')):
            with self.subTest(key=key):
                original = self.log[key]
                self.log[key] = value
                with self.assertRaises(RuntimeError):
                    self.proof()
                self.log[key] = original

    def test_zero_or_wrong_payment_amount_fails(self):
        for tokens in ('0', '18'):
            self.collection['tokensCollected'] = tokens
            with self.assertRaisesRegex(RuntimeError, 'does not match'):
                self.proof()


if __name__ == '__main__':
    unittest.main()
