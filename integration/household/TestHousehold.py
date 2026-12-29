"""Exercise household planning and record keeping against an isolated journal."""

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

import Home
import Ledger
import Catalog
from Meals import Shanghai, arrival, delivery, recommend
from Worker import execute

Timing = {
    'Day': '2030-01-08',
    'Time': '21:00',
    'Anchor': 'LeaveWork',
    'Place': 'Home',
    'MinMinutes': 25,
    'MaxMinutes': 35,
}
Plan = {
    'Day': Timing['Day'],
    'Time': '21:00',
    'Anchor': 'LeaveWork',
    'Returning': True,
    'RoomC': 15,
    'HeatBelowC': 18,
    'CoolAboveC': 27,
    'LeadMinutes': {'HomeAC': 25, 'WaterHeater': 35, 'ElectricBlanket': 10},
}
Dish = {
    'Dish': '番茄炒蛋',
    'Variant': '标准',
    'Ingredients': '番茄、蛋',
    'Verified': True,
    'Mode': 'Delivery',
    'Fen': 2000,
    'Quantity': 1,
}


def timestamp(clock):
    return datetime.fromisoformat(Timing['Day'] + 'T' + clock).replace(tzinfo=Shanghai).timestamp()


class Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Ledger.connect(Path(folder.name) / 'Ledger.sqlite3', 'rwc')
        self.addCleanup(self.db.close)
        self.db.executescript(Ledger.Schema + Home.Schema)
        self.now = timestamp('20:50')
        self.devices = {
            'HomeAC': {
                'Program': 'HomeAC',
                'RemoteReady': True,
                'TimedOff': True,
                'Modes': ['Heat', 'Cool'],
                'RoomC': 16,
                'SampleAt': self.now,
            }
        }

    def test_delivery(self):
        times = delivery(Timing)
        self.assertEqual(times['Pay'], '2030-01-08T20:50+08:00')
        self.assertEqual(times['Latest'], '2030-01-08T21:25+08:00')
        self.assertEqual(delivery(dict(Timing, Time='23:55'))['Earliest'], '2030-01-09T00:10+08:00')

    def test_rotation(self):
        rows = [
            Dish,
            dict(Dish, Dish='鸡皮'),
            dict(Dish, Mode='Voucher'),
            dict(Dish, Ingredients='泥 鳅'),
            dict(Dish, Dish='去皮鸡腿'),
        ]
        r = recommend({'Items': rows, 'History': [{'Dish': '番茄炒蛋', 'Recent': True}]})
        self.assertEqual([x['Item']['Dish'] for x in r['Ranked']], ['去皮鸡腿'])

    def import_receipt(self):
        receipt = dict(
            Ref='Receipt01',
            Day=Timing['Day'],
            Slot='Dinner',
            Category='Delivery',
            Merchant='Example',
            Dish=Dish['Dish'],
            Details=Dish['Variant'],
            Total=2000,
        )
        with self.db:
            self.assertEqual(Ledger.update(self.db, 'RecordExpense', receipt)['State'], 'Recorded')

    def test_duplicate_receipt(self):
        self.import_receipt()
        self.import_receipt()
        self.assertEqual(Ledger.monthly(self.db, '2030-01')['FoodNet'], 2000)

    def test_planning_without_phone(self):
        workers = Catalog.workers(Path(__file__).parent)
        self.assertFalse(any(w['Id'].startswith('Phone') or w['Id'] == 'TransactionStatus' for w in workers))
        self.assertFalse(any('household-channel' in str(w['Isolation']) for w in workers))
        plan = Catalog.workflows()[0]
        menu = next(node for node in plan['Nodes'] if node['Id'] == 'Menu')
        self.assertEqual(menu['Config']['Tool'], 'FoodAnalyze')
        self.assertEqual(execute('FoodAnalyze', {'Items': [Dish]}, {})['Items'], [Dish])

    def test_feedback(self):
        self.import_receipt()
        with self.db:
            Ledger.update(self.db, 'MealFeedback', {'Ref': 'Receipt01', 'Comment': '测试', 'Score': 9})
        history = Ledger.history(self.db, '2030-01-15')
        self.assertEqual(history['Pending'], [])
        ranked = recommend({'History': history['History'], 'Items': [dict(Dish, Dish='白菜'), Dish]})
        self.assertEqual(ranked['Ranked'][0]['Mean'], 9)

    def test_refund(self):
        self.import_receipt()
        args = {'Ref': 'Receipt01', 'RefundRef': 'Refund01', 'Day': '2030-02-01', 'Fen': 1200}
        for _ in range(2):
            with self.db:
                self.assertEqual(Ledger.update(self.db, 'RecordRefund', args)['State'], 'Recorded')
        self.assertEqual(Ledger.monthly(self.db, '2030-02')['FoodNet'], -1200)
        with self.db:
            self.assertEqual(
                Ledger.update(self.db, 'RecordRefund', dict(args, RefundRef='Refund02'))['State'], 'InvalidRefund'
            )

    def test_other_workspace(self):
        with self.assertRaises(PermissionError):
            execute('MealHistory', {}, {'WorkspaceId': 'Other', 'Workspace': '/workspace'})

    def test_modes(self):
        self.assertEqual(arrival(Plan)['AC'], 'Heat')
        self.assertEqual(arrival(dict(Plan, Day='2030-07-01', RoomC=30))['AC'], 'Cool')
        self.assertEqual(arrival(dict(Plan, RoomC=22))['AC'], 'Skip')
        self.assertEqual(arrival(dict(Plan, Returning=False))['Tasks'], [])

    def schedule(self):
        with self.db:
            return Home.replace(self.db, {'Expected': 0, 'Plan': Plan}, 'Session', timestamp('20:20'))

    def wake(self):
        with self.db:
            return Home.wake(self.db, {'Revision': 1, 'Device': 'HomeAC'}, 'Session', self.now, self.devices)['State']

    def test_delay(self):
        first = self.schedule()
        self.assertEqual(first['Tasks'][0]['At'], '2030-01-08T20:40+08:00')
        with self.db:
            later = Home.replace(self.db, {'Expected': 1, 'Plan': dict(Plan, Time='21:30')}, 'Session', self.now)
        self.assertEqual(later['Tasks'][0]['At'], '2030-01-08T21:10+08:00')
        self.assertEqual(self.wake(), 'Superseded')
        self.assertEqual(self.schedule()['State'], 'Conflict')

    def test_cancel(self):
        self.schedule()
        with self.db:
            Home.replace(self.db, {'Expected': 1}, 'Session', self.now)
        self.assertEqual(self.wake(), 'Superseded')

    def test_wake(self):
        self.schedule()
        self.assertEqual(self.wake(), 'Ready')
        self.assertEqual(self.wake(), 'AlreadyClaimed')

    def test_machine_room_denied(self):
        self.schedule()
        self.devices['HomeAC']['Program'] = 'ac'
        self.assertEqual(self.wake(), 'Unbound')

    def test_stale_sample(self):
        self.schedule()
        self.devices['HomeAC']['SampleAt'] -= 301
        self.assertEqual(self.wake(), 'NeedTemperature')

    def test_stdio(self):
        messages = [
            ('initialize', {}),
            ('notifications/initialized', {}),
            ('tools/list', {}),
            ('tools/call', {'name': 'PhonePay', 'arguments': {}}),
            ('tools/call', {'name': 'DeliveryPlan', 'arguments': Timing}),
        ]
        lines = []
        for i, (method, params) in enumerate(messages):
            req = {'jsonrpc': '2.0', 'method': method, 'params': params}
            if i != 1:
                req.update(id=i)
            lines.append(json.dumps(req))
        out = subprocess.check_output(
            [sys.executable, '-I', '-B', str(Path(__file__).with_name('Worker.py')), 'Mcp'],
            input='\n'.join(lines) + '\n',
            text=True,
            timeout=10,
        )
        init, listing, denied, plan = map(json.loads, out.splitlines())
        self.assertIn('tools', init['result']['capabilities'])
        self.assertFalse(
            {'PhonePay', 'MealHistory', 'MonthlyExpenses', 'HomeWake'} & {t['name'] for t in listing['result']['tools']}
        )
        self.assertIn('error', denied)
        self.assertIn('20:50', plan['result']['content'][0]['text'])


if __name__ == '__main__':
    unittest.main()
