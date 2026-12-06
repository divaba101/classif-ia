import base64
import json

import pytest
import app as web


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(web, 'AUTH_USER', 'testuser')
    monkeypatch.setattr(web, 'AUTH_PASS', 'testpass')
    monkeypatch.setattr(web, 'CONFIG_FILE', str(tmp_path / 'config.json'))
    monkeypatch.setattr(web.config_module, 'CONFIG_FILE', str(tmp_path / 'config.json'))
    monkeypatch.setattr(web, 'PID_FILE', str(tmp_path / 'watcher.pid'))
    return web.app.test_client()


def auth():
    token = base64.b64encode(b'testuser:testpass').decode()
    return {'Authorization': 'Basic ' + token, 'X-Classif-IA': '1'}


def test_auth_and_cross_origin_post(client):
    assert client.get('/api/config').status_code == 401
    assert client.post('/api/config', json={'x': 1}, headers={**auth(), 'Origin': 'https://evil.example'}).status_code == 403
    assert client.post('/api/config', json={}, headers={'Authorization': auth()['Authorization']}).status_code == 403
    socket = web.socketio.test_client(web.app, flask_test_client=client)
    assert not socket.is_connected()


def test_config_preserves_extra_and_validates(client, tmp_path):
    path = tmp_path / 'config.json'
    cfg = {'source_directory': str(tmp_path / 'in'), 'target_directory': str(tmp_path / 'out'),
           'categories': ['autre'], 'other_category_name': 'autre', 'dry_run': True}
    path.write_text(json.dumps(cfg))
    response = client.post('/api/config', json={'categories': ['facture', 'autre']}, headers=auth())
    assert response.status_code == 200
    assert json.loads(path.read_text())['dry_run'] is True
    assert client.post('/api/config', json={'categories': ['../bad']}, headers=auth()).status_code == 400
    assert json.loads(path.read_text())['categories'] == ['facture', 'autre']


def test_legacy_or_stale_pid_cannot_be_stopped(client, tmp_path):
    (tmp_path / 'watcher.pid').write_text(str(__import__('os').getpid()))
    assert client.post('/api/service/stop', headers=auth()).status_code == 404


def test_socket_requires_credentials(client, monkeypatch):
    monkeypatch.setattr(web.socketio, 'start_background_task', lambda fn: object())
    monkeypatch.setattr(web, 'thread', None)
    socket = web.socketio.test_client(web.app, headers={'Authorization': auth()['Authorization']})
    assert socket.is_connected()
    socket.disconnect()
