"""Run on the server; verifies the query adapter without printing credentials."""
import json
from pathlib import Path
import urllib.request
import urllib.error
import urllib.parse

env=dict(line.split('=',1) for line in Path('/etc/shelf-agent.env').read_text().splitlines() if '=' in line)
base='https://123.57.65.127'
payload=dict(request_id='compat-smoke-20261127-q1',shelf_id='1',product='coca-cola',counted_on_shelf='2',available_in_backroom='5',confirmed='false')
def call(params, auth=True, path='/restock/tasks/query', body=None):
    headers={'Content-Type':'application/json'}
    if auth: headers['X-Restock-Key']=env['SHELF_RESTOCK_API_KEY']
    url=base+path+('?' + urllib.parse.urlencode(params) if params else '')
    req=urllib.request.Request(url,data=json.dumps(body).encode() if body is not None else b'',headers=headers,method='POST')
    try:
        with urllib.request.urlopen(req,timeout=15) as r: return r.status,json.load(r)
    except urllib.error.HTTPError as e: return e.code,json.load(e)
checks={}
for name,params,auth,want in [
    ('unconfirmed',payload,True,400),('capital_false',{**payload,'confirmed':'False'},True,400),('no_key',payload,False,401),
    ('missing',{},True,422),('negative',{**payload,'counted_on_shelf':'-1'},True,422),
    ('decimal',{**payload,'counted_on_shelf':'2.0'},True,422),
    ('ambiguous_confirmation',{**payload,'confirmed':'1'},True,422),
    ('unknown_product',{**payload,'confirmed':'true','product':'unknown'},True,404),
]:
    code,_=call(params,auth)
    assert code==want,(name,code)
    checks[name]=code
data={**payload,'confirmed':'true'}
first,task=call(data)
second,retry=call(data)
assert first in (200,201) and second==200
assert task['task_id']==retry['task_id'] and task['restock_quantity']==2 and task['status']=='pending'
checks.update(first_submit=first,retry=second,restock_quantity=2,idempotent=True)
capital_code,capital_task=call({**payload,'confirmed':'True'})
assert capital_code==200 and capital_task['task_id']==task['task_id']
checks['capital_true_same_task']=True
original={**payload,'shelf_id':1,'counted_on_shelf':2,'available_in_backroom':5,'confirmed':True}
code,same=call({},path='/restock/tasks',body=original)
assert code==200 and same['task_id']==task['task_id']
checks['original_json_returns_same_task']=True
Path('/opt/shelf-agent/state/query-verification-20261127.json').write_text(json.dumps(checks,indent=2))
print(json.dumps(checks))
