"""Check an already-built backend image using disposable local Docker resources.

No Kubernetes, SSH, shared database, worker container or model is contacted.
Requires the cached postgres:17-bookworm image and an explicit Docker context.
"""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--context', required=True)
    parser.add_argument('--image', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output must be a new evidence file')
    prefix = 'co3219-image-' + uuid4().hex[:10]
    network, pg, api, coordinator = (prefix + suffix for suffix in ('-net', '-pg', '-api', '-coord'))
    containers = []
    network_created = False

    def docker(*command, data=None, check=True):
        result = subprocess.run(['docker', '--context', args.context, *command], input=data,
                                text=True, capture_output=True, timeout=120)
        if check and result.returncode:
            # Avoid echoing environment files, SQL input or database diagnostics.
            raise RuntimeError('Local Docker operation failed: ' + command[0])
        return (result.stdout + (result.stderr if command[0] == 'logs' else '')).strip()

    def sql(statement):
        return docker('exec', '-i', pg, 'psql', '-X', '-v', 'ON_ERROR_STOP=1', '-At',
                      '-U', 'postgres', '-d', 'storytelling', data=statement)

    def wait(check):
        until = time.monotonic() + 60
        while time.monotonic() < until:
            try:
                value = check()
                if value:
                    return value
            except (HTTPError, URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(0.2)
        raise TimeoutError('Local image check did not become ready')

    try:
        image = json.loads(docker('image', 'inspect', args.image))[0]
        pg_image = json.loads(docker('image', 'inspect', 'postgres:17-bookworm'))[0]
        assert (image['Os'], image['Architecture'], image['Config']['User']) == ('linux', 'arm64', '10001:10001')
        docker('network', 'create', network)
        network_created = True
        with tempfile.TemporaryDirectory(prefix='co3219-image-private-') as private:
            password = secrets.token_hex(24)
            admin_password = secrets.token_hex(24)
            admin_env = Path(private) / 'admin.env'
            admin_env.write_text(f'POSTGRES_PASSWORD={admin_password}\nPOSTGRES_DB=storytelling\n'
                                 f'PGHOST=localhost\nPGDATABASE=storytelling\nPGUSER=postgres\n'
                                 f'PGPASSWORD={admin_password}\nSTORY_RUNTIME_PASSWORD={password}\n'
                                 'BOOTSTRAP_FILE=/tmp/bootstrap.sql\n')
            runtime_env = Path(private) / 'runtime.env'
            runtime_env.write_text(f'PGHOST={pg}\nPGDATABASE=storytelling\nPGUSER=story_app\nPGPASSWORD={password}\n')
            for path in (admin_env, runtime_env):
                path.chmod(0o600)
            containers.append(pg)
            docker('run', '-d', '--name', pg, '--network', network, '--env-file', str(admin_env),
                   '--tmpfs', '/var/lib/postgresql/data', pg_image['Id'])
            wait(lambda: docker('exec', pg, 'pg_isready', '-U', 'postgres', check=False).endswith('accepting connections'))
            # Rehearse the real migration entrypoint on a pre-v2 schema.
            for migration in sorted((ROOT / 'migrations').glob('[0-9]*.sql'))[:4]:
                sql(migration.read_text())
            sql("CREATE TABLE public.persistence_check(id int PRIMARY KEY, note text); "
                "INSERT INTO public.persistence_check VALUES(1,'saved before v2 migration');")
            docker('cp', str(ROOT / 'migrations'), pg + ':/migrations')
            docker('cp', str(ROOT / 'scripts/bootstrap_runtime_role.sql'), pg + ':/tmp/bootstrap.sql')
            docker('cp', str(ROOT / 'k8s/backend/migrate.sh'), pg + ':/tmp/migrate.sh')
            for _ in range(2):
                docker('exec', pg, 'sh', '/tmp/migrate.sh')
            assert sql('SELECT count(*) FROM storytelling.schema_migrations;') == '5'
            assert sql('SELECT note FROM public.persistence_check WHERE id=1;') == 'saved before v2 migration'
            common = ['--network', network, '--env-file', str(runtime_env), '--read-only',
                      '--tmpfs', '/tmp:rw,nosuid,nodev', '--cap-drop', 'ALL',
                      '--security-opt', 'no-new-privileges']
            containers.append(api)
            docker('run', '-d', '--name', api, *common, '-p', '127.0.0.1::8000', args.image)
            binding = docker('port', api, '8000/tcp')
            assert binding.startswith('127.0.0.1:')
            base = 'http://' + binding

            def request(path, body=None, headers=None):
                data = None if body is None else json.dumps(body).encode()
                req = Request(base + path, data=data, headers={'Content-Type': 'application/json', **(headers or {})})
                with urlopen(req, timeout=5) as response:
                    return None if response.status == 204 else json.load(response)

            health = wait(lambda: request('/health'))
            ready = wait(lambda: request('/ready'))
            assert ready == {'status': 'ready'}
            assert docker('exec', api, 'python', '-c', 'import os; print(os.getuid())') == '10001'
            assert docker('exec', api, 'python', '-c', 'import psycopg; print(psycopg.connect().execute("SELECT current_user").fetchone()[0])') == 'story_app'
            containers.append(coordinator)
            docker('run', '-d', '--name', coordinator, *common, args.image,
                   'python', '-m', 'story_api.coordinator', '--interval', '0.1')
            docker('exec', coordinator, 'python', '-m', 'story_api.readiness')
            fixture = json.loads((ROOT / 'docs/contracts/three-role-v2-proposed.json').read_text())
            rounds = []
            for reject_final in (False, True):
                story = request('/api/stories', {'title': 'Isolated image check', 'content': 'At the station.', 'facts': []})
                sid = story['id']
                rid = request(f'/api/stories/{sid}/rounds', {'workflow': 'three-role-v2', 'prompt': 'Find the drive.'},
                              {'Idempotency-Key': str(uuid4())})['id']
                for stage in fixture['stages']:
                    claim = stage['claim']['request']
                    task = wait(lambda: request('/v2/tasks/claim', claim))
                    assert task['round_id'] == rid and task['stage_key'] == stage['stage_key']
                    lease = {'worker_id': claim['worker_id'], 'lease_id': task['lease_id']}
                    route = f'/v2/tasks/{task["task_id"]}'
                    assert request(route + '/generation-start', lease)['dispatch_granted'] is True
                    try:
                        request(route + '/generation-start', lease)
                    except HTTPError as error:
                        assert error.code == 409
                        assert json.load(error)['error']['code'] == 'generation_already_started'
                    else:
                        raise AssertionError('Repeated start was granted')
                    result = dict(stage['submission']['request']['result'])
                    if result['type'] == 'review':
                        result['candidate_id'] = task['input']['candidate']['candidate_id']
                        if reject_final:
                            result['decision'] = 'reject'
                    if task['stage_key'] == 'revision:1':
                        result['parent_candidate_id'] = task['input']['candidate']['candidate_id']
                        result['feedback_review_id'] = task['input']['feedback']['review_id']
                    body = lease | {'submission_id': str(uuid4()), 'base_version': task['base_version'], 'result': result}
                    receipt = request(route + '/result', body)
                    assert request(route + '/result', body) == receipt
                expected = 'rejected' if reject_final else 'completed'
                view = wait(lambda: (v if (v := request(f'/api/stories/{sid}/rounds/{rid}'))['status'] in ('completed', 'failed', 'rejected') else None))
                assert view['status'] == expected
                current = request(f'/api/stories/{sid}')
                assert current['version'] == int(not reject_final)
                history = int(sql(f"SELECT count(*) FROM storytelling.story_versions WHERE round_id='{rid}';"))
                assert history == int(not reject_final)
                if not reject_final:
                    assert current['content'] == 'At the station.\n\n' + fixture['stages'][5]['submission']['request']['result']['text']
                else:
                    assert current['content'] == 'At the station.'
                rounds.append({'round_id': rid, 'status': expected, 'version': current['version'], 'commit_history_rows': history})
            for name in (api, coordinator):
                logs = docker('logs', name)
                assert password not in logs and admin_password not in logs
            report = {'validation_checkout_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                      'image_tag': args.image, 'image_id': image['Id'], 'os': image['Os'],
                      'architecture': image['Architecture'], 'configured_user': image['Config']['User'],
                      'observed_uid': 10001, 'runtime_database_user': 'story_app', 'health': health, 'ready': ready,
                      'postgres_image_id': pg_image['Id'], 'migration_count': 5, 'migration_replayed': True,
                      'pre_migration_sentinel_preserved': True, 'readonly_root': True, 'dropped_capabilities': 'ALL',
                      'api_host_binding': '127.0.0.1', 'rounds': rounds,
                      'one_shot_start_denial_verified': True,
                      'scope': 'isolated local ARM64 backend containers; fixed protocol submissions; no worker container, Ollama or K3s'}
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2) + '\n')
            print(json.dumps(report, indent=2))
    finally:
        for name in reversed(containers):
            docker('rm', '-f', '-v', name, check=False)
        if network_created:
            docker('network', 'rm', network, check=False)


if __name__ == '__main__':
    main()
