#!/usr/bin/env python3
"""Run Docker only through an explicitly selected local Unix socket."""
import json
import os
import re
import subprocess
import sys
from urllib.parse import urlsplit


def unix_endpoint(endpoint):
    parsed = urlsplit(endpoint)
    if (parsed.scheme != 'unix' or parsed.netloc or not parsed.path.startswith('/')
            or parsed.path == '/' or parsed.query or parsed.fragment):
        raise ValueError('DIPS requires a local unix:/// Docker endpoint')
    return endpoint


def local_environment(environment):
    env = dict(environment)
    # Reject external overrides even when a context would take precedence.
    for key in ('DOCKER_HOST', 'BUILDKIT_HOST'):
        if env.get(key):
            unix_endpoint(env[key])
    context = env.get('DOCKER_CONTEXT')
    if context or not env.get('DOCKER_HOST'):
        command = ['docker', 'context', 'inspect']
        if context:
            command.append(context)
        command += ['--format', '{{json .Endpoints.docker.Host}}']
        endpoint = json.loads(subprocess.check_output(command, env=env, text=True))
    else:
        endpoint = env['DOCKER_HOST']
    env['DOCKER_HOST'] = unix_endpoint(endpoint)
    env.pop('DOCKER_CONTEXT', None)
    env.pop('DOCKER_TLS_VERIFY', None)
    env.pop('DOCKER_CERT_PATH', None)
    env.pop('BUILDKIT_HOST', None)
    # The default docker-driver builder follows DOCKER_HOST. Do not inherit a
    # named or previously selected buildx builder that can execute remotely.
    env['BUILDX_BUILDER'] = 'default'
    return env


def main():
    args = sys.argv[1:]
    if not args or args[0] not in ('--check', 'compose', 'build', 'container'):
        raise ValueError('Expected --check, compose, build, or container start')
    if args[0] == 'container':
        if (len(args) < 3 or args[1] != 'start'
                or any(not re.fullmatch(r'[0-9a-f]{64}', value) for value in args[2:])):
            raise ValueError('Only container start with explicit full container IDs is allowed')
    env = local_environment(os.environ)
    if args == ['--check']:
        return
    if args[0] == '--check':
        raise ValueError('--check takes no arguments')
    # Do not permit command flags to override the builder selected above.
    if any(arg == '--builder' or arg.startswith('--builder=') for arg in args):
        raise ValueError('DIPS selects the local default builder')
    os.execvpe('docker', ['docker', *args], env)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'Refusing Docker operation: {error}')
