"""Receiver security, verified identity, leases and first-audio admission.

All transports and MA registrations are local fixtures; no real audio/devices.
"""
import asyncio
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from listening.app import errors
from listening.local_auth import LocalAuth, SESSION_TTL, IDLE_TTL
from listening.ma import MAError
from listening.receivers import ReceiverRegistry, MAPPING_PREFIX, LEASE_SECONDS
from listening.store import Store


class FakeEngine:
    def __init__(self):
        self.losses = []
    def get_plan(self, plan_id):
        return {"id": plan_id, "revision": 1, "config": {"enabled": False}}
    async def managed_output_lost(self, player_id, generation, reason):
        self.losses.append((player_id, generation, reason))
    async def managed_stream_authorized(self, player_id, generation, permit_id):
        return True


class ReceiverTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/"private.sqlite")
        self.clock = 100.0
        self.auth_clock = 1000.0
        self.engine = FakeEngine()
        self.origin = "http://listening.test:19098"
        self.auth = LocalAuth(self.store, self.origin, bootstrap_secret="private-fixture-code-01234567890123456789",
                              now=lambda: self.auth_clock)
        self.players = {}
        self.retain_available_on_disconnect = False
        self.protocol_frames = []
        self.upstreams = {}
        upstream_app = web.Application()
        upstream_app.router.add_get('/sendspin', self.upstream)
        self.upstream_server = TestServer(upstream_app)
        await self.upstream_server.start_server()
        self.http = aiohttp.ClientSession()
        self.ma = type('FakeMA', (), {})()
        self.ma.player = self.player
        self.ma.queue = self.queue
        self.ma.open_receiver_transport = self.open_upstream
        self.registry = ReceiverRegistry(self.store, self.ma, self.engine, self.auth,
                                         monotonic=lambda: self.clock)
        app = web.Application(middlewares=[errors, self.auth.middleware])
        self.auth.setup_routes(app)
        self.registry.setup_routes(app)
        self.server = TestServer(app)
        self.client = TestClient(self.server, cookie_jar=aiohttp.CookieJar(unsafe=True))
        await self.client.start_server()
        self.headers = {'Origin':self.origin, 'X-Requested-With':'EnglishListening'}
        response = await self.client.post('/auth/setup',headers={**self.headers,
            'X-Bootstrap-Token':'private-fixture-code-01234567890123456789'},
            json={'username':'family','password':'fixture-password'})
        self.assertEqual(response.status,201,await response.text())
        self.clients = []
        self.sockets = []
        self.ref, self.identity = 'a'*32, 'A'*43

    async def asyncTearDown(self):
        await self.registry.close()
        for socket in self.sockets:
            await socket.close()
        for client in self.clients:
            await client.close()
        await self.client.close()
        await self.http.close()
        await self.upstream_server.close()
        self.store.close()
        self.temp.cleanup()

    async def player(self, identity):
        if identity not in self.players:
            raise MAError("Not registered")
        return copy.deepcopy(self.players[identity])

    async def queue(self, identity):
        return {'queue_id':identity,'available':True,'state':'idle'}

    async def open_upstream(self, client_id=None):
        return await self.http.ws_connect(self.upstream_server.make_url('/sendspin'))

    async def upstream(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        identity = None
        async for message in ws:
            if message.type == aiohttp.WSMsgType.TEXT:
                frame = json.loads(message.data)
                self.protocol_frames.append(frame)
                if frame.get('type') == 'client/init':
                    identity = frame['payload']['client_id']
                    self.upstreams[identity] = ws
                elif frame.get('type') == 'client/hello':
                    self.players[identity] = {'player_id':identity,'provider':'sendspin','available':True,
                        'enabled':True,'type':'player','name':'Same friendly name',
                        'device_info':frame['payload']['device_info']}
            elif message.type == aiohttp.WSMsgType.BINARY:
                self.protocol_frames.append(message.data)
        if identity in self.players and not self.retain_available_on_disconnect:
            self.players[identity]['available'] = False
        return ws

    async def new_session(self):
        client = TestClient(self.server, cookie_jar=aiohttp.CookieJar(unsafe=True))
        await client.start_server()
        self.clients.append(client)
        response = await client.post('/auth/login',headers=self.headers,
            json={'username':'family','password':'fixture-password'})
        self.assertEqual(response.status,200)
        return client

    async def ticket(self, ref=None, identity=None, client=None):
        response = await (client or self.client).post('/api/receivers/ticket',headers=self.headers,
            json={'browser_ref':ref or self.ref,'receiver_id':identity or self.identity})
        self.assertEqual(response.status,200,await response.text())
        return await response.json()

    async def websocket(self, ticket, ref=None, client=None):
        ws = await (client or self.client).ws_connect('/api/receivers/transport',headers={'Origin':self.origin})
        self.sockets.append(ws)
        await ws.send_json({'$receiver':'admit','ticket':ticket['ticket'],'browser_ref':ref or self.ref})
        return ws

    async def control(self, ws, kind):
        async with asyncio.timeout(3):
            while True:
                frame = await ws.receive_json()
                if frame.get('$receiver') == kind:
                    return frame

    async def released(self, ref=None):
        async with asyncio.timeout(2):
            while (ref or self.ref) in self.registry.connections:
                await asyncio.sleep(.005)

    async def connect(self, ref=None, identity=None, client=None, *, verify=True):
        ref, identity = ref or self.ref, identity or self.identity
        ticket = await self.ticket(ref, identity, client)
        ws = await self.websocket(ticket, ref, client)
        admitted = await self.control(ws,'admitted')
        self.assertEqual(admitted['generation'],ticket['generation'])
        await ws.send_json({'type':'client/init','payload':{'client_id':identity,'version':1}})
        await ws.send_json({'type':'client/hello','payload':{
            'device_info':{'software_version':ticket['connection_marker']}}})
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':None,'rendered_seconds':0})
        if verify:
            await self.control(ws,'verified')
        return ws, ticket

    async def approve_stream(self, ws, ticket, permit, stream_id=1):
        await ws.send_json({'$receiver':'stream_check','generation':ticket['generation'],
            'permit_id':permit['permit_id'],'stream_id':stream_id})
        result = await self.control(ws,'stream_allowed')
        self.assertTrue(result['allowed'])
        self.assertEqual(result['stream_id'],stream_id)
        return result

    async def test_launch_is_scoped_echoed_and_does_not_save_or_play(self):
        data = {'browser_ref':self.ref,'plan_id':'plan_2','edit_nonce':'edit-123','selection_epoch':3}
        response = await self.client.post('/api/receivers/launch',headers=self.headers,json=data)
        flow = (await response.json())['flow']
        result = await (await self.client.get('/api/receivers/launch/'+flow)).json()
        self.assertEqual(result['status'],'pending')
        self.assertEqual({key:result[key] for key in ('plan_id','edit_nonce','selection_epoch')},
                         {key:data[key] for key in ('plan_id','edit_nonce','selection_epoch')})
        self.assertEqual(self.protocol_frames,[])
        other = await self.new_session()
        self.assertEqual((await other.get('/api/receivers/launch/'+flow)).status,404)
        ws, _ = await self.connect()
        result = await (await self.client.get('/api/receivers/launch/'+flow)).json()
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['receiver']['player_id'],self.identity)
        self.assertEqual(self.engine.losses,[])

    async def test_ticket_requires_auth_csrf_and_websocket_exact_origin(self):
        anonymous = TestClient(self.server,cookie_jar=aiohttp.CookieJar(unsafe=True))
        await anonymous.start_server()
        self.clients.append(anonymous)
        self.assertEqual((await anonymous.post('/api/receivers/ticket',headers=self.headers,
            json={'browser_ref':self.ref,'receiver_id':self.identity})).status,401)
        self.assertEqual((await self.client.post('/api/receivers/ticket',json={})).status,403)
        with self.assertRaises(aiohttp.WSServerHandshakeError) as error:
            await self.client.ws_connect('/api/receivers/transport',headers={'Origin':'http://evil.test'})
        self.assertEqual(error.exception.status,403)
        self.assertEqual(self.protocol_frames,[])

    async def test_ticket_is_single_use_expiring_and_bound_to_session_browser(self):
        ticket = await self.ticket()
        wrong = await self.new_session()
        ws = await self.websocket(ticket,client=wrong)
        self.assertEqual((await ws.receive()).type,aiohttp.WSMsgType.CLOSE)
        replay = await self.websocket(ticket)
        self.assertEqual((await replay.receive()).type,aiohttp.WSMsgType.CLOSE)
        ticket = await self.ticket()
        self.clock += 21
        expired = await self.websocket(ticket)
        self.assertEqual((await expired.receive()).type,aiohttp.WSMsgType.CLOSE)
        self.assertEqual(self.protocol_frames,[])

    async def test_identity_is_exact_and_marker_is_not_a_display_name_match(self):
        ticket = await self.ticket()
        ws = await self.websocket(ticket)
        await self.control(ws,'admitted')
        await ws.send_json({'type':'client/init','payload':{'client_id':'B'*43,'version':1}})
        self.assertEqual((await ws.receive()).json()['$receiver'],'error')
        self.assertEqual(self.protocol_frames,[])
        await ws.close()
        response = await self.client.post('/api/receivers/ticket',headers=self.headers,
            json={'browser_ref':self.ref,'receiver_id':'B'*43})
        self.assertEqual(response.status,400)

    async def test_rejection_reason_identifies_ma_duplicate_without_logging_identity(self):
        self.players[self.identity] = {'player_id': self.identity, 'available': True}
        with patch('listening.receivers.log_event') as logged:
            ticket = await self.ticket()
            ws = await self.websocket(ticket)
            await self.control(ws, 'admitted')
            await ws.send_json({'type': 'client/init', 'payload': {'client_id': self.identity, 'version': 1}})
            rejected = await self.control(ws, 'error')
            self.assertEqual(rejected['reason_code'], 'ma_already_connected')
            rows = [call.kwargs for call in logged.call_args_list if call.args[0] == 'receiver.connection_rejected']
            self.assertEqual(rows, [{'source': 'receiver', 'level': 'WARNING',
                                     'error_type': 'ValueError', 'reason_code': 'ma_already_connected'}])
            self.assertNotIn(self.identity, repr(rows))
            self.assertNotIn(ticket['ticket'], repr(rows))
        self.assertEqual(self.protocol_frames, [])

    async def test_rejection_reason_identifies_invalid_handshake_without_payload(self):
        with patch('listening.receivers.log_event') as logged:
            ticket = await self.ticket()
            ws = await self.websocket(ticket)
            await self.control(ws, 'admitted')
            await ws.send_json({'type': 'client/init', 'payload': {'client_id': 'B'*43, 'version': 1}})
            rejected = await self.control(ws, 'error')
            self.assertEqual(rejected['reason_code'], 'identity_mismatch')
            rows = [call.kwargs for call in logged.call_args_list if call.args[0] == 'receiver.connection_rejected']
            self.assertEqual(rows[0]['reason_code'], 'identity_mismatch')
            self.assertNotIn('B'*43, repr(rows))
        self.assertEqual(self.protocol_frames, [])

    async def test_unknown_rejection_does_not_log_or_return_arbitrary_exception_text(self):
        secret = 'Bearer private-upstream-token-with-sensitive-payload'
        self.ma.open_receiver_transport = AsyncMock(side_effect=RuntimeError(secret))
        with patch('listening.receivers.log_event') as logged:
            ticket = await self.ticket()
            ws = await self.websocket(ticket)
            await self.control(ws, 'admitted')
            await ws.send_json({'type': 'client/init', 'payload': {'client_id': self.identity, 'version': 1}})
            rejected = await self.control(ws, 'error')
            self.assertEqual(rejected['reason_code'], 'connection_failure')
            rows = [call.kwargs for call in logged.call_args_list if call.args[0] == 'receiver.connection_rejected']
            self.assertEqual(rows[0]['reason_code'], 'connection_failure')
            self.assertNotIn(secret, repr(rows))
            self.assertNotIn(secret, repr(rejected))

    async def test_verified_mapping_survives_restart_and_friendly_names_do_not_alias(self):
        first, one = await self.connect()
        second, two = await self.connect('b'*32,'B'*43)
        summary = await (await self.client.get('/api/receivers/current?browser_ref='+self.ref)).json()
        self.assertEqual(summary['receiver']['player_id'],self.identity)
        self.assertEqual(len(summary['managed_players']),2)
        self.assertEqual(sum(row['this_browser'] for row in summary['managed_players']),1)
        self.assertTrue(self.registry.is_managed(self.identity))
        restarted = ReceiverRegistry(self.store,self.ma,self.engine,self.auth,monotonic=lambda:self.clock)
        self.assertTrue(restarted.is_managed(self.identity))
        self.assertFalse(restarted.ready(self.identity))
        self.assertEqual(restarted.mappings[self.ref]['last_verified_marker'],one['connection_marker'])
        self.auth.on_session_revoked = self.registry.session_revoked

    async def test_lease_loss_reconnects_owned_ma_row_during_retention_without_resuming(self):
        # Real MA keeps a warm-disconnected player available for 180 seconds.
        self.retain_available_on_disconnect = True
        first, old = await self.connect()
        pending = asyncio.create_task(self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1'))
        prepare = await self.control(first,'prepare')
        await first.send_json({'$receiver':'prepared','generation':old['generation'],
                              'permit_id':prepare['permit_id']})
        permit = await pending
        await self.approve_stream(first,old,permit)
        self.clock += LEASE_SECONDS+1
        self.registry.start()
        self.assertEqual((await first.receive(timeout=2)).type,aiohttp.WSMsgType.CLOSE)
        await self.released()
        self.assertTrue(self.players[self.identity]['available'])
        self.assertEqual(self.players[self.identity]['device_info']['software_version'],old['connection_marker'])

        with patch('listening.receivers.log_event') as logged:
            second, new = await self.connect()
            rows = [call.kwargs for call in logged.call_args_list
                    if call.args[0] == 'receiver.reconnect_admitted']
            self.assertEqual(rows,[{'source':'receiver','generation':new['generation']}])
            self.assertNotIn(self.identity,repr(rows))
            self.assertNotIn(old['connection_marker'],repr(rows))
        self.assertTrue(self.registry.ready(self.identity,new['generation']))
        self.assertNotEqual(new['generation'],old['generation'])
        self.assertNotEqual(new['connection_marker'],old['connection_marker'])
        self.assertEqual(self.registry.mappings[self.ref]['last_verified_marker'],new['connection_marker'])
        self.assertIsNone(self.registry.connections[self.ref].permit)
        self.assertEqual(self.registry.rendered_seconds(self.identity,**permit),0)
        self.assertEqual(self.engine.losses,[(self.identity,old['generation'],'lease_expired')])
        self.assertFalse(any(frame.get('type') == 'server/command' for frame in self.protocol_frames
                             if isinstance(frame,dict)))
        self.assertFalse(second.closed)

    async def test_owned_reconnect_still_requires_fresh_marker_queue_and_audio_evidence(self):
        self.retain_available_on_disconnect = True
        first, old = await self.connect()
        await first.close()
        await self.released()
        ticket = await self.ticket()
        ws = await self.websocket(ticket)
        await self.control(ws,'admitted')
        await ws.send_json({'type':'client/init','payload':{'client_id':self.identity,'version':1}})
        # The retained old registration permits only the authenticated handshake;
        # it cannot make this new generation ready or grant any render permit.
        await asyncio.sleep(.15)
        self.assertFalse(self.registry.ready(self.identity))
        self.assertEqual(self.registry.mappings[self.ref]['last_verified_marker'],old['connection_marker'])
        self.assertIsNone(self.registry.connections[self.ref].permit)
        original_queue = self.ma.queue
        self.ma.queue = AsyncMock(return_value={'queue_id':'foreign-queue','available':True})
        await ws.send_json({'type':'client/hello','payload':{
            'device_info':{'software_version':ticket['connection_marker']}}})
        await asyncio.sleep(.15)
        self.assertFalse(self.registry.connections[self.ref].verified)
        self.ma.queue = original_queue
        await self.control(ws,'verified')
        self.assertFalse(self.registry.ready(self.identity))
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':None,'rendered_seconds':0})
        await self.control(ws,'alive')
        self.assertTrue(self.registry.ready(self.identity))
        self.assertIsNone(self.registry.connections[self.ref].permit)

    async def test_available_foreign_or_unproved_ma_rows_cannot_use_owned_reconnect(self):
        marker = 'el-receiver/2.'+'c'*32
        safe_mapping = {'receiver_id':self.identity,'player_id':self.identity,'verified':True,
                        'last_verified_marker':marker}
        safe_player = {'player_id':self.identity,'provider':'sendspin','type':'player',
                       'available':True,'enabled':True,'device_info':{'software_version':marker}}
        cases = [
            ('unverified',{'verified':False},{}),
            ('no_proven_marker',{'last_verified_marker':None,'last_marker':marker},{}),
            ('wrong_mapping_player',{'player_id':'B'*43},{}),
            ('foreign_marker',{}, {'device_info':{'software_version':'el-receiver/2.'+'d'*32}}),
            ('foreign_player',{}, {'player_id':'B'*43}),
            ('foreign_provider',{}, {'provider':'airplay'}),
            ('foreign_type',{}, {'type':'group'}),
            ('disabled_player',{}, {'enabled':False}),
        ]
        for name, changed_mapping, changed_player in cases:
            with self.subTest(name=name):
                self.registry.mappings[self.ref] = {**safe_mapping,**changed_mapping}
                self.players[self.identity] = {**safe_player,**changed_player}
                ticket = await self.ticket()
                ws = await self.websocket(ticket)
                await self.control(ws,'admitted')
                await ws.send_json({'type':'client/init','payload':{'client_id':self.identity,'version':1}})
                rejected = await self.control(ws,'error')
                self.assertEqual(rejected['reason_code'],'ma_already_connected')
                await ws.close()
                await self.released()
        self.assertEqual(self.protocol_frames,[])

    async def test_failed_pending_ticket_does_not_replace_last_verified_reconnect_proof(self):
        self.retain_available_on_disconnect = True
        first, old = await self.connect()
        await first.close()
        await self.released()
        abandoned = await self.ticket()
        self.assertNotEqual(abandoned['connection_marker'],old['connection_marker'])
        self.assertEqual(self.registry.mappings[self.ref]['last_verified_marker'],old['connection_marker'])
        # Restore durable state, as after a service restart. An issued ticket's
        # unproved last_marker must not overwrite the last verified MA marker.
        self.registry.mappings = {key[len(MAPPING_PREFIX):]:value
                                 for key,value in self.store.items(MAPPING_PREFIX).items()}
        second, _ = await self.connect()
        self.assertTrue(self.registry.ready(self.identity))
        self.assertFalse(second.closed)

    async def test_preissued_ticket_cannot_replace_live_owned_receiver(self):
        spare = await self.ticket()
        first, _ = await self.connect()
        original_upstream = self.upstreams[self.identity]
        ws = await self.websocket(spare)
        self.assertEqual((await ws.receive()).type,aiohttp.WSMsgType.CLOSE)
        self.assertTrue(self.registry.ready(self.identity))
        self.assertIs(self.upstreams[self.identity],original_upstream)
        self.assertFalse(first.closed)

    async def test_prepare_ack_precedes_start_and_revocation_fences_old_evidence(self):
        ws, ticket = await self.connect()
        pending = asyncio.create_task(self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1'))
        prepare = await self.control(ws,'prepare')
        self.assertFalse(pending.done())
        self.assertEqual(self.registry.rendered_seconds(self.identity,ticket['generation'],prepare['permit_id']),0)
        await ws.send_json({'$receiver':'prepared','generation':ticket['generation'],'permit_id':'wrong'})
        await asyncio.sleep(.02)
        self.assertFalse(pending.done())
        await ws.send_json({'$receiver':'prepared','generation':ticket['generation'],'permit_id':prepare['permit_id']})
        permit = await pending
        self.assertEqual(permit,{'generation':ticket['generation'],'permit_id':prepare['permit_id']})
        await self.approve_stream(ws,ticket,permit)
        self.clock += 2
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':permit['permit_id'],'rendered_seconds':2})
        await self.control(ws,'alive')
        self.assertEqual(self.registry.rendered_seconds(self.identity,**permit),2)
        await self.registry.revoke(self.identity,**permit)
        self.assertEqual((await self.control(ws,'revoke'))['permit_id'],permit['permit_id'])
        self.assertEqual(self.registry.rendered_seconds(self.identity,**permit),0)
        self.assertTrue(self.registry.ready(self.identity))
        self.assertEqual(self.engine.losses,[])
        self.assertFalse(any('$receiver' in frame for frame in self.protocol_frames if isinstance(frame,dict)))

    async def test_audio_suspension_loses_only_matching_generation_without_queue_clock_credit(self):
        ws, ticket = await self.connect()
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'suspended','permit_id':None,'rendered_seconds':0})
        await ws.receive()
        await asyncio.sleep(.05)
        self.assertFalse(self.registry.ready(self.identity))
        self.assertEqual(self.engine.losses,[(self.identity,ticket['generation'],'audio_suspended')])

    async def test_logout_is_scoped_and_absolute_expiry_is_revalidated(self):
        first, one = await self.connect()
        other = await self.new_session()
        second, two = await self.connect('b'*32,'B'*43,other)
        await self.client.post('/auth/logout',headers=self.headers,json={})
        self.assertFalse(self.registry.ready(self.identity))
        self.assertTrue(self.registry.ready('B'*43))
        self.assertEqual((await first.receive()).type,aiohttp.WSMsgType.CLOSE)
        self.auth_clock += SESSION_TTL
        self.assertFalse(self.registry.ready('B'*43))
        self.registry.start()
        self.assertEqual((await second.receive(timeout=2)).type,aiohttp.WSMsgType.CLOSE)

    async def test_lease_expiry_revokes_before_async_engine_reconciliation(self):
        ws, ticket = await self.connect()
        pending = asyncio.create_task(self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1'))
        prepare = await self.control(ws,'prepare')
        await ws.send_json({'$receiver':'prepared','generation':ticket['generation'],
                              'permit_id':prepare['permit_id']})
        permit = await pending
        await self.approve_stream(ws,ticket,permit)
        blocked = asyncio.Event()
        async def wait_for_reconciliation(*args):
            await blocked.wait()
        self.engine.managed_output_lost = AsyncMock(side_effect=wait_for_reconciliation)
        self.clock += LEASE_SECONDS+1
        self.assertFalse(self.registry.ready(self.identity))
        self.registry.start()
        self.assertEqual((await ws.receive(timeout=2)).type,aiohttp.WSMsgType.CLOSE)
        self.assertFalse(self.registry.connections[self.ref].connected if self.ref in self.registry.connections else False)
        self.assertEqual(self.registry.rendered_seconds(self.identity,**permit),0)
        blocked.set()

    async def test_delayed_idle_telemetry_keeps_transport_without_readiness_or_listening_credit(self):
        ws, ticket = await self.connect()
        connection = self.registry.connections[self.ref]
        original_upstream = self.upstreams[self.identity]
        self.clock += 20
        self.registry.start()
        # Allow at least one monitor pass after a browser's delayed idle timer.
        await asyncio.sleep(.55)
        self.assertTrue(connection.connected)
        self.assertFalse(ws.closed)
        self.assertIs(self.registry.connections[self.ref],connection)
        self.assertFalse(self.registry.ready(self.identity,ticket['generation']))
        self.assertEqual(self.registry.rendered_seconds(self.identity,ticket['generation'],'old-permit'),0)
        self.assertFalse(self.registry.drained(self.identity,ticket['generation'],'old-permit'))
        with self.assertRaisesRegex(MAError,'enable audio before listening'):
            await self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1')
        self.assertIsNone(connection.permit)
        current = await (await self.client.get('/api/receivers/current?browser_ref='+self.ref)).json()
        self.assertTrue(current['receiver']['connected'])
        self.assertFalse(current['receiver']['ready'])
        self.assertEqual(self.engine.losses,[])

        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':None,'rendered_seconds':0})
        await self.control(ws,'alive')
        self.assertTrue(self.registry.ready(self.identity,ticket['generation']))
        self.assertIs(self.registry.connections[self.ref],connection)
        self.assertIs(self.upstreams[self.identity],original_upstream)
        self.assertIsNone(connection.permit)
        self.assertEqual(self.engine.losses,[])

    async def test_expired_inflight_prepare_is_not_treated_as_idle_transport(self):
        ws, ticket = await self.connect()
        pending = asyncio.create_task(self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1'))
        await self.control(ws,'prepare')
        connection = self.registry.connections[self.ref]
        self.assertFalse(connection.permit['acked'])
        self.clock += 20
        self.registry.start()
        self.assertEqual((await ws.receive(timeout=2)).type,aiohttp.WSMsgType.CLOSE)
        with self.assertRaises(MAError):
            await pending
        self.assertFalse(connection.connected)
        self.assertIsNone(connection.permit)
        self.assertFalse(self.registry.ready(self.identity,ticket['generation']))

    async def test_unverified_transport_still_expires_without_idle_exception(self):
        ticket = await self.ticket()
        ws = await self.websocket(ticket)
        await self.control(ws,'admitted')
        await ws.send_json({'type':'client/init','payload':{'client_id':self.identity,'version':1}})
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':None,'rendered_seconds':0})
        await self.control(ws,'alive')
        connection = self.registry.connections[self.ref]
        self.assertFalse(connection.verified)
        self.clock += 20
        self.registry.start()
        self.assertEqual((await ws.receive(timeout=2)).type,aiohttp.WSMsgType.CLOSE)
        self.assertFalse(connection.connected)
        self.assertFalse(self.registry.ready(self.identity,ticket['generation']))

    async def test_duplicate_page_cannot_take_over_live_receiver(self):
        ws, ticket = await self.connect()
        duplicate = await self.client.post('/api/receivers/ticket',headers=self.headers,
            json={'browser_ref':self.ref,'receiver_id':self.identity})
        self.assertEqual(duplicate.status,409)
        self.assertTrue(self.registry.ready(self.identity))
        self.assertFalse(ws.closed)

    async def test_fresh_marker_and_queue_relation_are_required_for_ready(self):
        ticket = await self.ticket()
        ws = await self.websocket(ticket)
        await self.control(ws,'admitted')
        await ws.send_json({'type':'client/init','payload':{'client_id':self.identity,'version':1}})
        async with asyncio.timeout(1):
            while self.identity not in self.upstreams:
                await asyncio.sleep(.005)
        # Register the right protocol ID with stale metadata, like an old MA row.
        self.players[self.identity] = {'player_id':self.identity,'provider':'sendspin','available':True,
            'enabled':True,'type':'player','name':'Same friendly name',
            'device_info':{'software_version':'old-generation'}}
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':None,'rendered_seconds':0})
        await self.control(ws,'alive')
        await asyncio.sleep(.15)
        self.assertFalse(self.registry.ready(self.identity))
        self.players[self.identity]['device_info']['software_version'] = ticket['connection_marker']
        original = self.ma.queue
        self.ma.queue = AsyncMock(return_value={'queue_id':'another-player','available':True,'state':'idle'})
        await asyncio.sleep(.15)
        self.assertFalse(self.registry.ready(self.identity))
        self.ma.queue = original
        await self.control(ws,'verified')
        self.assertTrue(self.registry.ready(self.identity))

    async def test_stale_generation_and_implausible_progress_cannot_grant_credit(self):
        ws, ticket = await self.connect()
        pending = asyncio.create_task(self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1'))
        prepare = await self.control(ws,'prepare')
        await ws.send_json({'$receiver':'prepared','generation':ticket['generation'],'permit_id':prepare['permit_id']})
        permit = await pending
        await self.approve_stream(ws,ticket,permit)
        self.clock += 1
        await ws.send_json({'$receiver':'telemetry','generation':'old-generation',
            'audio_state':'suspended','permit_id':permit['permit_id'],'rendered_seconds':1000})
        await asyncio.sleep(.02)
        self.assertTrue(self.registry.ready(self.identity))
        self.assertEqual(self.registry.rendered_seconds(self.identity,**permit),0)
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':permit['permit_id'],'rendered_seconds':1000})
        await self.control(ws,'alive')
        self.assertLessEqual(self.registry.rendered_seconds(self.identity,**permit),1.25)

    async def test_pending_prepare_is_cancelled_on_loss(self):
        ws, ticket = await self.connect()
        pending = asyncio.create_task(self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1'))
        await self.control(ws,'prepare')
        await ws.close()
        with self.assertRaises(MAError):
            await pending
        self.assertFalse(self.registry.ready(self.identity))

    async def test_inputs_are_bounded_and_credentials_are_not_accepted_from_urls(self):
        response = await self.client.post('/api/receivers/ticket',headers=self.headers,
            json={'browser_ref':self.ref,'receiver_id':self.identity,'padding':'x'*4096})
        self.assertEqual(response.status,413)
        response = await self.client.get('/api/receivers/current?browser_ref=bad')
        self.assertEqual(response.status,400)
        # A query parameter is not an admission ticket, even in a signed-in tab.
        ticket = await self.ticket()
        ws = await self.client.ws_connect('/api/receivers/transport?ticket='+ticket['ticket'],
            headers={'Origin':self.origin})
        self.sockets.append(ws)
        await ws.send_json({'$receiver':'admit','browser_ref':self.ref})
        self.assertEqual((await ws.receive()).type,aiohttp.WSMsgType.CLOSE)
        self.assertEqual(self.protocol_frames,[])

    async def test_foreign_stream_is_denied_without_blocking_sdk_relay(self):
        ws, ticket = await self.connect()
        pending = asyncio.create_task(self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1'))
        prepare = await self.control(ws,'prepare')
        await ws.send_json({'$receiver':'prepared','generation':ticket['generation'],'permit_id':prepare['permit_id']})
        permit = await pending
        query_started, query_finish = asyncio.Event(), asyncio.Event()
        async def unauthorized(*args):
            query_started.set()
            await query_finish.wait()
            return False
        self.engine.managed_stream_authorized = unauthorized
        await ws.send_json({'$receiver':'stream_check','generation':ticket['generation'],
            'permit_id':permit['permit_id'],'stream_id':7})
        await query_started.wait()
        await ws.send_json({'type':'client/time','payload':{'client_transmitted':123}})
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':permit['permit_id'],'rendered_seconds':100})
        await self.control(ws,'alive')
        self.assertTrue(any(frame.get('type') == 'client/time' for frame in self.protocol_frames
                            if isinstance(frame,dict)))
        self.assertEqual(self.registry.rendered_seconds(self.identity,**permit),0)
        query_finish.set()
        denied = await self.control(ws,'stream_allowed')
        self.assertFalse(denied['allowed'])
        self.assertEqual(denied['stream_id'],7)
        await self.control(ws,'revoke')
        self.assertIsNone(self.registry.connections[self.ref].permit)
        self.assertTrue(self.registry.ready(self.identity))

    async def test_revocation_cancels_stream_check_and_cannot_allow_a_newer_permit(self):
        ws, ticket = await self.connect()
        pending = asyncio.create_task(self.registry.prepare_start(self.identity,'plan_1','session-1','attempt-1'))
        prepare = await self.control(ws,'prepare')
        await ws.send_json({'$receiver':'prepared','generation':ticket['generation'],'permit_id':prepare['permit_id']})
        permit = await pending
        started, cancelled = asyncio.Event(), asyncio.Event()
        async def delayed(*args):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        self.engine.managed_stream_authorized = delayed
        await ws.send_json({'$receiver':'stream_check','generation':ticket['generation'],
            'permit_id':permit['permit_id'],'stream_id':8})
        await started.wait()
        await self.registry.revoke(self.identity,**permit)
        await self.control(ws,'revoke')
        await cancelled.wait()
        self.assertIsNone(self.registry.connections[self.ref].permit)
        self.assertIsNone(self.registry.connections[self.ref].stream_check_task)

    async def test_control_namespace_cannot_smuggle_protocol_frames(self):
        ws, ticket = await self.connect()
        count = len(self.protocol_frames)
        await ws.send_json({'$receiver':'telemetry','generation':ticket['generation'],
            'audio_state':'running','permit_id':None,'rendered_seconds':0,
            'type':'client/command','payload':{'command':'play'}})
        await self.control(ws,'error')
        self.assertEqual(len(self.protocol_frames),count)
        self.assertFalse(self.registry.ready(self.identity))

    async def test_client_generated_marker_is_reserved_and_replay_rejected(self):
        marker = 'el-receiver/2.'+'1'*32
        body = {'browser_ref':self.ref,'receiver_id':self.identity,'connection_marker':marker}
        response = await self.client.post('/api/receivers/ticket',headers=self.headers,json=body)
        self.assertEqual(response.status,200)
        self.assertEqual((await response.json())['connection_marker'],marker)
        duplicate = await self.client.post('/api/receivers/ticket',headers=self.headers,json=body)
        self.assertEqual(duplicate.status,400)
        malformed = await self.client.post('/api/receivers/ticket',headers=self.headers,
            json={**body,'browser_ref':'b'*32,'receiver_id':'B'*43,'connection_marker':'old-marker'})
        self.assertEqual(malformed.status,400)
        self.assertNotIn(MAPPING_PREFIX+'b'*32,self.store.items())


class ReceiverDrainEvidenceTests(unittest.IsolatedAsyncioTestCase):
    """No-network evidence tests; the transport is a mock, not a bound socket."""

    async def asyncSetUp(self):
        from types import SimpleNamespace
        from listening.receivers import _Connection
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/'drain.sqlite')
        self.clock = 100.0
        self.engine = FakeEngine()
        self.auth = SimpleNamespace(session_identity=lambda *args, **kwargs: {'method':'cookie'})
        self.registry = ReceiverRegistry(self.store,None,self.engine,self.auth,monotonic=lambda:self.clock)
        self.ws = SimpleNamespace(closed=False,send_json=AsyncMock(),close=AsyncMock())
        self.connection = _Connection('a'*32,'A'*43,'generation-1','marker','session-key',self.ws,
            last_seen=self.clock,player_id='A'*43,verified=True,audio_running=True)
        self.registry.connections[self.connection.browser_ref] = self.connection

    async def asyncTearDown(self):
        await self.registry.close()
        self.store.close()
        self.temp.cleanup()

    async def prepare(self):
        task = asyncio.create_task(self.registry.prepare_start('A'*43,'plan_1','session-1','attempt-1'))
        while self.connection.prepared is None:
            await asyncio.sleep(0)
        permit = self.connection.permit['permit_id']
        await self.registry._control(self.connection,{'$receiver':'prepared',
            'generation':'generation-1','permit_id':permit})
        return await task

    async def authorize(self, permit, stream_id=1):
        await self.registry._control(self.connection,{'$receiver':'stream_check',
            'generation':'generation-1','permit_id':permit['permit_id'],'stream_id':stream_id})
        await self.connection.stream_check_task

    async def report(self, permit, **changes):
        body = {'$receiver':'telemetry','generation':'generation-1','permit_id':permit['permit_id'],
                'audio_state':'running','rendered_seconds':0.0}
        body.update(changes)
        await self.registry._control(self.connection,body)

    async def test_tail_completion_requires_exact_current_authorized_permit(self):
        permit = await self.prepare()
        self.assertFalse(self.registry.drained('A'*43,**permit))
        await self.report(permit,stream_drained=True)
        self.assertFalse(self.registry.drained('A'*43,**permit))
        await self.authorize(permit)
        self.clock += 2
        await self.report(permit,rendered_seconds=1.97,stream_drained=True)
        self.assertTrue(self.registry.drained('A'*43,**permit))
        self.assertEqual(self.registry.rendered_seconds('A'*43,**permit),1.97)
        self.assertFalse(self.registry.drained('A'*43,'stale-generation',permit['permit_id']))
        self.assertFalse(self.registry.drained('A'*43,permit['generation'],'stale-permit'))
        self.assertFalse(self.registry.drained('another-player',**permit))

    async def test_drain_resets_on_each_new_stream_prepare_revoke_and_loss(self):
        permit = await self.prepare()
        await self.authorize(permit)
        await self.report(permit,stream_drained=True)
        self.assertTrue(self.registry.drained('A'*43,**permit))
        started, complete = asyncio.Event(), asyncio.Event()
        async def deferred(*args):
            started.set()
            await complete.wait()
            return True
        self.engine.managed_stream_authorized = deferred
        await self.registry._control(self.connection,{'$receiver':'stream_check',
            'generation':'generation-1','permit_id':permit['permit_id'],'stream_id':2})
        await started.wait()
        self.assertFalse(self.registry.drained('A'*43,**permit))
        await self.report(permit,stream_drained=True)
        self.assertFalse(self.registry.drained('A'*43,**permit))
        complete.set()
        await self.connection.stream_check_task
        self.assertFalse(self.registry.drained('A'*43,**permit))
        await self.report(permit,stream_drained=True)
        self.assertTrue(self.registry.drained('A'*43,**permit))
        new_permit = await self.prepare()
        self.assertFalse(self.registry.drained('A'*43,**new_permit))
        self.engine.managed_stream_authorized = AsyncMock(return_value=True)
        await self.authorize(new_permit)
        await self.report(new_permit,stream_drained=True)
        await self.registry.revoke('A'*43,**new_permit)
        self.assertFalse(self.registry.drained('A'*43,**new_permit))
        new_permit = await self.prepare()
        await self.authorize(new_permit)
        await self.report(new_permit,stream_drained=True)
        self.registry._lose(self.connection,'transport_lost')
        self.assertFalse(self.registry.drained('A'*43,**new_permit))

    async def test_completion_is_strict_boolean_and_legacy_telemetry_defaults_false(self):
        permit = await self.prepare()
        await self.authorize(permit)
        for value in (None,0,1,'true',[],{}):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError,'completion evidence'):
                    await self.report(permit,stream_drained=value)
        await self.report(permit,stream_drained=True)
        self.assertTrue(self.registry.drained('A'*43,**permit))
        await self.report(permit)
        self.assertFalse(self.registry.drained('A'*43,**permit))

    async def test_stale_reports_and_expired_presence_cannot_finish_a_stream(self):
        permit = await self.prepare()
        await self.authorize(permit)
        await self.report(permit,generation='old-generation',stream_drained=True)
        await self.report(permit,permit_id='old-permit',stream_drained=True)
        self.assertFalse(self.registry.drained('A'*43,**permit))
        await self.report(permit,stream_drained=True)
        self.assertTrue(self.registry.drained('A'*43,**permit))
        self.clock += LEASE_SECONDS+1
        self.assertFalse(self.registry.drained('A'*43,**permit))


if __name__ == '__main__':
    unittest.main()
