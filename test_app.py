import os,tempfile,unittest
from unittest.mock import patch,Mock
import app as a
class Board(unittest.TestCase):
 def test_workflow(self):
  with tempfile.TemporaryDirectory() as d,patch.object(a,'DB',d+'/db.sqlite'),patch.dict(os.environ,{'CTL_AUTO_PUBLISH':'0','CTL_SECURE_COOKIE':'0'}):
   c=a.app.test_client();c.get('/').close();post=dict(nick='미래학생',title='인천 연결형 CTL 프로그램',body='동료들과 지역의 교육 문제를 함께 탐구하고 싶어요.',category='프로그램 제안',consent=True,choices=['소규모 팀','학과 연합'])
   self.assertEqual(c.post('/api/posts',json={**post,'nick':'씨.발'}).status_code,400)
   r=c.post('/api/posts',json=post);self.assertEqual(r.status_code,201);i=r.json['id'];u=f'/api/posts/{i}'
   self.assertEqual(c.get(u).status_code,404);cli=a.app.test_cli_runner();self.assertEqual(cli.invoke(args=['moderate','post',str(i),'public']).exit_code,0)
   self.assertEqual(c.get('/api/posts?sort=popular').json['items'][0]['id'],i)
   for _ in range(2):self.assertEqual(c.post(u+'/like',json={'active':True}).status_code,200)
   p=c.get(u).json;self.assertEqual(p['likes'],1);x,y=[r['id'] for r in p['choices']]
   for choice in [x,x,y]:self.assertEqual(c.post(u+'/vote',json={'choice':choice}).status_code,200)
   self.assertEqual([r['n'] for r in c.get(u).json['choices']],[0,1]);self.assertEqual(c.post(u+'/vote',json={'choice':999}).status_code,400)
   with patch.dict(os.environ,{'CTL_AUTO_PUBLISH':'1'}):
    self.assertEqual(c.post(u+'/comments',json={'nick':'참가자','body':'좋은 제안입니다.'}).status_code,201)
    parent=c.get(u).json['comments'][0]['id'];self.assertEqual(c.post(u+'/comments',json={'nick':'참가자','body':'저도 동의합니다.','parent':parent}).status_code,201)
   self.assertEqual(c.get(u).json['comments'][1]['parent'],parent)
   response=Mock(content='<a href="/ko/ctl_news/news/view/1">인하 튜터링 공지</a>'.encode())
   with patch.object(a,'cache',(0,[])),patch.object(a.requests,'get',return_value=response):
    self.assertEqual(c.get('/api/notices').json['items'][0]['title'],'인하 튜터링 공지');self.assertTrue(c.post('/api/ask',json={'question':'인하 튜터링 신청'}).json['links'])
