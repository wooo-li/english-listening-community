#!/usr/bin/env python3
"""Run only inside a fresh disposable MA container; never plays audio.

Uses supported HTTP/setup-flow APIs, stdlib only. Refuses a non-loopback
endpoint, an already-onboarded server, or an existing private test-state file.
Credentials and instance IDs are retained only in the private output file.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class CheckError(RuntimeError):
    pass


def private_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')
    path.chmod(0o600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--disposable', action='store_true', help='Confirm this is an isolated disposable container')
    parser.add_argument('--base-url', default='http://127.0.0.1:8095')
    parser.add_argument('--audio-root', default='/media/english')
    parser.add_argument('--output', type=Path, default=Path('/data/v2-feasibility-report.json'))
    parser.add_argument('--private-state', type=Path, default=Path('/data/v2-feasibility-private.json'))
    args = parser.parse_args()
    parsed = urllib.parse.urlsplit(args.base_url)
    if (not args.disposable or parsed.hostname not in ('127.0.0.1', 'localhost', '::1')
            or parsed.scheme != 'http' or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in ('', '/')):
        parser.error('Use --disposable and an HTTP loopback origin inside the isolated container.')
    if os.environ.get('EL_V2_DISPOSABLE') != '1':
        parser.error('Set EL_V2_DISPOSABLE=1 only in a fresh isolated test container.')
    if args.private_state.exists():
        parser.error('Private state already exists; use a newly provisioned disposable data directory.')
    if not Path(args.audio_root).is_dir():
        parser.error('The synthetic audio directory must already be mounted.')
    base = args.base_url.rstrip('/')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    report = {'scope': 'isolated_ma_bootstrap_no_audio', 'checks': [],
              'network_speaker_playback_tested': False, 'receiver_pairing_tested': False,
              'end_user_installer_tested': False, 'ha_or_mqtt_required': False}
    stage = 'startup'
    token = None
    private = {}

    def check(name: str, valid: bool, **details: object) -> None:
        if not valid:
            raise CheckError('Check failed: ' + name)
        report['checks'].append({'name': name, 'passed': True, **details})
        private_json(args.output, report)
        print(json.dumps({'check': name, 'passed': True, **details}), flush=True)

    def request(method: str, path: str, payload: object = None, bearer: str | None = None):
        headers = {'Accept': 'application/json'}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers['Content-Type'] = 'application/json'
        if bearer:
            headers['Authorization'] = 'Bearer ' + bearer
        req = urllib.request.Request(base + path, data=body, headers=headers, method=method)
        try:
            with opener.open(req, timeout=35) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError):
            data = raw.decode(errors='replace')
        return status, data

    def rpc(command: str, arguments: dict | None = None, bearer: str | None = None):
        status, data = request('POST', '/api', {'message_id': uuid.uuid4().hex,
            'command': command, 'args': arguments or {}}, token if bearer is None else bearer)
        if status != 200:
            # Raw server text is private; it may contain a configured path or ID.
            private['last_error'] = {'command': command, 'http_status': status, 'response': data}
            private_json(args.private_state, private)
            raise CheckError('MA command rejected: ' + command + ' (HTTP ' + str(status) + ')')
        if isinstance(data, dict) and 'error_code' in data and data['error_code'] is not None:
            raise CheckError('MA command returned an error: ' + command)
        # SetupFlowStep also has a nullable result; unwrap only an actual RPC envelope.
        if isinstance(data, dict) and 'message_id' in data and 'result' in data:
            return data['result']
        return data

    def form_after_progress(step: dict, timeout: float = 35):
        deadline = time.monotonic() + timeout
        while step.get('type') == 'progress' and time.monotonic() < deadline:
            time.sleep(.2)
            step = rpc('config/flows/get', {'flow_id': step['flow_id']})
        return step

    try:
        stage = 'fresh_server_guard'
        status, info = request('GET', '/info')
        check('fresh_server_not_onboarded', status == 200 and isinstance(info, dict)
              and info.get('onboard_done') is False)
        report['ma_version'] = info.get('server_version', info.get('version', 'unknown'))
        status, _ = request('POST', '/api', {'message_id': 'before-setup', 'command': 'players/all', 'args': {}})
        check('api_requires_initial_setup', status == 503)

        stage = 'first_admin_setup'
        username, password = 'v2-feasibility-admin', secrets.token_urlsafe(32)
        status, setup = request('POST', '/setup', {'username': username, 'password': password,
            'device_name': 'English Listening disposable bootstrap'})
        check('admin_bootstrap_without_ma_ui', status == 200 and isinstance(setup, dict)
              and setup.get('success') is True and bool(setup.get('token'))
              and setup.get('user', {}).get('role') == 'admin')
        token = setup['token']
        private['bootstrap_user_id'] = setup['user'].get('user_id')
        status, repeat = request('POST', '/setup', {'username': 'must-not-be-created',
            'password': secrets.token_urlsafe(32)})
        check('duplicate_admin_bootstrap_rejected', status == 400 and isinstance(repeat, dict)
              and repeat.get('success') is False)

        stage = 'builtin_login_and_backend_token'
        login = rpc('auth/login', {'username': username, 'password': password,
            'provider_id': 'builtin', 'device_name': 'English Listening test login'})
        check('builtin_login_without_ha', isinstance(login, dict) and login.get('success') is True
              and bool(login.get('access_token')))
        password = ''
        token = login['access_token']
        backend_token = rpc('auth/token/create', {'name': 'English Listening managed backend'})
        check('server_side_integration_token_created', isinstance(backend_token, str) and bool(backend_token))
        token = backend_token
        private['backend_token'] = backend_token
        private_json(args.private_state, private)
        me = rpc('auth/me')
        check('backend_token_authenticated', isinstance(me, dict) and me.get('role') == 'admin')
        status, _ = request('POST', '/api', {'message_id': 'invalid-token', 'command': 'players/all',
            'args': {}}, bearer='invalid-v2-feasibility-token')
        check('invalid_bearer_rejected', status in (401, 403))
        status, _ = request('POST', '/api', {'message_id': 'no-token', 'command': 'players/all', 'args': {}})
        check('anonymous_catalog_rejected', status in (401, 403))

        stage = 'filesystem_provider_setup'
        existing = rpc('config/providers', {'provider_domain': 'filesystem_local'})
        check('no_preconfigured_files_provider', isinstance(existing, list) and not existing)
        step = form_after_progress(rpc('config/providers/setup', {'provider_domain': 'filesystem_local'}))
        entries = {row['key']: row for row in step.get('entries', [])}
        check('filesystem_guided_form_available', step.get('type') == 'form'
              and {'path', 'content_type'}.issubset(entries))
        private['filesystem_flow_id'] = step['flow_id']
        step = form_after_progress(rpc('config/flows/submit', {'flow_id': step['flow_id'],
            'values': {'path': args.audio_root, 'content_type': 'music'}}))
        instance_id = (step.get('result') or {}).get('instance_id')
        check('filesystem_created_returned_id', step.get('type') == 'finish' and isinstance(instance_id, str)
              and bool(instance_id))
        private['filesystem_instance_id'] = instance_id
        private_json(args.private_state, private)
        providers = rpc('config/providers', {'provider_domain': 'filesystem_local', 'include_values': True})
        found = [p for p in providers if p.get('instance_id') == instance_id]
        check('provider_discoverable_without_manual_id', len(found) == 1 and found[0].get('enabled') is True)
        # Supported reconfigure exposes decrypted setup form values without touching MA config files.
        confirm = form_after_progress(rpc('config/providers/reconfigure', {'instance_id': instance_id}))
        path = next((e.get('value', e.get('default_value')) for e in confirm.get('entries', []) if e['key'] == 'path'), None)
        check('configured_audio_path_retained', confirm.get('type') == 'form' and path == args.audio_root)
        rpc('config/flows/abort', {'flow_id': confirm['flow_id']})

        stage = 'catalog_endpoints'
        players = rpc('players/all', {'return_unavailable': True, 'return_disabled': True})
        check('player_catalog_available_without_ha', isinstance(players, list), player_count=len(players))
        playlists = rpc('music/playlists/library_items', {'limit': 100, 'offset': 0})
        rows = playlists.get('items') if isinstance(playlists, dict) else playlists
        check('playlist_catalog_available_without_ha', isinstance(rows, list), playlist_count=len(rows))
        report['status'] = 'passed_scoped_bootstrap_checks'
        report['checks_passed'] = len(report['checks'])
        report['limitations'] = ['No network speaker discovery or audio: container network isolated',
            'No Receiver App pairing or end-user GUI installation',
            'No complete English Listening standalone UI/auth implementation',
            'Token rotation, restart persistence and failed-setup recovery require further checks']
        private_json(args.output, report)
        print(json.dumps({'status': report['status'], 'checks_passed': len(report['checks'])}), flush=True)
        return 0
    except Exception as exc:
        report['status'] = 'failed'
        report['failure_stage'] = stage
        report['error_type'] = type(exc).__name__
        # Only CheckError carries intentionally sanitized diagnostic text.
        if isinstance(exc, CheckError):
            report['error'] = str(exc)
        private_json(args.output, report)
        private_json(args.private_state, private)
        print(json.dumps({'status': 'failed', 'stage': stage, 'error_type': type(exc).__name__}), flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
