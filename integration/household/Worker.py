"""Armillarium Worker v1 and local MCP stdio adapter."""

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from Contracts import Public, Tools, Writes, capabilities
from Meals import analyze, arrival, delivery, recommend


def execute(name, args, context):
    if name not in Tools:
        raise ValueError('InvalidTool')
    if name == 'DeliveryPlan':
        return delivery(args)
    if name == 'ArrivalPlan':
        return arrival(args)
    if name == 'FoodAnalyze':
        return {'Items': args['Items'], 'Analysis': analyze(args['Items']), 'Source': 'StructuredInput'}
    if name == 'FoodRecommend':
        return recommend(args)
    if context.get('WorkspaceId') != 'Household' or context.get('Workspace') != '/workspace':
        raise PermissionError()
    from contextlib import closing

    import Ledger

    path = Path('/workspace/Household.sqlite3')
    if path.is_symlink():
        raise PermissionError()
    with closing(Ledger.connect(path, 'rw' if name in Writes else 'ro')) as db, db:
        if name in ('HomeStatus', 'HomeReschedule', 'HomeWake'):
            import Home

            if name == 'HomeStatus':
                return Home.summary(db)
            if name == 'HomeReschedule':
                return Home.replace(db, args, context['SessionId'], time.time())
            return Home.wake(db, args, context['SessionId'], time.time(), Home.binding())
        if name == 'MealHistory':
            return Ledger.history(db, args['Day'])
        if name == 'MonthlyExpenses':
            return Ledger.monthly(db, args['Month'])
        return Ledger.update(db, name, args)


def worker(req, pinned):
    method = req['Method']
    match method:
        case 'Hello':
            value = {'ProtocolVersion': '1.0'}
        case 'Describe':
            value = {'Capabilities': [capabilities()[pinned]]}
        case 'Invoke':
            params = req['Params']
            if params['Capability'] != pinned:
                raise PermissionError()
            value = execute(pinned, params['Input'], params['Context'])
        case _:
            raise ValueError()
    return {'ProtocolVersion': '1.0', 'Id': req['Id'], 'Result': value}


def mcp(req):
    from jsonschema import ValidationError, validate

    if 'id' not in req:
        return
    out = {'jsonrpc': '2.0', 'id': req['id']}
    method = req.get('method')
    params = req.get('params', {})
    if method == 'initialize':
        versions = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
        version = params.get('protocolVersion')
        value = {
            'protocolVersion': version if version in versions else versions[0],
            'capabilities': {'tools': {}},
            'serverInfo': {'name': 'HouseholdPlanning', 'version': '1.0.0'},
        }
    elif method == 'ping':
        value = {}
    elif method == 'tools/list':
        value = {
            'tools': [
                {
                    'name': name,
                    'description': description,
                    'inputSchema': schema,
                    'annotations': {'readOnlyHint': True, 'openWorldHint': False},
                }
                for name, (description, schema) in Public.items()
            ]
        }
    elif method == 'tools/call':
        name = params.get('name')
        args = params.get('arguments', {})
        if name not in Public:
            return dict(out, error={'code': -32602, 'message': 'Unknown tool'})
        try:
            validate(args, Public[name][1])
            result = execute(name, args, {})
            value = {'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}], 'isError': False}
        except (ValueError, ValidationError, OverflowError):
            value = {'content': [{'type': 'text', 'text': 'Invalid planning input'}], 'isError': True}
    else:
        return dict(out, error={'code': -32601, 'message': 'Unknown method'})
    return dict(out, result=value)


def main():
    mode = sys.argv[1]
    if mode != 'Mcp' and mode not in Tools:
        raise ValueError()
    while line := sys.stdin.buffer.readline(1048577):
        if len(line) > 1048576:
            return
        try:
            req = json.loads(line)
            reply = mcp(req) if mode == 'Mcp' else worker(req, mode)
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError, RecursionError):
            if mode != 'Mcp':
                raise SystemExit(1) from None
            reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32600, 'message': 'Invalid request'}}
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=False, separators=(',', ':')), flush=True)


if __name__ == '__main__':
    main()
