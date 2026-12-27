import json
import urllib.request

import pytest

from core.local_state import LocalStateServer
from core.threat import ThreatState
from main import demo_cover_state


@pytest.mark.parametrize(('state', 'paused', 'ready', 'strict', 'expected'), [
    (ThreatState.SAFE, False, True, False, (False, False)),
    (ThreatState.THREAT, False, True, False, (True, False)),
    (ThreatState.RECOVERY, False, True, False, (True, False)),
    (ThreatState.THREAT, False, True, True, (True, True)),
    (ThreatState.PANIC, False, True, False, (True, True)),
    (ThreatState.DEGRADED, False, True, False, (True, True)),
    (ThreatState.SAFE, True, True, False, (True, True)),
    (ThreatState.SAFE, False, False, False, (True, True)),
])
def test_demo_cover_state(state, paused, ready, strict, expected):
    assert demo_cover_state(state, paused, ready, strict) == expected


def test_local_state_server():
    server = LocalStateServer(port=0)
    server.start()
    try:
        url = f'http://127.0.0.1:{server.server.server_port}/state'
        with urllib.request.urlopen(url, timeout=2) as response:
            assert json.load(response) == {'covered': True}
            assert response.headers['Cache-Control'] == 'no-store'
        server.covered = False
        with urllib.request.urlopen(url, timeout=2) as response:
            assert json.load(response) == {'covered': False}
        with urllib.request.urlopen(url + '?page=bank&count=5&elapsed=240&running=1', timeout=2) as response:
            assert json.load(response) == {'covered': False}
        assert server.metrics['bank'] == (5, 240, True)
        with urllib.request.urlopen(url + '?page=bank&count=999&elapsed=1&running=0', timeout=2):
            pass
        assert server.metrics['bank'] == (5, 240, True)
    finally:
        server.close()
