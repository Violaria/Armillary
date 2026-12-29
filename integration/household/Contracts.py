"""Shared JSON Schema contracts for Host, workflow and stdio callers."""


def obj(**fields):
    return {'type': 'object', 'properties': fields, 'required': list(fields), 'additionalProperties': False}


def optional(schema, **fields):
    schema['properties'].update(fields)
    return schema


def seq(item, low=1, high=24):
    return {'type': 'array', 'items': item, 'minItems': low, 'maxItems': high}


def number(low=0, high=1000000):
    return {'type': 'integer', 'minimum': low, 'maximum': high}


def choice(*values):
    return {'type': 'string', 'enum': list(values)}


def text(limit=80, pattern=r'^[^\x00-\x1f]+$'):
    return {'type': 'string', 'minLength': 1, 'maxLength': limit, 'pattern': pattern}


Day = text(10, r'^\d{4}-\d{2}-\d{2}$')
Clock = text(5, r'^([01]\d|2[0-3]):[0-5]\d$')
Key = text(64, r'^[a-zA-Z0-9][a-zA-Z0-9_-]+$')
Flag = {'type': 'boolean'}
Place = choice('Home', 'Company')
Slot = choice('Breakfast', 'Lunch', 'Dinner', 'Snack')
Item = obj(
    Dish=text(),
    Variant=text(),
    Ingredients=text(300),
    Verified=Flag,
    Mode=choice('Delivery', 'Pickup', 'DineIn', 'Voucher', 'Unknown'),
    Fen=number(1),
    Quantity=number(1, 10),
)
Items = seq(Item)
Timing = optional(
    obj(
        Day=Day,
        Time=Clock,
        Anchor=choice('Arrival', 'LeaveWork'),
        Place=Place,
        MinMinutes=number(1, 300),
        MaxMinutes=number(1, 300),
    ),
    CommuteMinutes=number(0, 300),
    PrepMinutes=number(0, 120),
)
History = seq(optional(obj(Dish=text(), Recent=Flag), Score=number(0, 10)), 0, 128)
Avoid = seq(text(40), 0, 100)
Receipt = obj(
    Ref=Key,
    Day=Day,
    Slot=Slot,
    Merchant=text(),
    Dish=text(),
    Details=text(240),
    Total=number(1),
    Category=choice('Delivery', 'Restaurant', 'Milk', 'Water', 'Power'),
)
Public = {
    'DeliveryPlan': (
        'Shanghai time. Time is departure or target arrival. Return preparation, payment and delivery times.',
        Timing,
    ),
    'FoodAnalyze': (
        'Check delivery mode, ingredients and skin. Use canonical dish names without store or portion.',
        obj(Items=Items),
    ),
    'FoodRecommend': (
        'Rank verified delivery options by actual ratings and seven-day rotation. Include user exclusions.',
        optional(obj(Items=Items, History=History), Avoid=Avoid),
    ),
}
Private = {
    'MealHistory': (
        'Recent dishes, real ratings and pending feedback for a Shanghai date. No spending totals.',
        obj(Day=Day),
    ),
    'MonthlyExpenses': (
        'Only on request. Paid and refunded fen in a Shanghai month by category.',
        obj(Month=text(7, r'^\d{4}-(0[1-9]|1[0-2])$')),
    ),
}
Writes = {
    'MealFeedback': (
        'Save actual user feedback verbatim for a paid meal. Score only when given on a 0 to 10 scale.',
        optional(obj(Ref=Key, Comment=text(600)), Score=number(0, 10)),
    ),
    'RecordExpense': (
        'Import a verified external payment receipt once, never a preview. Total in fen, stable local Ref.',
        Receipt,
    ),
    'RecordRefund': (
        'Record confirmed refund with unique refund reference, date and amount in fen.',
        obj(Ref=Key, RefundRef=Key, Day=Day, Fen=number(1)),
    ),
}
Leads = obj(HomeAC=number(1, 240), WaterHeater=number(1, 240), ElectricBlanket=number(1, 240))
Temperature = {'type': 'number', 'minimum': -40, 'maximum': 65}
Arrival = optional(
    obj(Day=Day, Time=Clock, Anchor=choice('LeaveWork', 'Arrival'), Returning=Flag, LeadMinutes=Leads),
    CommuteMinutes=number(0, 300),
    RoomC=Temperature,
    HeatBelowC=Temperature,
    CoolAboveC=Temperature,
    Season=choice('Winter', 'Summer', 'Mild'),
)
Public['ArrivalPlan'] = (
    'Plan one-off Asia/Shanghai home wakeups. Only use confirmed lead times. Recheck itinerary, room sensor and bindings at execution.',
    Arrival,
)

Private['HomeStatus'] = ('Read the active home arrival plan and revision before changing it.', obj())
Writes['HomeReschedule'] = (
    'Replace all wakeups together for the next 24 hours. Use Expected from HomeStatus. Omit Plan only to cancel. Returns CronCreate inputs, does not schedule.',
    optional(obj(Expected=number()), Plan=Arrival),
)
Writes['HomeWake'] = (
    'At wake time validate the latest active plan, time, device and live temperature. Claim one action once. Does not send infrared.',
    obj(Revision=number(1), Device=choice('HomeAC', 'WaterHeater', 'ElectricBlanket')),
)
Tools = Public | Private | Writes


def capabilities():
    return {
        name: {
            'Id': name,
            'Version': '1.0.0',
            'Revision': 1,
            'InputSchema': schema,
            'ParametersSchema': obj(),
            'OutputSchema': {'type': 'object'},
            'Streaming': False,
            'SideEffect': 'Reconcile' if name in Writes else 'None',
        }
        for name, (_, schema) in Tools.items()
    }
