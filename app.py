import os,re,time,sqlite3,secrets,unicodedata
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin,urlparse
import click,requests
from bs4 import BeautifulSoup
from flask import Flask,request,jsonify,abort,g,send_file
app=Flask(__name__,static_folder=None);app.config['MAX_CONTENT_LENGTH']=12000
ROOT=Path(__file__).resolve().parent
DB=os.getenv('CTL_DB','/data/ctl.sqlite');HOME='https://ctlt.inha.ac.kr/ko/'
CATS=('프로그램 제안','미래 제안','미래 상상','교육 환경','기타')
BLOCK=('씨발','시발','개새끼','병신','좆','ㅅㅂ','ㅂㅅ','씨바','꺼져','죽어버려','fuck','bitch')
@contextmanager
def db():
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=15);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON')
    try:
        c.executescript('''CREATE TABLE IF NOT EXISTS proposals(id INTEGER PRIMARY KEY, nick TEXT,title TEXT,body TEXT,category TEXT,state TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS choices(id INTEGER PRIMARY KEY,post INTEGER REFERENCES proposals(id),label TEXT);
        CREATE TABLE IF NOT EXISTS likes(post INTEGER REFERENCES proposals(id),visitor TEXT,PRIMARY KEY(post,visitor));
        CREATE TABLE IF NOT EXISTS votes(post INTEGER REFERENCES proposals(id),visitor TEXT,choice INTEGER REFERENCES choices(id),PRIMARY KEY(post,visitor));
        CREATE TABLE IF NOT EXISTS replies(id INTEGER PRIMARY KEY,post INTEGER REFERENCES proposals(id),parent INTEGER REFERENCES replies(id),nick TEXT,body TEXT,state TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS action_limit(visitor TEXT,action TEXT,bucket INTEGER,n INTEGER,PRIMARY KEY(visitor,action,bucket));''')
        with c: yield c
    finally:c.close()
@app.before_request
def identity():
    v=request.cookies.get('ctl_board','')
    g.fresh=not re.fullmatch('[a-f0-9]{48}',v);g.visitor=secrets.token_hex(24) if g.fresh else v
@app.after_request
def headers(r):
    if g.get('fresh'):r.set_cookie('ctl_board',g.visitor,max_age=86400*90,httponly=True,samesite='Lax',secure=os.getenv('CTL_SECURE_COOKIE','1')!='0')
    r.headers['Content-Security-Policy']="default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    r.headers['X-Content-Type-Options']='nosniff';r.headers['Referrer-Policy']='no-referrer'
    if request.path.startswith('/api/'):r.headers['Cache-Control']='no-store'
    return r
@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(413)
@app.errorhandler(415)
@app.errorhandler(429)
def errors(e):return jsonify(error={404:'공개된 글을 찾을 수 없습니다.',429:'요청이 많습니다. 잠시 후 다시 시도해 주세요.'}.get(e.code,e.description if e.code==400 else '입력 내용을 확인해 주세요.')),e.code

def clean(v,minimum,maximum,field):
    if not isinstance(v,str) or not minimum<=len(v.strip())<=maximum:abort(400,f'{field}: {minimum}~{maximum}자로 입력해 주세요.')
    v=v.strip();flat=''.join(x for x in unicodedata.normalize('NFKC',v).casefold() if x.isalnum())
    if any(''.join(x for x in unicodedata.normalize('NFKC',b) if x.isalnum()) in flat for b in BLOCK):abort(400,f'{field}에 게시할 수 없는 표현이 있습니다.')
    if re.search(r'https?://|www\.|[\w.+-]+@[\w.-]+\.[a-z]{2,}|01[016789][\s.-]?\d{3,4}[\s.-]?\d{4}',v,re.I):abort(400,f'{field}에 링크나 연락처를 넣을 수 없습니다.')
    return v

def data():
    x=request.get_json()
    if not isinstance(x,dict):abort(400,'입력 형식을 확인해 주세요.')
    return x

def limit(c,action,maximum):
    bucket=int(time.time()//3600)
    row=c.execute('INSERT INTO action_limit VALUES (?,?,?,1) ON CONFLICT(visitor,action,bucket) DO UPDATE SET n=n+1 RETURNING n',(g.visitor,action,bucket)).fetchone()
    if row[0]>maximum:abort(429)

def state():return 'public' if os.getenv('CTL_AUTO_PUBLISH')=='1' else 'pending'
def public(c,i):
    if not c.execute("SELECT 1 FROM proposals WHERE id=? AND state='public'",(i,)).fetchone():abort(404)
@app.get('/')
def index():return send_file(ROOT/'site/index.html')
@app.get('/brand/inha-logo.png')
def brand_logo():
    logo=ROOT/'site/inha-logo.png'
    if not logo.is_file():abort(404)
    return send_file(logo,mimetype='image/png')
@app.post('/api/posts')
def create():
    d=data();nick=clean(d.get('nick'),2,24,'닉네임');title=clean(d.get('title'),4,90,'제목');body=clean(d.get('body'),10,1600,'본문');cat=d.get('category')
    if cat not in CATS or d.get('consent') is not True:abort(400,'분야와 공개 동의를 확인해 주세요.')
    options=d.get('choices',[])
    if not isinstance(options,list) or len(options) not in (0,2,3,4):abort(400,'투표 선택지는 2~4개가 필요합니다.')
    options=[clean(x,1,55,'투표 선택지') for x in options]
    if len({unicodedata.normalize('NFKC',x).casefold() for x in options})!=len(options):abort(400,'서로 다른 선택지를 입력해 주세요.')
    status=state()
    with db() as c:
        limit(c,'post',8);i=c.execute('INSERT INTO proposals(nick,title,body,category,state) VALUES (?,?,?,?,?)',(nick,title,body,cat,status)).lastrowid
        c.executemany('INSERT INTO choices(post,label) VALUES (?,?)',[(i,x) for x in options])
    return jsonify(id=i,state=status),201
@app.get('/api/posts')
def listing():
    category=request.args.get('category','');order=request.args.get('sort','new');page=max(1,min(request.args.get('page',1,type=int) or 1,500))
    with db() as c:
        rs=c.execute('''SELECT p.*,(SELECT count(*) FROM likes WHERE post=p.id) AS likes,(SELECT count(*) FROM replies WHERE post=p.id AND state='public') AS replies FROM proposals p WHERE p.state='public' AND (?='' OR p.category=?) ORDER BY CASE WHEN ?='popular' THEN likes END DESC,p.id DESC LIMIT 13 OFFSET ?''',(category,category,order,(page-1)*12)).fetchall()
    return jsonify(items=[dict(r) for r in rs[:12]],more=len(rs)>12)
@app.get('/api/posts/<int:i>')
def detail(i):
    with db() as c:
        public(c,i);p=dict(c.execute('SELECT * FROM proposals WHERE id=?',(i,)).fetchone())
        p['likes']=c.execute('SELECT count(*) FROM likes WHERE post=?',(i,)).fetchone()[0];p['liked']=bool(c.execute('SELECT 1 FROM likes WHERE post=? AND visitor=?',(i,g.visitor)).fetchone())
        r=c.execute('SELECT choice FROM votes WHERE post=? AND visitor=?',(i,g.visitor)).fetchone();p['voted']=r[0] if r else None
        p['choices']=[dict(x) for x in c.execute('SELECT id,label,(SELECT count(*) FROM votes WHERE choice=choices.id) n FROM choices WHERE post=? ORDER BY id',(i,))]
        p['comments']=[dict(x) for x in c.execute("SELECT r.* FROM replies r WHERE r.post=? AND r.state='public' AND (r.parent IS NULL OR EXISTS(SELECT 1 FROM replies parent WHERE parent.id=r.parent AND parent.state='public')) ORDER BY r.id LIMIT 500",(i,))]
    return jsonify(p)
@app.post('/api/posts/<int:i>/like')
def like(i):
    d=data();active=d.get('active')
    if type(active) is not bool:abort(400,'공감 상태를 확인해 주세요.')
    with db() as c:
        public(c,i);limit(c,'like',120)
        if active:c.execute('INSERT OR IGNORE INTO likes VALUES (?,?)',(i,g.visitor))
        else:c.execute('DELETE FROM likes WHERE post=? AND visitor=?',(i,g.visitor))
    return jsonify(ok=True)
@app.post('/api/posts/<int:i>/vote')
def vote(i):
    ch=data().get('choice')
    if type(ch) is not int:abort(400,'선택지를 골라 주세요.')
    with db() as c:
        public(c,i);limit(c,'vote',40)
        if not c.execute('SELECT 1 FROM choices WHERE id=? AND post=?',(ch,i)).fetchone():abort(400,'해당 글의 선택지가 아닙니다.')
        c.execute('INSERT INTO votes VALUES (?,?,?) ON CONFLICT(post,visitor) DO UPDATE SET choice=excluded.choice',(i,g.visitor,ch))
    return jsonify(ok=True)
@app.post('/api/posts/<int:i>/comments')
def comment(i):
    d=data();nick=clean(d.get('nick'),2,24,'닉네임');body=clean(d.get('body'),2,600,'댓글');p=d.get('parent');status=state()
    with db() as c:
        public(c,i);limit(c,'reply',20)
        if p is not None and (type(p) is not int or not c.execute("SELECT 1 FROM replies WHERE id=? AND post=? AND state='public' AND parent IS NULL",(p,i)).fetchone()):abort(400,'대댓글을 달 댓글을 확인해 주세요.')
        c.execute('INSERT INTO replies(post,parent,nick,body,state) VALUES (?,?,?,?,?)',(i,p,nick,body,status))
    return jsonify(state=status),201

FAQ=[('센터 CTL 역사 설립 교수 학습 역할','인하대 CTL은 교수법·학습법 연구와 대학 현장 지원을 통해 학생의 학습과 교수자의 수업 개선을 돕습니다.','센터 설립 목적','https://ctlt.inha.ac.kr/ko/ctl_introduction'),('튜터링 튜터 튜티 글로벌 동동 스터디 멘토링 학습법 워크숍 장학금 학습지원','공식 학습지원 안내에서 인하 튜터링, 학습공동체, 멘토링, 학습법 워크숍 등 프로그램별 대상과 참여 방법을 확인할 수 있습니다.','공식 학습지원 프로그램 소개','https://ctlt.inha.ac.kr/ko/ctl_news/news/view/10580'),('교수법 교수지원 수업설계 워크숍 교수역량 교육개선','센터 홈페이지에서 교수역량진단과 교수학습지원 프로그램 공지를 확인할 수 있습니다.','인하대 CTL 공식 홈페이지',HOME)]
@app.post('/api/ask')
def ask():
    q=data().get('question');q=q.strip() if isinstance(q,str) else ''
    if not 2<=len(q)<=160:abort(400,'질문을 2~160자로 입력해 주세요.')
    q=q.casefold();generic={'센터','교수','학습','역할','워크숍','장학금','CTL'.lower()};specific=set(re.findall(r'[가-힣a-z0-9]{2,}',q))-{'신청','일정','알려줘','프로그램','있나요','어떻게','공지','최신','언제','모집','무엇','뭐예요'}
    try: current=notices().get_json()['items'] if specific or any(w in q for w in ('공지','최신','모집')) else []
    except (RuntimeError,ValueError):current=[]
    matches=[{**x,'score':sum(len(w) for w in specific if w in x['title'].casefold())} for x in current]
    matches=sorted((x for x in matches if x['score']),key=lambda x:-x['score'])[:3]
    if not matches and not specific and any(w in q for w in ('공지','최신','모집')):matches=current[:3]
    ranked=sorted(((sum(1 if t in generic else len(t) for t in tags.casefold().split() if t in q), answer,title,url) for tags,answer,title,url in FAQ),reverse=True)
    score,answer,title,url=ranked[0];links=([{'title':title,'url':url}] if score else [])+[{k:x[k] for k in ('title','url')} for x in matches]
    if any(w in q for w in ('신청','언제','기간','자격','마감','금액','연락처')):answer='현재 일정·신청 조건을 이 답변에서 확정할 수 없습니다. 아래 공식 원문에서 확인해 주세요.'
    elif not score:answer='질문과 관련된 공식 공지입니다.' if matches else '확인된 공식 자료에서 답을 찾지 못했습니다. 프로그램 이름을 넣어 다시 물어보거나 공식 사이트에서 확인해 주세요.'
    return jsonify(answer=answer,links=links or [{'title':'공식 CTL 홈페이지','url':HOME}])
@app.cli.command('moderate')
@click.argument('kind',type=click.Choice(['post','comment']))
@click.argument('ident',type=int)
@click.argument('decision',type=click.Choice(['public','hidden']))
def moderate(kind,ident,decision):
    table={'post':'proposals','comment':'replies'}[kind]
    with db() as c:
        if not c.execute(f'UPDATE {table} SET state=? WHERE id=?',(decision,ident)).rowcount:raise click.ClickException('ID not found')
@app.cli.command('queue')
def queue():
    with db() as c:
        for kind,table in [('post','proposals'),('comment','replies')]:
            for r in c.execute(f"SELECT id,nick,body FROM {table} WHERE state='pending'"):click.echo(f"{kind} #{r['id']} {r['nick']!r}: {r['body']!r}")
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
