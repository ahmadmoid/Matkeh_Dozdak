from __future__ import annotations
import os, json, uuid, hmac, hashlib, time, sqlite3, urllib.parse, logging
from pathlib import Path
from typing import Optional
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from app.game import Game, Player

BASE=Path(__file__).resolve().parent.parent
DB=Path(os.getenv('DATABASE_PATH', str(BASE/'matake.db')))
BOT_TOKEN=os.getenv('TELEGRAM_BOT_TOKEN','')
BOT_USERNAME=os.getenv('TELEGRAM_BOT_USERNAME','')
WEBAPP_URL=os.getenv('WEBAPP_URL','')
DEV_MODE=os.getenv('DEV_MODE','false').lower()=='true'
app=FastAPI(title='Matake Dozdak Herati',version='1.0.0')
logger = logging.getLogger('matake.telegram')
app.mount('/static',StaticFiles(directory=str(BASE/'static')),name='static')

def db():
    # Render Persistent Disk is mounted at /var/data. Ensure the directory exists
    # before SQLite opens the file; WAL improves recovery after an unexpected restart.
    DB.parent.mkdir(parents=True, exist_ok=True)
    c=sqlite3.connect(DB, timeout=30)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA synchronous=FULL')
    c.execute('PRAGMA busy_timeout=30000')
    c.execute('CREATE TABLE IF NOT EXISTS games (id TEXT PRIMARY KEY, state TEXT NOT NULL, updated REAL NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS rooms (code TEXT PRIMARY KEY, game_id TEXT NOT NULL, host_id INTEGER, seats TEXT NOT NULL, created REAL NOT NULL)')
    c.commit();return c

def cleanup_finished_records():
    # Keep only live match state. Completed matches are deliberately not history.
    with db() as c:
        rows=c.execute('SELECT id,state FROM games').fetchall()
        finished=[]
        for row in rows:
            try:
                if json.loads(row['state']).get('phase') == 'finished': finished.append(row['id'])
            except (ValueError, TypeError):
                finished.append(row['id'])
        for gid in finished:
            c.execute('DELETE FROM games WHERE id=?',(gid,))
            c.execute('DELETE FROM rooms WHERE game_id=?',(gid,))
        # Remove orphaned room invitations; these are not player history.
        c.execute('DELETE FROM rooms WHERE game_id NOT IN (SELECT id FROM games)')

def save_game(g):
    with db() as c:
        if g.phase == 'finished':
            c.execute('DELETE FROM games WHERE id=?',(g.id,))
            c.execute('DELETE FROM rooms WHERE game_id=?',(g.id,))
        else:
            c.execute('INSERT OR REPLACE INTO games VALUES(?,?,?)',(g.id,json.dumps(g.to_dict(),ensure_ascii=False),time.time()))
def load_game(gid):
    with db() as c:r=c.execute('SELECT state FROM games WHERE id=?',(gid,)).fetchone()
    return Game.from_dict(json.loads(r['state'])) if r else None

def save_room(code,gid,host,seats):
    with db() as c:c.execute('INSERT OR REPLACE INTO rooms VALUES(?,?,?,?,?)',(code,gid,host,json.dumps(seats,ensure_ascii=False),time.time()))
def get_room(code):
    with db() as c:r=c.execute('SELECT * FROM rooms WHERE code=?',(code.upper(),)).fetchone()
    return dict(r) if r else None

def validate_init_data(init_data:str):
    if DEV_MODE and not init_data:return {'id':999000001,'first_name':'مهمان','username':'guest'}
    if not BOT_TOKEN: raise HTTPException(503,'ربات هنوز پیکربندی نشده است.')
    try:
        q=dict(urllib.parse.parse_qsl(init_data,keep_blank_values=True)); received=q.pop('hash')
        data='\n'.join(f'{k}={v}' for k,v in sorted(q.items()))
        secret=hmac.new(b'WebAppData',BOT_TOKEN.encode(),hashlib.sha256).digest()
        calc=hmac.new(secret,data.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc,received): raise ValueError()
        auth_date=int(q.get('auth_date','0'))
        if time.time()-auth_date>86400: raise ValueError()
        return json.loads(q['user'])
    except Exception: raise HTTPException(401,'اعتبار ورود تلگرام تأیید نشد؛ ربات را دوباره باز کن.')

async def telegram(method,payload):
    if not BOT_TOKEN:return None
    async with httpx.AsyncClient(timeout=12) as client:
        r=await client.post(f'https://api.telegram.org/bot{BOT_TOKEN}/{method}',json=payload)
        if r.status_code>=400: raise HTTPException(502,'ارتباط با تلگرام ناموفق بود.')
        return r.json()

class Auth(BaseModel): init_data:str=''
class CreateGame(Auth): player_name:str=Field(default='بازیکن',max_length=24); mode:str='bots'
class JoinGame(Auth): code:str
class PairRequest(Auth): game_id:str; card_a:str; card_b:str
class DrawRequest(Auth): game_id:str; card_index:int

@app.on_event('startup')
async def startup():
    db()
    cleanup_finished_records()
    # Register Telegram webhook automatically on every service start/redeploy.
    # This is required for Telegram /start and /help messages to reach the app.
    if not BOT_TOKEN:
        logger.error('Telegram webhook not registered: TELEGRAM_BOT_TOKEN is missing.')
        return
    if not WEBAPP_URL:
        logger.error('Telegram webhook not registered: WEBAPP_URL is missing.')
        return
    webhook_url = WEBAPP_URL.rstrip('/') + '/api/telegram/webhook'
    try:
        result = await telegram('setWebhook', {'url': webhook_url})
        if result and result.get('ok'):
            logger.info('Telegram webhook registered successfully: %s', webhook_url)
        else:
            logger.error('Telegram webhook registration failed: %s', result)
    except Exception:
        logger.exception('Telegram webhook registration request failed.')

@app.get('/',response_class=HTMLResponse)
def home(): return (BASE/'static'/'index.html').read_text(encoding='utf-8')
@app.get('/health')
def health(): return {'status':'ok','app':'matake-dozdak','version':'1.0.0'}
@app.get('/api/config')
def config(): return {'telegram':bool(BOT_TOKEN),'bot_username':BOT_USERNAME,'webapp_url':WEBAPP_URL,'dev_mode':DEV_MODE}

@app.post('/api/auth')
def auth(req:Auth):
    u=validate_init_data(req.init_data);return {'user':{'id':u['id'],'name':(u.get('first_name','')+' '+u.get('last_name','')).strip() or u.get('username','بازیکن')}}

@app.post('/api/games')
def create_game(req:CreateGame):
    u=validate_init_data(req.init_data);uid=int(u['id']);name=(req.player_name.strip() or u.get('first_name') or 'بازیکن')[:24]
    if req.mode not in ('friends','bots'):raise HTTPException(400,'حالت بازی نامعتبر است.')
    gid=uuid.uuid4().hex[:10];code=uuid.uuid4().hex[:6].upper();host_id=f'tg{uid}'
    if req.mode=='bots':
        seats=[(host_id,name,False,uid)]+[(f'bot{i}',n,True,None) for i,n in enumerate(['ربات نابغه','ربات استاد','ربات حرفه‌ای'],1)]
        g=Game.new(gid,seats,uid);save_game(g)
    else:
        seats=[{'id':host_id,'name':name,'telegram_id':uid,'is_bot':False}]
        g=Game.new(gid,[(host_id,name,False,uid),('waiting1','جای خالی',False),('waiting2','جای خالی',False),('waiting3','جای خالی',False)],uid)
        # keep hands/deal only after fourth human joins
        save_game(g);save_room(code,gid,uid,seats)
    return {'game':g.public_state(host_id),'you':host_id,'code':code,'invite_url':f'https://t.me/{BOT_USERNAME}?start={code}' if BOT_USERNAME else None,'waiting':req.mode=='friends'}

@app.post('/api/join')
def join(req:JoinGame):
    u=validate_init_data(req.init_data);uid=int(u['id']);room=get_room(req.code)
    if not room:raise HTTPException(404,'اتاق پیدا نشد یا کد دعوت نادرست است.')
    seats=json.loads(room['seats']);gid=room['game_id'];g=load_game(gid)
    if any(int(s['telegram_id'])==uid for s in seats):
        pid=f'tg{uid}';return {'game':g.public_state(pid),'you':pid,'code':req.code,'waiting':len(seats)<4}
    if len(seats)>=4:raise HTTPException(409,'ظرفیت اتاق تکمیل است.')
    name=(u.get('first_name','')+' '+u.get('last_name','')).strip() or 'بازیکن'
    seats.append({'id':f'tg{uid}','name':name[:24],'telegram_id':uid,'is_bot':False})
    if len(seats)<4:
        save_room(req.code,gid,room['host_id'],seats)
        return {'waiting':True,'code':req.code,'players':[s['name'] for s in seats],'you':f'tg{uid}'}
    # deal only once all real participants have joined
    g=Game.new(gid,[(s['id'],s['name'],False,s['telegram_id']) for s in seats],room['host_id'])
    save_game(g);save_room(req.code,gid,room['host_id'],seats)
    return {'game':g.public_state(f'tg{uid}'),'you':f'tg{uid}','code':req.code,'waiting':False}


@app.get('/api/rooms/{code}')
def room_status(code:str,init_data:str):
    u=validate_init_data(init_data);room=get_room(code)
    if not room:raise HTTPException(404,'اتاق پیدا نشد.')
    seats=json.loads(room['seats']);g=load_game(room['game_id'])
    return {'code':code.upper(),'players':[s['name'] for s in seats],'count':len(seats),'ready':len(seats)==4,
            'game_id':room['game_id'],'you':f"tg{u['id']}"}

@app.get('/api/games/{gid}')
def state(gid:str,init_data:str,player_id:Optional[str]=None):
    u=validate_init_data(init_data);pid=player_id or f"tg{u['id']}";g=load_game(gid)
    if not g:raise HTTPException(404,'بازی پیدا نشد.')
    try:g.player(pid)
    except ValueError:raise HTTPException(403,'تو عضو این میز نیستی.')
    # Advance bot turns on server, one by one, without exposing private cards.
    for _ in range(8):
        if not g.bot_turn():break
    save_game(g);return g.public_state(pid)

@app.post('/api/pair')
def pair(req:PairRequest):
    u=validate_init_data(req.init_data);pid=f"tg{u['id']}";g=load_game(req.game_id)
    if not g:raise HTTPException(404,'بازی پیدا نشد.')
    try:g.remove_pair(pid,req.card_a,req.card_b)
    except ValueError as e:raise HTTPException(400,str(e))
    save_game(g);return g.public_state(pid)

@app.post('/api/start')
def start(req:Auth,game_id:str):
    u=validate_init_data(req.init_data);g=load_game(game_id)
    if not g:raise HTTPException(404,'بازی پیدا نشد.')
    try:g.player(f"tg{u['id']}")
    except ValueError:raise HTTPException(403,'تو عضو این میز نیستی.')
    pid=f"tg{u['id']}"
    try: player=g.player(pid)
    except ValueError: raise HTTPException(403,'تو عضو این میز نیستی.')
    if g.phase=='pairing':
        player.ready=True
        if all(p.ready or p.eliminated for p in g.players): g.finish_pairing()
    save_game(g);return g.public_state(pid)

@app.post('/api/draw')
def draw(req:DrawRequest):
    u=validate_init_data(req.init_data);pid=f"tg{u['id']}";g=load_game(req.game_id)
    if not g:raise HTTPException(404,'بازی پیدا نشد.')
    try:result=g.draw_from_left(pid,req.card_index)
    except ValueError as e:raise HTTPException(400,str(e))
    save_game(g);return {'result':result,'game':g.public_state(pid)}

@app.post('/api/telegram/webhook')
async def webhook(request:Request):
    update=await request.json();msg=update.get('message') or update.get('edited_message')
    if not msg:return {'ok':True}
    chat=msg['chat']['id'];text=msg.get('text','')
    if text.startswith('/start'):
        payload=text.split(' ',1)[1] if ' ' in text else ''
        url=WEBAPP_URL
        if payload and url:url+=('?startapp='+payload)
        buttons={'inline_keyboard':[[{'text':'🎴 ورود به ماتکه دزدک','web_app':{'url':url}}]]} if url else None
        await telegram('sendMessage',{'chat_id':chat,'text':'به بازی ماتکه دزدک هراتی خوش آمدی!\nچهار بازیکن، سه ماتکه و یک دزد.','reply_markup':buttons} if buttons else {'chat_id':chat,'text':'برای ورود، آدرس Mini App را در تنظیمات ربات ثبت کنید.'})
    elif text.startswith('/help'):
        await telegram('sendMessage',{'chat_id':chat,'text':'برای بازی، دکمه ورود به Mini App را بزن. می‌توانی با دوستان یا سه ربات هوشمند بازی کنی.'})
    return {'ok':True}

@app.post('/api/telegram/set-webhook')
async def set_webhook(request:Request):
    secret=os.getenv('WEBHOOK_SETUP_SECRET','')
    if not secret or request.headers.get('x-setup-secret')!=secret:raise HTTPException(403,'Forbidden')
    base=str(request.base_url).rstrip('/')
    return await telegram('setWebhook',{'url':base+'/api/telegram/webhook'})
