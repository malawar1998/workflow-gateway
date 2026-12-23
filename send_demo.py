import json,os,time,urllib.request,uuid
from gateway import sign
url=os.getenv('GATEWAY_URL','http://127.0.0.1:8080'); event={'event_id':uuid.uuid4().hex,'type':'invoice.received','amount_cents':125000}; body=json.dumps(event).encode(); stamp=int(time.time()); headers={'Content-Type':'application/json','X-Timestamp':str(stamp),'X-Signature':sign(os.environ['WEBHOOK_SECRET'],stamp,body)}
def post(path,body,headers):
    with urllib.request.urlopen(urllib.request.Request(url+path,data=body,headers=headers),timeout=5) as r: print(r.status,r.read().decode())
post('/webhooks/invoices',body,headers);post('/webhooks/invoices',body,headers)
print('Review the synthetic invoice using POST /review with event_id:',event['event_id'])
