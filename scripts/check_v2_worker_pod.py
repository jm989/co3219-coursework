"""Run via kubectl exec stdin to check a deployed v2 worker without generation."""
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.request import urlopen
from uuid import UUID


def main():
    assert os.getuid() == 10001, 'Unexpected process UID'
    assert os.environ['WORKFLOW'] == 'three-role-v2'
    directory = Path(os.environ['WORKER_STATE_DIR'])
    state_file = directory / 'state.json'
    for _ in range(50):
        if state_file.is_file():
            break
        time.sleep(0.2)
    state = json.loads(state_file.read_text())
    base = os.environ['WORKER_ID']
    assert state['base_worker_id'] == base
    assert state['worker_id'].startswith(base + '-')
    UUID(state['worker_id'][len(base) + 1:])
    assert state['capabilities'] == sorted(os.environ['WORKER_CAPABILITIES'].split(','))
    # A separate temporary file never edits the worker's durable intent/result.
    with tempfile.TemporaryFile(dir=directory) as probe:
        probe.write(b'volume-check')
        probe.flush()
        os.fsync(probe.fileno())

    def get(url):
        with urlopen(url, timeout=10) as response:
            return json.load(response)

    assert get(os.environ['STORY_API_URL'].rstrip('/') + '/ready')['status'] == 'ready'
    models = get(os.environ['OLLAMA_BASE_URL'].rstrip('/') + '/api/tags')['models']
    assert os.environ['OLLAMA_MODEL'] in [model['name'] for model in models]
    print(json.dumps({'uid': os.getuid(), 'worker_id': state['worker_id'],
                      'pod_uid': base, 'capabilities': state['capabilities'],
                      'state_writable': True, 'api': 'ready',
                      'model_available': os.environ['OLLAMA_MODEL']}))


if __name__ == '__main__':
    main()
