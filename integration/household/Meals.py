"""Deterministic analysis of structured observations. No device or filesystem access."""

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone

Shanghai = timezone(timedelta(hours=8))
Forbidden = ('血', '泥鳅', '泥鰍', '鲶', '鯰', '鲇', '鮎', 'catfish', 'loach', 'blood')
Frequent = ('黄焖鸡', '黃燜雞')


def normalized(value):
    return re.sub(r'[\W_]', '', unicodedata.normalize('NFKC', value).casefold())


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()


def delivery(args):
    low, high = args['MinMinutes'], args['MaxMinutes']
    if high < low:
        raise ValueError('InvalidWindow')
    target = datetime.strptime(args['Day'] + ' ' + args['Time'], '%Y-%m-%d %H:%M').replace(tzinfo=Shanghai)
    if args['Anchor'] == 'LeaveWork':
        if args['Place'] != 'Home':
            raise ValueError('NeedArrival')
        target += timedelta(minutes=args.get('CommuteMinutes', 15))
    pay = target - timedelta(minutes=low)
    start = pay - timedelta(minutes=args.get('PrepMinutes', 10))
    end = pay + timedelta(minutes=high)
    result = {'Prepare': start, 'Pay': pay, 'Earliest': target, 'Latest': end}
    return {key: stamp.isoformat(timespec='minutes') for key, stamp in result.items()}


def analyze(items):
    results = []
    for item in items:
        text = normalized(item['Dish'] + item['Variant'] + item['Ingredients'])
        issues = []
        if item['Mode'] != 'Delivery':
            issues.append('NotDelivery')
        if any(word in text for word in Forbidden):
            issues.append('Excluded')
        if not item['Verified'] or not item['Ingredients'].strip():
            issues.append('CheckIngredients')
        if '鸡皮' in text or '雞皮' in text:
            issues.append('ChickenSkin')
        if (
            any(word in text for word in ('黄焖鸡', '鸡腿', '烧鸡', '烤鸡', '白切鸡', '炸鸡', '鸡肉'))
            and '去皮' not in text
        ):
            issues.append('CheckSkin')
        results.append({'Item': item, 'Issues': issues})
    return results


def recommend(args):
    history = args['History']
    rows = []
    for row in analyze(args['Items']):
        item = row['Item']
        dish = normalized(item['Dish'])
        if not dish:
            raise ValueError('MissingDish')
        related = [r for r in history if normalized(r['Dish']) == dish]
        if any(r['Recent'] for r in related):
            row['Issues'].append('RecentDish')
        if any(
            normalized(term) in normalized(item['Dish'] + item['Ingredients'] + item['Variant'])
            for term in args.get('Avoid', [])
        ):
            row['Issues'].append('PersonalExclusion')
        occasional = any(word in dish for word in Frequent)
        ratings = [r['Score'] for r in related if r.get('Score') is not None]
        row.update(
            Occasional=occasional, Votes=len(ratings), Mean=round(sum(ratings) / len(ratings), 2) if ratings else None
        )
        rows.append(row)
    valid = [row for row in rows if not row['Issues']]
    valid.sort(key=lambda r: (r['Occasional'], -(r['Mean'] if r['Votes'] else 5)))
    return {'Ranked': valid, 'Excluded': [row for row in rows if row['Issues']]}


def arrival(args):
    if not args['Returning']:
        return {'Tasks': [], 'CancelPrevious': True}
    target = datetime.strptime(args['Day'] + ' ' + args['Time'], '%Y-%m-%d %H:%M').replace(tzinfo=Shanghai)
    if args['Anchor'] == 'LeaveWork':
        target += timedelta(minutes=args.get('CommuteMinutes', 15))
    season = args.get('Season') or (
        'Winter' if target.month in (12, 1, 2) else 'Summer' if target.month in (6, 7, 8) else 'Mild'
    )
    heat, cool, room = (args.get(key) for key in ('HeatBelowC', 'CoolAboveC', 'RoomC'))
    if heat is not None and cool is not None and heat >= cool:
        raise ValueError('InvalidThresholds')
    mode = 'CheckTemperature'
    if room is not None:
        if season != 'Summer' and heat is not None and room < heat:
            mode = 'Heat'
        elif season != 'Winter' and cool is not None and room > cool:
            mode = 'Cool'
        elif (heat is not None or season == 'Summer') and (cool is not None or season == 'Winter'):
            mode = 'Skip'
    tasks = []
    revision = fingerprint({'Target': target.isoformat(), 'LeadMinutes': args['LeadMinutes']})
    for device, minutes in args['LeadMinutes'].items():
        at = target - timedelta(minutes=minutes)
        deadline = min(at + timedelta(minutes=5), target)
        prompt = (
            f'调用 HomeArrival 核对计划 {revision}。预计到家 {target.isoformat()}，本次只检查 {device}，'
            f'执行时段 {at.isoformat()} 至 {deadline.isoformat()} 前。行程变化、缺少有效绑定或超时则跳过，不能用即时遥控程序替代定时设备绑定。'
        )
        cron = {
            'Cron': f'{at.minute} {at.hour} {at.day} {at.month} *',
            'Timezone': 'Asia/Shanghai',
            'Durable': True,
            'Recurring': False,
            'Prompt': prompt,
            'ExpiresAtUnixMs': int(deadline.timestamp() * 1000),
        }
        tasks.append({'Device': device, 'At': at.isoformat(timespec='minutes'), 'CronRequest': cron})
    return {
        'Arrival': target.isoformat(timespec='minutes'),
        'Revision': revision,
        'Season': season,
        'AC': mode,
        'Tasks': sorted(tasks, key=lambda task: task['At']),
        'Scheduled': False,
    }
