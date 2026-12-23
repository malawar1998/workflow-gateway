"""Signed webhook intake and deterministic workflow approval API."""
import argparse, hashlib, hmac, json, os, sqlite3, time
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class Conflict(Exception):pass
class Store:
    def __init__(self,path):
        self.path=path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, payload_hash TEXT NOT NULL, amount_cents INTEGER NOT NULL, state TEXT NOT NULL, received REAL NOT NULL, reviewed REAL, reviewer TEXT)''')
    def ingest(self,payload):
        if not isinstance(payload,dict) or set(payload)!={'event_id','type','amount_cents'} or payload['type']!='invoice.received' or not isinstance(payload['event_id'],str) or not 1<=len(payload['event_id'])<=100 or type(payload['amount_cents']) is not int or not 0<payload['amount_cents']<=100_000_000:raise ValueError('invalid event')
        digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest(); event_id=payload['event_id']; amount=payload['amount_cents']
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('BEGIN IMMEDIATE'); existing=db.execute('SELECT payload_hash,state FROM events WHERE id=?',(event_id,)).fetchone()
            if existing:
                if existing[0]!=digest:raise Conflict('event ID reused with different data')
                return {'event_id':event_id,'state':existing[1],'duplicate':True}
            state='pending_review' if amount>=100_000 else 'routed'
            db.execute('INSERT INTO events VALUES (?,?,?,?,?,NULL,NULL)',(event_id,digest,amount,state,time.time()))
            return {'event_id':event_id,'state':state,'duplicate':False}
    def review(self,event_id,decision,reviewer):
        if decision not in ('approve','reject') or not isinstance(reviewer,str) or not 1<=len(reviewer.strip())<=100:raise ValueError('invalid review')
        state='routed' if decision=='approve' else 'rejected'
        with closing(sqlite3.connect(self.path)) as db, db:
            if db.execute('UPDATE events SET state=?,reviewed=?,reviewer=? WHERE id=? AND state=?',(state,time.time(),reviewer,event_id,'pending_review')).rowcount!=1:raise Conflict('event is not pending review')
        return {'event_id':event_id,'state':state}
    def metrics(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows=db.execute('SELECT state,COUNT(*) FROM events GROUP BY state').fetchall(); avg=db.execute('SELECT AVG(reviewed-received) FROM events WHERE reviewed IS NOT NULL').fetchone()[0]
        return {'counts':dict(rows),'mean_review_seconds':avg}

def sign(secret,stamp,body):return hmac.new(secret.encode(),str(stamp).encode()+b'.'+body,hashlib.sha256).hexdigest()
def verify(secret,stamp,body,signature,now=None):
    try: ts=int(stamp)
    except (ValueError,TypeError):return False
    return abs((time.time() if now is None else now)-ts)<=300 and hmac.compare_digest(sign(secret,stamp,body),signature or '')

def handler_factory(store,secret,review_key):
    class Handler(BaseHTTPRequestHandler):
        def reply(self,status,data):
            body=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        def do_GET(self):
            if self.path=='/health':self.reply(200,{'status':'ok'})
            elif self.path=='/metrics' and hmac.compare_digest(self.headers.get('X-Review-Key',''),review_key):self.reply(200,store.metrics())
            else:self.reply(404,{'error':'not found'})
        def do_POST(self):
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=16384:return self.reply(413,{'error':'invalid body size'})
                body=self.rfile.read(n)
                if self.path=='/webhooks/invoices':
                    if not verify(secret,self.headers.get('X-Timestamp'),body,self.headers.get('X-Signature')):return self.reply(401,{'error':'invalid signature'})
                    result=store.ingest(json.loads(body));self.reply(200 if result['duplicate'] else 202,result)
                elif self.path=='/review':
                    if not hmac.compare_digest(self.headers.get('X-Review-Key',''),review_key):return self.reply(401,{'error':'unauthorized'})
                    data=json.loads(body)
                    if not isinstance(data,dict) or set(data)!={'event_id','decision','reviewer'} or not all(isinstance(v,str) for v in data.values()):raise ValueError('invalid review')
                    self.reply(200,store.review(**data))
                else:self.reply(404,{'error':'not found'})
            except Conflict as e:self.reply(409,{'error':str(e)})
            except (ValueError,TypeError,UnicodeError):self.reply(400,{'error':'invalid request'})
    return Handler
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',default='workflow.db');p.add_argument('--port',type=int,default=8080);p.add_argument('--host',default='127.0.0.1');a=p.parse_args();secret=os.environ['WEBHOOK_SECRET'];key=os.environ['REVIEW_KEY']
    if not secret or not key or secret==key:raise SystemExit('Set separate nonempty secrets')
    ThreadingHTTPServer((a.host,a.port),handler_factory(Store(a.db),secret,key)).serve_forever()
