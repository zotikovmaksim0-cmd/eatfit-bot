import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock


class TelegramFailure(Exception):
    pass


def extracted(name, namespace):
    tree = ast.parse((Path(__file__).parents[1] / 'bot_render.py').read_text())
    node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
    node.returns = None
    for arg in node.args.args:
        arg.annotation = None
    exec(compile(ast.Module(body=[node], type_ignores=[]), name, 'exec'), namespace)
    return namespace[name]


class StatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_expired_callback_and_blocked_customer_still_update(self):
        edit = AsyncMock()
        ns = dict(orders={'123': {'user_id': 7}}, TelegramError=TelegramFailure,
                  order_status_map=lambda: {'confirmed': 'Confirmed'},
                  now_iso=lambda: 'now', save_orders=Mock(),
                  update_order_status_message=edit)
        fn = extracted('status_callback', ns)
        query = SimpleNamespace(data='status_confirmed|123',
                                answer=AsyncMock(side_effect=TelegramFailure()),
                                message=SimpleNamespace(text='order', message_id=10,
                                                        chat=SimpleNamespace(id=20)))
        bot = SimpleNamespace(send_message=AsyncMock(side_effect=TelegramFailure()))
        await fn(SimpleNamespace(callback_query=query), SimpleNamespace(bot=bot))
        self.assertEqual(ns['orders']['123']['status'], 'confirmed')
        edit.assert_awaited_once()
        self.assertEqual(edit.call_args.kwargs['message_id'], 10)
        ns['save_orders'].assert_called_once()

    async def test_invalid_payload_cannot_change_order(self):
        ns = dict(orders={}, TelegramError=TelegramFailure,
                  order_status_map=lambda: {'confirmed': 'Confirmed'})
        fn = extracted('status_callback', ns)
        for payload in ('broken', 'status_unknown|123', 'status_paid|'):
            await fn(SimpleNamespace(callback_query=SimpleNamespace(
                data=payload, message=SimpleNamespace())), None)
        self.assertEqual(ns['orders'], {})

    async def test_same_status_is_idempotent_and_clicked_message_wins(self):
        bot = SimpleNamespace(edit_message_text=AsyncMock(
            side_effect=TelegramFailure('Message is not modified')),
            send_message=AsyncMock())
        ns = dict(orders={'123': {'manager_message_id': 99}},
                  BadRequest=TelegramFailure, now_iso=lambda: 'now',
                  save_orders=Mock(), ORDER_CHAT_ID=20,
                  order_text_with_status=lambda *a: 'order',
                  build_status_keyboard=lambda *a: 'keyboard')
        fn = extracted('update_order_status_message', ns)
        await fn('123', 'confirmed', bot, message_id=10)
        self.assertEqual(bot.edit_message_text.call_args.kwargs['message_id'], 10)
        bot.send_message.assert_not_awaited()

    async def test_webhook_acknowledges_before_database_and_processing(self):
        events = []
        async def ack():
            events.append('ack')
        def load():
            events.append('database')
        async def process(update):
            events.append('process')
        update = SimpleNamespace(callback_query=SimpleNamespace(answer=ack))
        ns = dict(asyncio=asyncio, TelegramError=TelegramFailure,
                  loyalty_request_lock=asyncio.Lock(), load_users=load,
                  Update=SimpleNamespace(de_json=lambda *a: update),
                  telegram_app=SimpleNamespace(bot=object(), process_update=process),
                  web=SimpleNamespace(Response=lambda **kw: kw))
        fn = extracted('telegram_webhook', ns)
        result = await fn(SimpleNamespace(json=AsyncMock(return_value={})))
        self.assertEqual(result['text'], 'ok')
        self.assertEqual(events, ['ack', 'database', 'process'])
