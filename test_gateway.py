import json,tempfile,threading,time,unittest,urllib.request,urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
from gateway import Store,Conflict,sign,verify,handler_factory
class WorkflowTests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup);self.s=Store(Path(d.name)/'test.db');self.p={'event_id':'evt1','type':'invoice.received','amount_cents':125000}
    def test_approval(self):
        self.assertEqual(self.s.ingest(self.p)['state'],'pending_review');self.assertEqual(self.s.review('evt1','approve','user')['state'],'routed');self.assertRaises(Conflict,self.s.review,'evt1','approve','user')
    def test_duplicate(self):self.s.ingest(self.p);self.assertTrue(self.s.ingest(self.p)['duplicate']);self.assertEqual(self.s.metrics()['counts'],{'pending_review':1})
    def test_conflicting_payload(self):self.s.ingest(self.p);self.assertRaises(Conflict,self.s.ingest,{**self.p,'amount_cents':2})
    def test_low_amount(self):self.assertEqual(self.s.ingest({**self.p,'amount_cents':99_999})['state'],'routed')
    def test_reject(self):self.s.ingest(self.p);self.assertEqual(self.s.review('evt1','reject','op')['state'],'rejected')
    def test_bad_amount(self):self.assertRaises(ValueError,self.s.ingest,{**self.p,'amount_cents':True})
    def test_signature(self):
        s=sign('secret',1000,b'payload');self.assertTrue(verify('secret','1000',b'payload',s,1001));self.assertFalse(verify('secret','1000',b'changed',s,1001));self.assertFalse(verify('secret','1000',b'payload',s,1301))
    def test_http(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),handler_factory(self.s,'secret','review'));t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        url=f'http://127.0.0.1:{server.server_port}'; body=json.dumps(self.p).encode(); ts=int(time.time())
        def post(path,body,headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(url+path,data=body,headers=headers),timeout=5) as r:return r.status,json.loads(r.read())
            except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
        self.assertEqual(post('/webhooks/invoices',body,{})[0],401)
        headers={'X-Timestamp':str(ts),'X-Signature':sign('secret',ts,body)}
        self.assertEqual(post('/webhooks/invoices',body,headers)[0],202);self.assertTrue(post('/webhooks/invoices',body,headers)[1]['duplicate'])
        review=json.dumps({'event_id':'evt1','decision':'approve','reviewer':'operator'}).encode();self.assertEqual(post('/review',review,{})[0],401);self.assertEqual(post('/review',review,{'X-Review-Key':'review'})[1]['state'],'routed')
