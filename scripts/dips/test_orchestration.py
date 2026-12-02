"""Docker-free regression checks for the isolated local orchestration."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def module(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + '.py'))
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


guard = module('docker_local')
prepare = module('prepare')
render = module('render')
resume = module('resume')

RUNTIME = set('''block-oracle chain dipper gateway graph-node graph-tally-aggregator
graph-tally-escrow-manager iisa indexer-agent indexer-service ipfs postgres redpanda
studio-api studio-cron studio-deployment-router studio-dips-consumer studio-query-proxy
studio-redis studio-ui tap-agent victorialogs'''.split())
INITIALIZERS = set('''dips-config dips-contracts dips-indexer-ready dips-topics
dips-volume-init graph-contracts iisa-fixture payments-subgraph studio-migrate subgraph-deploy'''.split())


def baseline():
    # The renderer receives normalized Compose objects. No Docker is needed to
    # exercise its transformations and completion-dependency classification.
    names = RUNTIME - {'studio-cron', 'studio-dips-consumer', 'victorialogs'}
    names |= {'graph-contracts', 'subgraph-deploy', 'ready', 'start-indexing',
              'iisa-scoring', 'eligibility-oracle-node', 'block-explorer'}
    services = {name: {'depends_on': {}, 'volumes': [], 'healthcheck': {},
                       'stop_signal': 'SIGKILL', 'container_name': name,
                       'ports': [{'target': 8000, 'published': '8000'}]}
                for name in names}
    services['redpanda'].update(image='test-redpanda', command=[])
    services['ipfs']['command'] = ['-c', 'ipfs init --profile=lowpower 2>/dev/null || true\nipfs daemon\n']
    services['subgraph-deploy']['build'] = {'args': {}}
    return {'services': services}


class DockerGuardTests(unittest.TestCase):
    def test_rejects_external_and_malformed_endpoints_before_context_inspection(self):
        for endpoint in ('tcp://127.0.0.1:2375', 'ssh://server', 'https://server',
                         'unix://server/run/docker.sock', 'unix:///',
                         'unix:///run/docker.sock?host=server'):
            for key in ('DOCKER_HOST', 'BUILDKIT_HOST'):
                with self.subTest(key=key, endpoint=endpoint), patch.object(guard.subprocess, 'check_output') as inspect:
                    with self.assertRaises(ValueError):
                        guard.local_environment({key: endpoint})
                    inspect.assert_not_called()

    def test_rejects_remote_current_or_named_context(self):
        for env in ({}, {'DOCKER_CONTEXT': 'remote'},
                    {'DOCKER_CONTEXT': 'remote', 'DOCKER_HOST': 'unix:///run/docker.sock'}):
            with self.subTest(env=env), patch.object(guard.subprocess, 'check_output', return_value='"ssh://remote"'):
                with self.assertRaises(ValueError):
                    guard.local_environment(env)

    def test_pins_local_context_and_builder(self):
        with patch.object(guard.subprocess, 'check_output', return_value='"unix:///run/user/1000/docker.sock"'):
            env = guard.local_environment({'DOCKER_CONTEXT': 'rootless', 'BUILDX_BUILDER': 'remote',
                                           'BUILDKIT_HOST': 'unix:///tmp/buildkit.sock', 'DOCKER_TLS_VERIFY': '1'})
        self.assertEqual(env['DOCKER_HOST'], 'unix:///run/user/1000/docker.sock')
        self.assertEqual(env['BUILDX_BUILDER'], 'default')
        for key in ('DOCKER_CONTEXT', 'DOCKER_TLS_VERIFY', 'BUILDKIT_HOST'):
            self.assertNotIn(key, env)

    def test_explicit_socket_needs_no_docker_command(self):
        with patch.object(guard.subprocess, 'check_output') as inspect:
            self.assertEqual(guard.local_environment({'DOCKER_HOST': 'unix:///var/run/docker.sock'})['DOCKER_HOST'],
                             'unix:///var/run/docker.sock')
        inspect.assert_not_called()

    def test_rejects_builder_flag_override(self):
        for args in (['build', '--builder', 'remote', '.'], ['compose', 'build', '--builder=remote']):
            with patch.object(sys, 'argv', ['guard', *args]), patch.dict(os.environ, {'DOCKER_HOST': 'unix:///run/docker.sock'}, clear=True), patch.object(guard.os, 'execvpe') as execute:
                with self.assertRaises(ValueError):
                    guard.main()
                execute.assert_not_called()

    def test_container_start_requires_explicit_full_ids(self):
        for args in (['container', 'start'], ['container', 'start', 'chain'],
                     ['container', 'start', 'a' * 12], ['container', 'stop', 'a' * 64]):
            with patch.object(sys, 'argv', ['guard', *args]), patch.object(guard.os, 'execvpe') as execute:
                with self.assertRaises(ValueError):
                    guard.main()
                execute.assert_not_called()

    def test_entrypoints_reject_remote_host_without_running_docker(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            marker = temp/'docker-was-called'
            fake = temp/'docker'
            fake.write_text('#!/bin/sh\ntouch "$DOCKER_TEST_MARKER"\nexit 99\n')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=str(temp) + os.pathsep + os.environ['PATH'],
                       DOCKER_HOST='tcp://remote:2375', DOCKER_TEST_MARKER=str(marker),
                       PYTHONDONTWRITEBYTECODE='1')
            for command in (['bash', str(HERE/'compose.sh'), 'down', '--volumes'],
                            ['bash', str(HERE/'build.sh')],
                            [sys.executable, str(HERE/'render.py')],
                            ['bash', str(HERE/'resume.sh')]):
                with self.subTest(command=command):
                    result = subprocess.run(command, env=env, capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('local unix:///', result.stderr)
                    self.assertFalse(marker.exists())


class SourceValidationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.repo = Path(self.directory.name)
        self.git('init', '--quiet', '--template=')
        (self.repo/'README.md').write_text('pinned\n')
        (self.repo/'.gitignore').write_text('src/ignored.ts\n.env.local\n')
        self.git('add', '.')
        self.git('-c', 'user.name=DIPS Test', '-c', 'user.email=dips@example.invalid',
                 '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false', 'commit', '--quiet', '-m', 'fixture')

    def git(self, *args):
        subprocess.run(['git', *args], cwd=self.repo, check=True, capture_output=True)

    def put(self, name):
        path = self.repo/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('fixture\n')
        return path

    def test_rejects_added_source_even_when_ignored(self):
        for name in ('src/added.ts', 'src/ignored.ts', '.env.local'):
            with self.subTest(name=name):
                path = self.put(name)
                with self.assertRaisesRegex(SystemExit, 'unexpected untracked'):
                    prepare.validate_sources(self.repo, 'subgraph-studio')
                path.unlink()

    def test_allows_only_exact_generated_keys(self):
        for name in ('test-private.pem', 'test-public.pem'):
            self.put('packages/keys/' + name)
        prepare.validate_sources(self.repo, 'subgraph-studio')
        self.put('packages/keys/extra.pem')
        with self.assertRaisesRegex(SystemExit, 'extra.pem'):
            prepare.validate_sources(self.repo, 'subgraph-studio')

    def test_key_exception_is_studio_only(self):
        self.put('packages/keys/test-private.pem')
        with self.assertRaisesRegex(SystemExit, 'unexpected untracked'):
            prepare.validate_sources(self.repo, 'dipper')

    def test_allows_known_build_outputs(self):
        for name in ('node_modules/a/index.js', 'packages/api/dist/index.js',
                     'packages/shared/lib/index.js', 'packages/ui/.next/cache/test',
                     'packages/db/prisma/generated-client-studio/index.js',
                     'packages/api/.turbo/build.log', 'packages/api/.tsbuildinfo/cache'):
            self.put(name)
        prepare.validate_sources(self.repo, 'subgraph-studio')

    def test_artifact_names_under_source_are_not_exempt(self):
        self.put('packages/api/src/dist/extra.ts')
        with self.assertRaisesRegex(SystemExit, 'unexpected untracked'):
            prepare.validate_sources(self.repo, 'subgraph-studio')

    def test_tracked_changes_and_deletions_still_fail(self):
        (self.repo/'README.md').write_text('changed\n')
        with self.assertRaisesRegex(SystemExit, 'tracked changes'):
            prepare.validate_sources(self.repo, 'subgraph-studio')
        (self.repo/'README.md').unlink()
        with self.assertRaisesRegex(SystemExit, 'tracked changes'):
            prepare.validate_sources(self.repo, 'subgraph-studio')


class RuntimeTests(unittest.TestCase):
    def test_render_preserves_baseline_and_enables_signal_delivery(self):
        original = baseline()
        result = render.render(copy.deepcopy(original))
        self.assertEqual(original['services']['gateway']['stop_signal'], 'SIGKILL')
        for name, service in result['services'].items():
            self.assertTrue(service['init'], name)
            self.assertEqual(service['stop_signal'], 'SIGTERM', name)
            self.assertEqual(service['stop_grace_period'], '120s' if name == 'chain' else '30s')
        self.assertEqual(result['services']['chain']['healthcheck']['start_period'], '180s')
        for name in ('gateway', 'graph-node', 'graph-tally-aggregator', 'graph-tally-escrow-manager', 'tap-agent'):
            service = result['services'][name]
            self.assertEqual(service['entrypoint'], ['bash', '/opt/dips-runtime.sh'])
            mount = next(m for m in service['volumes'] if m['target'] == '/opt/dips-runtime.sh')
            self.assertTrue(mount['read_only'])
            self.assertTrue(Path(mount['source']).read_text().splitlines()[-1].startswith('exec '))

    def test_resume_excludes_all_ten_initializers(self):
        result = render.render(baseline())
        names = set(resume.runtime_services(result))
        self.assertEqual(names, RUNTIME)
        self.assertEqual(set(result['services']) - names, INITIALIZERS)

    def test_ipfs_execs_daemon_without_changing_baseline_setup(self):
        original = baseline()
        result = render.render(copy.deepcopy(original))
        before = original['services']['ipfs']['command']
        after = result['services']['ipfs']['command']
        self.assertEqual(after[:-1], before[:-1])
        self.assertEqual(after[-1], before[-1].replace('ipfs daemon', 'exec ipfs daemon'))
        self.assertTrue(before[-1].endswith('\nipfs daemon\n'))

    def test_ipfs_fails_closed_if_baseline_launcher_changes(self):
        config = baseline()
        config['services']['ipfs']['command'][-1] = 'some-other-command\n'
        with self.assertRaisesRegex(ValueError, 'IPFS command'):
            render.render(config)

    def test_direct_dependencies_gate_runtime_after_initialization(self):
        config = render.render(baseline())
        for service, dependencies in {
            'indexer-agent': ['chain', 'postgres', 'graph-node'],
            'graph-tally-escrow-manager': ['chain', 'graph-node', 'redpanda', 'indexer-service'],
            'dipper': ['chain', 'postgres', 'redpanda', 'indexer-service'],
            'studio-api': ['postgres', 'redpanda', 'graph-node'],
        }.items():
            for dependency in dependencies:
                self.assertEqual(config['services'][service]['depends_on'][dependency]['condition'], 'service_healthy')
        layers = resume.runtime_layers(config)
        positions = {name: i for i, layer in enumerate(layers) for name in layer}
        self.assertEqual(set(positions), RUNTIME)
        for name in RUNTIME:
            for dependency in config['services'][name].get('depends_on', {}):
                if dependency in RUNTIME:
                    self.assertLess(positions[dependency], positions[name])

    def test_resume_only_starts_runtime_container_ids_in_layers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'.dips').mkdir()
            config = render.render(baseline())
            (root/'.dips/compose.json').write_text(json.dumps(config))
            states = {name: [{'Service': name, 'ID': format(i + 1, '064x'),
                              'State': 'running', 'Health': 'healthy'}]
                      for i, name in enumerate(sorted(RUNTIME | INITIALIZERS))}
            with patch.object(resume, 'ROOT', root), patch.object(resume, 'container_states', return_value=states), patch.object(resume.subprocess, 'run') as execute:
                resume.main()
            layers = resume.runtime_layers(config)
            self.assertEqual(execute.call_count, len(layers))
            started = []
            for call, layer in zip(execute.call_args_list, layers):
                command = call.args[0]
                self.assertEqual(command[:4], [sys.executable, str(root/'scripts/dips/docker_local.py'), 'container', 'start'])
                self.assertEqual(command[4:], [states[name][0]['ID'] for name in layer])
                self.assertLessEqual(call.kwargs['timeout'], 60)
                started.extend(command[4:])
            self.assertEqual(len(started), 22)
            self.assertFalse(set(started).intersection(states[name][0]['ID'] for name in INITIALIZERS))

    def test_resume_missing_container_fails_before_any_start(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'.dips').mkdir()
            (root/'.dips/compose.json').write_text(json.dumps(render.render(baseline())))
            with patch.object(resume, 'ROOT', root), patch.object(resume, 'container_states', return_value={}), patch.object(resume.subprocess, 'run') as execute:
                with self.assertRaisesRegex(RuntimeError, 'existing container'):
                    resume.main()
                execute.assert_not_called()

    def test_resume_rejects_dependency_cycle(self):
        config = render.render(baseline())
        config['services']['chain']['depends_on']['gateway'] = {'condition': 'service_healthy'}
        with self.assertRaisesRegex(ValueError, 'dependency cycle'):
            resume.runtime_layers(config)

    def test_ps_requests_full_ids_and_parses_both_compose_formats(self):
        row = {'Service': 'chain', 'ID': 'a' * 64, 'State': 'running', 'Health': 'healthy'}
        for output in (json.dumps([row]), json.dumps(row) + '\n'):
            with patch.object(resume.subprocess, 'check_output', return_value=output) as execute, patch.object(resume.time, 'monotonic', return_value=0):
                states = resume.container_states(210)
            self.assertIn('--no-trunc', execute.call_args.args[0])
            self.assertEqual(resume.runtime_containers(states, ['chain']), {'chain': row})
        with self.assertRaisesRegex(RuntimeError, 'existing container'):
            resume.runtime_containers({'chain': [{**row, 'ID': 'a' * 12}]}, ['chain'])

    def test_health_wait_allows_chain_reload_beyond_180_seconds(self):
        elapsed = [0]
        config = render.render(baseline())
        def states(deadline):
            return {'chain': [{'ID': 'a' * 64, 'State': 'running',
                               'Health': 'healthy' if elapsed[0] >= 181 else 'starting'}]}
        def advance(seconds):
            elapsed[0] += seconds
        with patch.object(resume, 'container_states', side_effect=states), patch.object(resume.time, 'monotonic', side_effect=lambda: elapsed[0]), patch.object(resume.time, 'sleep', side_effect=advance):
            resume.wait_ready(config, ['chain'], {'chain': 'a' * 64}, resume.LAYER_TIMEOUT)
        self.assertGreater(elapsed[0], 180)
        self.assertLessEqual(elapsed[0], 210)

    def test_health_wait_is_bounded_and_does_not_start_dependents(self):
        elapsed = [0]
        states = {'chain': [{'ID': 'a' * 64, 'State': 'running', 'Health': 'unhealthy'}]}
        def advance(seconds):
            elapsed[0] += seconds
        with patch.object(resume, 'container_states', return_value=states), patch.object(resume.time, 'monotonic', side_effect=lambda: elapsed[0]), patch.object(resume.time, 'sleep', side_effect=advance), patch.object(resume.subprocess, 'run') as execute:
            with self.assertRaisesRegex(RuntimeError, 'timed out'):
                resume.wait_ready(render.render(baseline()), ['chain'], {'chain': 'a' * 64}, 210)
            execute.assert_not_called()
        self.assertEqual(elapsed[0], 210)

    def test_exited_runtime_fails_readiness(self):
        states = {'chain': [{'ID': 'a' * 64, 'State': 'exited', 'ExitCode': 1}]}
        with patch.object(resume, 'container_states', return_value=states):
            with self.assertRaisesRegex(RuntimeError, 'stopped during resume'):
                resume.wait_ready(render.render(baseline()), ['chain'], {'chain': 'a' * 64}, 210)

    def test_resume_refuses_unclassified_or_wrong_project(self):
        for config in ({'name': 'production', 'services': {}},
                       {'name': 'local-network-dips', 'services': {'chain': {}}}):
            with self.assertRaises(ValueError):
                resume.runtime_services(config)

    def test_gateway_omits_external_route_and_execs_daemon(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            (temp/'env').write_text('GRAPH_NODE_GRAPHQL_PORT=8000\nINDEXER_SERVICE_PORT=7601\nGATEWAY_API_KEY=fixture\nACCOUNT0_ADDRESS=fixture\nACCOUNT1_SECRET=fixture\n')
            (temp/'lib.sh').write_text('contract_addr() { echo fixture; }\nwait_for_gql() { echo fixture; }\n')
            launcher = (HERE/'gateway.sh').read_text().replace('/opt/config/.env', str(temp/'env')).replace('/opt/shared/lib.sh', str(temp/'lib.sh')).replace('cd /opt\n', 'cd "' + str(temp) + '"\n')
            (temp/'run.sh').write_text(launcher)
            daemon = temp/'graph-gateway'
            daemon.write_text('#!' + sys.executable + '\nimport os\nfrom pathlib import Path\nPath("daemon.pid").write_text(str(os.getpid()))\n')
            daemon.chmod(0o755)
            process = subprocess.Popen(['bash', str(temp/'run.sh')], env=dict(os.environ, PATH=str(temp) + os.pathsep + os.environ['PATH']), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, stderr.decode())
            self.assertEqual(int((temp/'daemon.pid').read_text()), process.pid)
            config = json.loads((temp/'config.json').read_text())
            self.assertNotIn('x402', config)
            self.assertNotIn('https://', json.dumps(config))


if __name__ == '__main__':
    unittest.main()
