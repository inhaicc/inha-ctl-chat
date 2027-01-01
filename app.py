import os, re, secrets, sqlite3, hashlib, base64, time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin, urlparse
from flask import Flask, request, jsonify, send_file, abort
import requests
from bs4 import BeautifulSoup
import click

ROOT=Path(__file__).resolve().parent
DB=os.environ.get('CTL_DB','/data/ctl.sqlite')
HOME='https://ctlt.inha.ac.kr/ko/'
app=Flask(__name__,static_folder=None)
app.config['MAX_CONTENT_LENGTH']=8192
SCENES=[('AI·맞춤 학습','AI,맞춤,튜터,멘토','students collaborating with an AI learning tutor in an accessible studio'),('지역·산학 협력','항공,물류,지역,산학,인천,기업','students working on a civic mobility project with local partners in Incheon'),('모두의 배움','장애,접근,포용,글로벌,다문화','an inclusive collaborative classroom with accessible learning spaces'),('미래 수업 실험','가상,실험,융합,프로젝트,수업','interdisciplinary student teams testing educational prototypes in a future campus studio')]
@contextmanager
def db():
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=15)
    c.row_factory=sqlite3.Row
    try:
        c.executescript('''CREATE TABLE IF NOT EXISTS passes(id TEXT PRIMARY KEY, used INT DEFAULT 0, notes INT DEFAULT 0); CREATE TABLE IF NOT EXISTS works(id TEXT PRIMARY KEY, owner TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL, image BLOB, state TEXT NOT NULL);''')
        with c: yield c
    finally: c.close()
def digest(code): return hashlib.sha256(code.encode()).hexdigest()
def owner():
    return digest(request.environ['ctl.visitor'])
@app.before_request
def visitor():
    if request.path not in ('/api/quota','/api/generate','/api/notes') and not request.path.startswith('/api/image/'):
        return
    token=request.cookies.get('ctl_visitor','')
    if not re.fullmatch('[a-f0-9]{48}',token):
        token=secrets.token_hex(24)
        request.environ['ctl.new_visitor']=token
    request.environ['ctl.visitor']=token
    if request.path in ('/api/quota','/api/generate','/api/notes'):
        with db() as c: c.execute('INSERT OR IGNORE INTO passes(id) VALUES (?)',(digest(token),))
def payload():
    if not request.is_json: abort(415)
    data=request.get_json()
    if not isinstance(data,dict): abort(400)
    return data
def text(data, maxlen):
    s=data.get('text')
    if not isinstance(s,str) or not 5<=len(s.strip())<=maxlen: abort(400)
    return s.strip()
@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(404)
@app.errorhandler(413)
@app.errorhandler(415)
@app.errorhandler(429)
@app.errorhandler(503)
def err(e): return jsonify(error={400:'입력 내용을 확인해 주세요.',401:'내 이미지에 접근할 수 없습니다.',429:'이 브라우저의 이용 한도에 도달했습니다.',503:'지금은 이미지 생성이 어렵습니다. 잠시 뒤 다시 시도해 주세요.'}.get(e.code,'요청을 처리할 수 없습니다.')),e.code
@app.after_request
def headers(r):
    if request.environ.get('ctl.new_visitor'):
        r.set_cookie('ctl_visitor',request.environ['ctl.new_visitor'],max_age=86400*30,httponly=True,samesite='Lax',secure=os.environ.get('CTL_SECURE_COOKIE','1')!='0')
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['Referrer-Policy']='no-referrer'
    r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'"
    if request.path.startswith('/api/'): r.headers['Cache-Control']='no-store'
    return r
@app.get('/')
def index(): return send_file(ROOT/'site/index.html')
@app.get('/api/quota')
def quota():
    key=owner()
    with db() as c: used=c.execute('SELECT used FROM passes WHERE id=?',(key,)).fetchone()[0]
    return jsonify(left=3-used)
@app.post('/api/scene')
def scene():
    s=text(payload(),300).lower()
    hits=[sum(word.lower() in s for word in terms.split(',')) for _,terms,_ in SCENES]
    i=max(range(len(hits)),key=hits.__getitem__) if any(hits) else None
    return jsonify(scene=i,reply=(f'“{SCENES[i][0]}” 장면으로 상상해 볼 수 있겠어요. 아래에서 이미지 테마를 확인하거나 바꿔 보세요.' if i is not None else '30년 뒤 CTL은 어떤 곳이 되어 있을까요? 예를 들어 인천 지역과 함께하는 프로젝트, AI 튜터, 모두가 함께 배우는 수업을 적어 보세요. 아래에서 테마를 직접 고를 수도 있어요.'))
@app.post('/api/generate')
def generate():
    key=owner(); d=payload(); i=d.get('scene')
    if type(i) is not int or not 0<=i<len(SCENES) or set(d)!={'scene','share'} or type(d['share']) is not bool: abort(400)
    token=os.environ.get('OPENAI_API_KEY')
    if not token: abort(503)
    with db() as c:
        if not c.execute('UPDATE passes SET used=used+1 WHERE id=? AND used<3',(key,)).rowcount: abort(429)
    ident=secrets.token_hex(16)
    try:
        result=requests.post('https://api.openai.com/v1/images/generations',headers={'Authorization':'Bearer '+token},json={'model':os.environ.get('IMAGE_MODEL','gpt-image-1'),'size':'1024x1024','quality':'low','n':1,'moderation':'auto','prompt':'Create a positive fictional editorial photograph of the future Center for Teaching and Learning (CTL) at Inha University in Incheon, South Korea: '+SCENES[i][2]+'. Adult fictional university students, navy and sky blue accents, no text, no official logo, no identifiable real persons.'},timeout=(8,105))
        result.raise_for_status()
        image=base64.b64decode(result.json()['data'][0]['b64_json'],validate=True)
        if not image.startswith(b'\x89PNG\r\n\x1a\n') or len(image)>12_000_000: raise ValueError('invalid image')
        with db() as c: c.execute('INSERT INTO works VALUES (?,?,?,?,?,?)',(ident,key,'image',SCENES[i][0],image,'pending' if d['share'] else 'private'))
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError, sqlite3.Error):
        app.logger.warning('Image request or persistence failed')
        with db() as c: c.execute('UPDATE passes SET used=used-1 WHERE id=?',(key,))
        abort(503)
    return jsonify(id=ident)
@app.post('/api/notes')
def notes():
    key=owner(); d=payload(); s=text(d,700)
    if type(d.get('share')) is not bool: abort(400)
    with db() as c:
        if not c.execute('UPDATE passes SET notes=notes+1 WHERE id=? AND notes<5',(key,)).rowcount: abort(429)
        c.execute('INSERT INTO works VALUES (?,?,?,?,NULL,?)',(secrets.token_hex(16),key,'note',s,'pending' if d['share'] else 'private'))
    return jsonify(ok=True)
@app.get('/api/gallery')
def gallery():
    kind=request.args.get('kind','image')
    with db() as c: return jsonify([dict(r) for r in c.execute("SELECT id,kind,body FROM works WHERE state='public' AND kind=? ORDER BY rowid DESC LIMIT 48",(kind,))])
@app.get('/api/image/<ident>')
def image(ident):
    with db() as c: r=c.execute("SELECT owner,state,image FROM works WHERE id=? AND kind='image'",(ident,)).fetchone()
    if not r: abort(404)
    if r['state']!='public' and owner()!=r['owner']: abort(404)
    return r['image'],200,{'Content-Type':'image/png'}
cache=(0,[])
@app.get('/api/notices')
def notices():
    global cache
    now=time.time()
    if now-cache[0]<600: return jsonify(items=cache[1],stale=False)
    try:
        r=requests.get(HOME,timeout=(4,7)); r.raise_for_status()
        soup=BeautifulSoup(r.content,'html.parser'); items={}
        for a in soup.select('a[href*="/ctl_news/news/view/"]'):
            p=urlparse(urljoin(HOME,a['href'])); title=' '.join(a.stripped_strings)
            if p.hostname=='ctlt.inha.ac.kr' and p.port in (None,443,80) and title:
                items.setdefault(p.path,{'url':'https://ctlt.inha.ac.kr'+p.path,'title':title[:250]})
        if not items: raise ValueError('No notices found')
        cache=(now,list(items.values())[:12]); return jsonify(items=cache[1],stale=False)
    except (requests.RequestException,ValueError): return jsonify(items=cache[1],stale=True)
@app.cli.command('queue')
def queue():
    with db() as c:
        for r in c.execute("SELECT id,kind,body FROM works WHERE state='pending'"): click.echo(f"{r['id']}\t{r['kind']}\t{r['body']!r}")
@app.cli.command('review')
@click.argument('ident')
@click.argument('file',type=click.Path())
def review(ident,file):
    with db() as c: r=c.execute("SELECT image FROM works WHERE id=? AND state='pending' AND kind='image'",(ident,)).fetchone()
    if not r: raise click.ClickException('No pending image')
    with open(file,'xb') as f: f.write(r['image'])
@app.cli.command('decide')
@click.argument('ident')
@click.argument('decision',type=click.Choice(['public','private']))
def decide(ident,decision):
    with db() as c:
        if not c.execute("UPDATE works SET state=? WHERE id=? AND state IN ('pending','public')",(decision,ident)).rowcount: raise click.ClickException('No pending or public item')
