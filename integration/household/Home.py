"""An atomic itinerary version shared by all wakeups; never operate an unbound device."""

import json
from datetime import datetime
from pathlib import Path

from Meals import arrival, fingerprint

Settings = Path('/opt/Armillarium/config/household-home')
Schema = """
CREATE TABLE IF NOT EXISTS Itinerary (
 Id INTEGER PRIMARY KEY CHECK(Id=1), Revision INTEGER NOT NULL, Owner TEXT NOT NULL, Plan TEXT
);
CREATE TABLE IF NOT EXISTS Wakeups (
 Revision INTEGER, Device TEXT, At INTEGER NOT NULL, PRIMARY KEY(Revision,Device)
);
"""


def current(db):
    row = db.execute('SELECT Revision,Owner,Plan FROM Itinerary WHERE Id=1').fetchone()
    if not row:
        return {'Revision': 0, 'Owner': None, 'Plan': None}
    return {'Revision': row['Revision'], 'Owner': row['Owner'], 'Plan': json.loads(row['Plan'])}


def replace(db, args, owner, now):
    db.execute('BEGIN IMMEDIATE')
    previous = current(db)
    plan = args.get('Plan')
    if args['Expected'] != previous['Revision']:
        return {'State': 'Conflict', 'Revision': previous['Revision']}
    if plan is not None:
        if not plan['Returning']:
            raise ValueError('OmitPlanToCancel')
        scheduled = arrival(plan)
        if not now < datetime.fromisoformat(scheduled['Arrival']).timestamp() <= now + 86400:
            return {'State': 'OutsideWindow'}
    revision = previous['Revision'] + 1
    db.execute(
        'INSERT INTO Itinerary VALUES (1,?,?,?) ON CONFLICT(Id) DO UPDATE SET Revision=excluded.Revision,Owner=excluded.Owner,Plan=excluded.Plan',
        (revision, owner, json.dumps(plan)),
    )
    result = {
        'State': 'Planned' if plan else 'Cancelled',
        'Revision': revision,
        'PreviousOwner': previous['Owner'],
        'Scheduled': False,
    }
    if plan:
        tasks = []
        for task in scheduled['Tasks']:
            if datetime.fromisoformat(task['At']).timestamp() <= now:
                continue
            cron = task['CronRequest']
            cron['Prompt'] = (
                f'HomeWake 核验 Revision={revision} Device={task["Device"]}，其他版本一律跳过。' + cron['Prompt']
            )
            tasks.append(task)
        result['Tasks'] = tasks
    return result


def binding():
    config = Settings / 'Bindings.json'
    return json.loads(config.read_text()) if config.exists() else {}


def bound(config, device):
    target = config.get(device, {})
    return target.get('Program') == device and target.get('RemoteReady') is True and target.get('TimedOff') is True


def summary(db):
    config = binding()
    devices = ('HomeAC', 'WaterHeater', 'ElectricBlanket')
    return dict(current(db), Bound=[name for name in devices if bound(config, name)])


def wake(db, args, owner, now, config):
    db.execute('BEGIN IMMEDIATE')
    active = current(db)
    plan = active['Plan']
    if not plan or active['Revision'] != args['Revision'] or active['Owner'] != owner:
        return {'State': 'Superseded'}
    device = args['Device']
    task = next(t for t in arrival(plan)['Tasks'] if t['Device'] == device)
    if not datetime.fromisoformat(task['At']).timestamp() <= now < task['CronRequest']['ExpiresAtUnixMs'] / 1000:
        return {'State': 'OutsideWindow'}
    target = config.get(device, {})
    if not bound(config, device):
        return {'State': 'Unbound'}
    mode = 'On'
    if device == 'HomeAC':
        if (
            not 0 <= now - target.get('SampleAt', 0) <= 300
            or type(target.get('RoomC')) not in (int, float)
            or not -40 <= target['RoomC'] <= 65
        ):
            return {'State': 'NeedTemperature'}
        decision = arrival(dict(plan, RoomC=target['RoomC']))
        mode = decision['AC']
        if mode not in ('Heat', 'Cool'):
            return {'State': mode}
    if mode not in target.get('Modes', []):
        return {'State': 'Unsupported'}
    ticket = fingerprint({'Revision': active['Revision'], 'Device': device, 'Owner': owner})
    inserted = db.execute('INSERT OR IGNORE INTO Wakeups VALUES (?,?,?)', (active['Revision'], device, int(now)))
    if not inserted.rowcount:
        return {'State': 'AlreadyClaimed'}
    return {
        'State': 'Ready',
        'Program': device,
        'Mode': mode,
        'Ticket': ticket,
        'ExpiresAtUnixMs': task['CronRequest']['ExpiresAtUnixMs'],
        'Sent': False,
    }
