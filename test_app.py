import base64, tempfile, unittest
from unittest.mock import patch, Mock
import app as a

class Event(unittest.TestCase):
    def test_event(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(a,'DB',folder+'/test.sqlite'), patch.dict(a.os.environ,{'OPENAI_API_KEY':'test'}):
            code=a.app.test_cli_runner().invoke(args=['codes','1']).output.strip()
            client=a.app.test_client(); h={'X-Event-Code':code}
            self.assertEqual(client.get('/').status_code,200)
            self.assertEqual(client.get('/api/quota').status_code,401)
            self.assertEqual(client.post('/api/scene',json={'text':'인천에서 항공 프로젝트를 하고 싶어요'}).json['scene'],1)
            self.assertEqual(client.post('/api/generate',headers=h,json={'scene':1,'share':True,'prompt':'override'}).status_code,400)
            with patch.object(a.requests,'post',side_effect=a.requests.Timeout):
                self.assertEqual(client.post('/api/generate',headers=h,json={'scene':1,'share':True}).status_code,503)
            self.assertEqual(client.get('/api/quota',headers=h).json['left'],3)
            provider=Mock(); provider.json.return_value={'data':[{'b64_json':base64.b64encode(b'\x89PNG\r\n\x1a\n').decode()}]}
            with patch.object(a.requests,'post',return_value=provider):
                for _ in range(3):
                    resp=client.post('/api/generate',headers=h,json={'scene':1,'share':True}); self.assertEqual(resp.status_code,200)
                ident=resp.json['id']; fresh=a.app.test_client()
                self.assertEqual(fresh.post('/api/generate',headers=h,json={'scene':1,'share':True}).status_code,429)
                self.assertEqual(fresh.get('/api/image/'+ident).status_code,401)
                self.assertEqual(client.get('/api/image/'+ident,headers=h).status_code,200)
                self.assertEqual(fresh.get('/api/gallery').json,[])
                self.assertEqual(a.app.test_cli_runner().invoke(args=['decide',ident,'public']).exit_code,0)
                self.assertEqual(fresh.get('/api/gallery').json[0]['id'],ident)
                self.assertEqual(fresh.get('/api/image/'+ident).status_code,200)
                self.assertEqual(client.post('/api/notes',headers=h,json={'text':'미래 강의에 접근성 지원이 필요합니다.','share':True}).status_code,200)
            self.assertEqual(client.get('/api/gallery?kind=note').json,[])
            fake=Mock(content='<a href="/ko/ctl_news/news/view/123">새 공지</a>'.encode());
            with patch.object(a,'cache',(0,[])),patch.object(a.requests,'get',return_value=fake):
                self.assertEqual(client.get('/api/notices').json['items'][0]['title'],'새 공지')
