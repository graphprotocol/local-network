import copy
import importlib.util
import json
from pathlib import Path
import unittest

HERE=Path(__file__).resolve().parent

def module(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+'.py'))
    loaded=importlib.util.module_from_spec(spec); spec.loader.exec_module(loaded)
    return loaded

configure=module('configure')
render=module('render')

class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.h={'1337':{name:{'address':'0x'+str(n)*40} for n,name in enumerate(['RecurringCollector','PaymentsEscrow','L2GraphToken','L2GraphTokenGateway'],1)}}
        self.s={'1337':{'SubgraphService':{'address':'0x'+'5'*40},'L2GNS':{'address':'0x'+'6'*40}}}
        self.i={'1337':{'RecurringAgreementManager':{'address':'0x'+'7'*40},'DipperSigner':{'secretKey':'local-test-dipper-key'}}}
        self.env={'CHAIN_ID':'1337','ACCOUNT0_ADDRESS':'0x'+'8'*40,'ACCOUNT0_SECRET':'local-test-key','DIPPER_SECRET':'local-test-dipper-key','GATEWAY_API_KEY':'local-test-key'}

    def test_refuses_real_protocol_network(self):
        for chain in ['42161','421614','1','']:
            with self.subTest(chain=chain), self.assertRaises(ValueError):
                configure.configuration(self.h,self.s,self.i,{**self.env,'CHAIN_ID':chain})

    def test_rejects_zero_collector_before_writing_configuration(self):
        self.h['1337']['RecurringCollector']['address']=configure.ZERO
        with self.assertRaises(ValueError): configure.configuration(self.h,self.s,self.i,self.env)

    def test_request_and_event_contracts_match_both_ends(self):
        d,s=configure.configuration(self.h,self.s,self.i,self.env)
        request=d['indexing_request_consumer']
        for component in ['API','CRON','DEPLOYMENT_ROUTER']:
            producer=json.loads(s[component+'_SUBGRAPH_INDEXING_REQUESTS_REDPANDA_CONFIG'])
            self.assertEqual(producer['brokers'],request['kafka']['brokers'])
            self.assertEqual(producer['topic'],request['kafka']['topic'])
        events=json.loads(s['DIPS_AGREEMENTS_CONSUMER_REDPANDA_CONFIG'])
        self.assertEqual(events['brokers'],d['event_streaming_config']['kafka']['brokers'])
        self.assertEqual(events['topics'],[d['event_streaming_config']['kafka']['topic']])
        self.assertEqual(json.loads(s['DIPS_REQUESTER_ADDRESSES'])['eip155:1337'],request['requested_by'])

    def test_dipper_authenticates_iisa_pool_reads(self):
        d,_=configure.configuration(self.h,self.s,self.i,self.env)
        from test_orchestration import baseline
        services=render.render(baseline())['services']
        self.assertEqual(d['iisa']['push_token'],services['iisa']['environment']['IISA_PUSH_TOKEN'])
        self.assertTrue(d['iisa']['push_token'])

    def test_observations_use_the_same_payments_deployment(self):
        d,s=configure.configuration(self.h,self.s,self.i,self.env)
        self.assertEqual(d['chain_listener']['subgraph_endpoint'],d['indexer_urls']['subgraph_endpoint'])
        self.assertEqual(json.loads(s['INDEXING_PAYMENTS_SUBGRAPH_ENDPOINTS'])['eip155:1337'],d['chain_listener']['subgraph_endpoint'])
        self.assertEqual(s['LOCAL_GATEWAY_QUERY_URL'],'http://localhost:17700/api')
        self.assertEqual(s['LOCAL_GATEWAY_PROXY_URL'],'http://gateway:7700/api')

    def test_local_signer_and_collection_window_are_valid(self):
        d,_=configure.configuration(self.h,self.s,self.i,self.env)
        self.assertNotEqual(d['signer']['secret_key'],self.env['ACCOUNT0_SECRET'])
        self.assertGreaterEqual(d['dips']['max_seconds_per_collection']-d['dips']['min_seconds_per_collection'],600)
        self.assertLessEqual(d['dips']['fallback_max_grt_per_30_days'],d['dips']['max_agreement_grt_per_30_days'])

    def test_studio_local_exceptions_are_explicit_and_narrow(self):
        _,s=configure.configuration(self.h,self.s,self.i,self.env)
        self.assertEqual(s['ENVIRONMENT'],'local')
        self.assertEqual(s['DIPS_LOCAL_TESTING_ENABLED'],'true')
        self.assertEqual(s['DIPS_LOCAL_INDEXER_STATUS_URL'],'http://indexer-service:7601/status')

    def test_all_source_versions_are_immutable(self):
        for name,pin in render.versions.items():
            with self.subTest(name=name): self.assertRegex(pin['revision'],r'^[0-9a-f]{40}$')

if __name__=='__main__': unittest.main()
