"""No-network tests of MA's token-authenticated Sendspin transport boundary."""
import asyncio
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

import aiohttp

from listening.ma import MAError, MusicAssistant


TOKEN = 'fixture-private-ma-token'
CLIENT_ID = 'fixture-receiver-public-identity'


def socket_fixture(answer=None):
    socket = SimpleNamespace(
        send_json=AsyncMock(), close=AsyncMock(),
        receive=AsyncMock(return_value=answer or SimpleNamespace(
            type=aiohttp.WSMsgType.TEXT, data='{"type":"auth_ok"}')))
    return socket


def session_fixture(socket=None):
    return SimpleNamespace(ws_connect=AsyncMock(return_value=socket or socket_fixture()))


class MAReceiverTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_token_is_sent_only_in_first_frame_and_socket_ownership_is_transferred(self):
        socket = socket_fixture()
        session = session_fixture(socket)
        ma = MusicAssistant('http://ma.example.invalid:8095', TOKEN, session)
        with self.assertNoLogs('listening.events', level='INFO'):
            result = await ma.open_receiver_transport(CLIENT_ID)
        self.assertIs(result, socket)
        session.ws_connect.assert_awaited_once_with(
            'ws://ma.example.invalid:8095/sendspin', heartbeat=20, max_msg_size=2**20)
        socket.send_json.assert_awaited_once_with({'type':'auth','token':TOKEN,'client_id':CLIENT_ID})
        socket.receive.assert_awaited_once_with(timeout=10)
        socket.close.assert_not_awaited()
        # Admission authenticates only. It sends no client/init, media or player
        # command and does not put either credential or identity in the URL.
        self.assertNotIn(TOKEN, str(session.ws_connect.call_args))
        self.assertNotIn(CLIENT_ID, str(session.ws_connect.call_args))

    async def test_https_and_base_path_are_preserved_without_unpaired_port_fallback(self):
        session = session_fixture()
        ma = MusicAssistant('https://ma.example.invalid/music/', TOKEN, session)
        await ma.open_receiver_transport()
        session.ws_connect.assert_awaited_once_with(
            'wss://ma.example.invalid/music/sendspin', heartbeat=20, max_msg_size=2**20)
        session.ws_connect.return_value.send_json.assert_awaited_once_with({'type':'auth','token':TOKEN})

    async def test_only_an_explicit_text_auth_ok_opens_the_transport(self):
        cases = [
            SimpleNamespace(type=aiohttp.WSMsgType.TEXT,data='{"type":"auth_failed","detail":"'+TOKEN+'"}'),
            SimpleNamespace(type=aiohttp.WSMsgType.TEXT,data='{"type":"server/init"}'),
            SimpleNamespace(type=aiohttp.WSMsgType.TEXT,data='not-json '+TOKEN),
            SimpleNamespace(type=aiohttp.WSMsgType.TEXT,data='[]'),
            SimpleNamespace(type=aiohttp.WSMsgType.TEXT,data='"auth_ok"'),
            SimpleNamespace(type=aiohttp.WSMsgType.BINARY,data=b'auth_ok'),
            SimpleNamespace(type=aiohttp.WSMsgType.CLOSE,data=4001),
            SimpleNamespace(type=aiohttp.WSMsgType.ERROR,data=RuntimeError(TOKEN)),
        ]
        for answer in cases:
            with self.subTest(type=answer.type,data=type(answer.data).__name__):
                socket = socket_fixture(answer)
                session = session_fixture(socket)
                ma = MusicAssistant('http://ma.example.invalid:8095', TOKEN, session)
                with self.assertRaises(MAError) as error:
                    await ma.open_receiver_transport(CLIENT_ID)
                socket.close.assert_awaited_once()
                self.assertEqual(session.ws_connect.await_count,1)
                self.assertNotIn(TOKEN,str(error.exception))
                self.assertNotIn('ma.example.invalid',str(error.exception))
                self.assertIsNone(error.exception.__cause__)

    async def test_connection_failure_is_generic_and_never_tries_another_endpoint(self):
        session = session_fixture()
        session.ws_connect.side_effect = aiohttp.ClientConnectionError('secret upstream detail '+TOKEN)
        ma = MusicAssistant('http://ma.example.invalid:8095', TOKEN, session)
        with self.assertRaises(MAError) as error:
            await ma.open_receiver_transport(CLIENT_ID)
        self.assertNotIn(TOKEN,str(error.exception))
        self.assertEqual(session.ws_connect.await_count,1)
        self.assertNotIn(':8927',str(session.ws_connect.call_args))

    async def test_send_and_receive_failures_close_the_transport_without_leaking_details(self):
        for stage in ('send_json','receive'):
            with self.subTest(stage=stage):
                socket = socket_fixture()
                getattr(socket,stage).side_effect = TimeoutError('secret timeout '+TOKEN)
                ma = MusicAssistant('http://ma.example.invalid:8095',TOKEN,session_fixture(socket))
                with self.assertRaises(MAError) as error:
                    await ma.open_receiver_transport(CLIENT_ID)
                socket.close.assert_awaited_once()
                self.assertNotIn(TOKEN,str(error.exception))

    async def test_cleanup_failure_does_not_replace_the_generic_boundary_error(self):
        socket = socket_fixture(SimpleNamespace(type=aiohttp.WSMsgType.CLOSE,data=4001))
        socket.close.side_effect = RuntimeError('private cleanup exception '+TOKEN)
        ma = MusicAssistant('http://ma.example.invalid:8095',TOKEN,session_fixture(socket))
        with self.assertRaises(MAError) as error:
            await ma.open_receiver_transport(CLIENT_ID)
        self.assertNotIn(TOKEN,str(error.exception))
        socket.close.assert_awaited_once()

    async def test_cancellation_remains_cancellation_and_closes_any_acquired_socket(self):
        for stage in ('send_json','receive'):
            with self.subTest(stage=stage):
                socket = socket_fixture()
                getattr(socket,stage).side_effect = asyncio.CancelledError()
                socket.close.side_effect = RuntimeError('private close failure '+TOKEN)
                ma = MusicAssistant('http://ma.example.invalid:8095',TOKEN,session_fixture(socket))
                with self.assertRaises(asyncio.CancelledError):
                    await ma.open_receiver_transport(CLIENT_ID)
                socket.close.assert_awaited_once()
        session = session_fixture()
        session.ws_connect.side_effect = asyncio.CancelledError()
        ma = MusicAssistant('http://ma.example.invalid:8095',TOKEN,session)
        with self.assertRaises(asyncio.CancelledError):
            await ma.open_receiver_transport(CLIENT_ID)
        session.ws_connect.return_value.close.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
