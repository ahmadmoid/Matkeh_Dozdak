from __future__ import annotations
import os, json, uuid, hmac, hashlib, time, sqlite3, urllib.parse, logging
from pathlib import Path
from typing import Optional
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from app.game import Game

BASE = Path(__file__).resolve().parent.parent
DB = Path(os.getenv('DATABASE_PATH', str(BASE / 'matake.db')))
BOT_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN', '')
BOT_USERNAME = os.getenv('TELEGRAM_BOT_USERNAME', '')
WEBAPP_URL = os.getenv('WEBAPP_URL', '')
DEV_MODE = os.getenv('DEV_MODE', 'false').lower() == 'true'
app = FastAPI(title='Matake Dozdak Herati', version='1.1.0')
logger = logging.getLogger('matake.telegram')
app.mount('/static', StaticFiles(directory=str(BASE / 'static')), name='static')


def db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA synchronous=FULL')
    c.execute('PRAGMA busy_timeout=30000')
    c.execute('CREATE TABLE IF NOT EXISTS games (id TEXT PRIMARY KEY, state TEXT NOT NULL, updated REAL NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS rooms (code TEXT PRIMARY KEY, game_id TEXT NOT NULL, host_id INTEGER, seats TEXT NOT NULL, created REAL NOT NULL)')
    c.commit()
    return c


def cleanup_finished_records():
    # Completed matches are not kept as history. Active games and waiting rooms survive restarts.
    with db() as c:
        rows = c.execute('SELECT id,state FROM games').fetchall()
        for row in rows:
            try:
                finished = json.loads(row['state']).get('phase') == 'finished'
            except (ValueError, TypeError):
                finished = True
            if finished:
                updated = c.execute('SELECT updated FROM games WHERE id=?', (row['id'],)).fetchone()
                if updated and time.time() - float(updated['updated']) > 300:
                    c.execute('DELETE FROM games WHERE id=?', (row['id'],))
                    c.execute('DELETE FROM rooms WHERE game_id=?', (row['id'],))
        c.execute('DELETE FROM rooms WHERE game_id NOT IN (SELECT id FROM games)')


def save_game(g: Game):
    with db() as c:
        c.execute('INSERT OR REPLACE INTO games VALUES(?,?,?)',
                  (g.id, json.dumps(g.to_dict(), ensure_ascii=False), time.time()))


def load_game(gid: str) -> Optional[Game]:
    with db() as c:
        row = c.execute('SELECT state FROM games WHERE id=?', (gid,)).fetchone()
    return Game.from_dict(json.loads(row['state'])) if row else None


def save_room(code: str, gid: str, host: int, seats: list):
    with db() as c:
        c.execute('INSERT OR REPLACE INTO rooms VALUES(?,?,?,?,?)',
                  (code, gid, host, json.dumps(seats, ensure_ascii=False), time.time()))


def get_room(code: str):
    with db() as c:
        row = c.execute('SELECT * FROM rooms WHERE code=?', (code.upper(),)).fetchone()
    return dict(row) if row else None


def validate_init_data(init_data: str):
    if DEV_MODE and not init_data:
        return {'id': 999000001, 'first_name': 'مهمان', 'username': 'guest'}
    if not BOT_TOKEN:
        raise HTTPException(503, 'ربات هنوز پیکربندی نشده است.')
    try:
        q = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        received = q.pop('hash')
        data = '\n'.join(f'{k}={v}' for k, v in sorted(q.items()))
        secret = hmac.new(b'WebAppData', BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, data.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, received):
            raise ValueError()
        if time.time() - int(q.get('auth_date', '0')) > 86400:
            raise ValueError()
        return json.loads(q['user'])
    except Exception:
        raise HTTPException(401, 'اعتبار ورود تلگرام تأیید نشد؛ ربات را دوباره باز کن.')


async def telegram(method: str, payload: dict):
    if not BOT_TOKEN:
        return None
    async with httpx.AsyncClient(timeout=12) as client:
        response = await client.post(f'https://api.telegram.org/bot{BOT_TOKEN}/{method}', json=payload)
        if response.status_code >= 400:
            logger.error('Telegram %s failed: %s', method, response.text[:500])
            raise HTTPException(502, 'ارتباط با تلگرام ناموفق بود.')
        return response.json()


class Auth(BaseModel):
    init_data: str = ''


class CreateGame(Auth):
    player_name: str = Field(default='بازیکن', max_length=24)
    mode: str = 'bots'


class JoinGame(Auth):
    code: str


class PairRequest(Auth):
    game_id: str
    card_a: str
    card_b: str


class DrawRequest(Auth):
    game_id: str
    card_index: int


class GameRequest(Auth):
    game_id: str


@app.on_event('startup')
async def startup():
    db()
    cleanup_finished_records()
    if not BOT_TOKEN:
        logger.error('Telegram webhook not registered: TELEGRAM_BOT_TOKEN is missing.')
        return
    if not WEBAPP_URL:
        logger.error('Telegram webhook not registered: WEBAPP_URL is missing.')
        return
    webhook_url = WEBAPP_URL.rstrip('/') + '/api/telegram/webhook'
    try:
        global BOT_USERNAME
        if not BOT_USERNAME:
            me_result = await telegram('getMe', {})
            if me_result and me_result.get('ok'):
                BOT_USERNAME = me_result.get('result', {}).get('username', '')
                logger.info('Resolved Telegram bot username: %s', BOT_USERNAME)
        result = await telegram('setWebhook', {'url': webhook_url})
        if result and result.get('ok'):
            logger.info('Telegram webhook registered successfully: %s', webhook_url)
        else:
            logger.error('Telegram webhook registration failed: %s', result)
    except Exception:
        logger.exception('Telegram webhook registration request failed.')


@app.get('/', response_class=HTMLResponse)
def home():
    return (BASE / 'static' / 'index.html').read_text(encoding='utf-8')


@app.get('/health')
def health():
    return {'status': 'ok', 'app': 'matake-dozdak', 'version': '1.1.0'}


@app.get('/api/config')
def config():
    return {'telegram': bool(BOT_TOKEN), 'bot_username': BOT_USERNAME, 'webapp_url': WEBAPP_URL, 'dev_mode': DEV_MODE,
            'creator_id': 8545093827, 'creator_username': 'Lanat_Ba_To_Lanati',
            'creator_url': 'https://t.me/Lanat_Ba_To_Lanati'}


@app.post('/api/auth')
def auth(req: Auth):
    u = validate_init_data(req.init_data)
    return {'user': {'id': u['id'], 'name': (u.get('first_name', '') + ' ' + u.get('last_name', '')).strip() or u.get('username', 'بازیکن'), 'username': u.get('username'), 'photo_url': u.get('photo_url')}}


@app.post('/api/games')
def create_game(req: CreateGame):
    u = validate_init_data(req.init_data)
    uid = int(u['id'])
    name = (req.player_name.strip() or u.get('first_name') or 'بازیکن')[:24]
    if req.mode not in ('friends', 'bots'):
        raise HTTPException(400, 'حالت بازی نامعتبر است.')
    gid = uuid.uuid4().hex[:10]
    code = uuid.uuid4().hex[:8].upper()
    host_id = f'tg{uid}'
    if req.mode == 'bots':
        seats = [(host_id, name, False, uid, u.get('username'), u.get('photo_url'))] + [(f'bot{i}', n, True, None) for i, n in enumerate(['ربات نابغه', 'ربات استاد', 'ربات حرفه‌ای'], 1)]
        game = Game.new(gid, seats, uid)
        save_game(game)
    else:
        seats = [{'id': host_id, 'name': name, 'telegram_id': uid, 'is_bot': False, 'username': u.get('username'), 'photo_url': u.get('photo_url')}]
        # Waiting room state is persisted. Hands are dealt again once the host starts with friends/bots.
        placeholders = [(host_id, name, False, uid, u.get('username'), u.get('photo_url')), ('waiting1', 'جای خالی', False), ('waiting2', 'جای خالی', False), ('waiting3', 'جای خالی', False)]
        game = Game.new(gid, placeholders, uid)
        save_game(game)
        save_room(code, gid, uid, seats)
    invite = f'https://t.me/{BOT_USERNAME}?start={code}' if BOT_USERNAME else None
    return {'game': game.public_state(host_id), 'you': host_id, 'code': code,
            'invite_url': invite, 'waiting': req.mode == 'friends', 'game_id': gid}


@app.post('/api/join')
def join(req: JoinGame):
    u = validate_init_data(req.init_data)
    uid = int(u['id'])
    room = get_room(req.code)
    if not room:
        raise HTTPException(404, 'این دعوت پیدا نشد؛ ممکن است بازی قبلاً تمام شده باشد.')
    seats = json.loads(room['seats'])
    gid = room['game_id']
    game = load_game(gid)
    if not game:
        raise HTTPException(410, 'این بازی قبلاً تمام شده است.')
    existing = next((s for s in seats if int(s.get('telegram_id') or 0) == uid), None)
    if existing:
        pid = game.reclaim(uid) or existing['id']
        game.mark_seen(pid)
        save_game(game)
        return {'game': game.public_state(pid), 'you': pid, 'code': req.code, 'waiting': len(seats) < 4, 'game_id': gid}
    if len(seats) >= 4:
        raise HTTPException(409, 'ظرفیت میز تکمیل است.')
    name = (u.get('first_name', '') + ' ' + u.get('last_name', '')).strip() or 'بازیکن'
    newseat = {'id': f'tg{uid}', 'name': name[:24], 'telegram_id': uid, 'is_bot': False, 'username': u.get('username'), 'photo_url': u.get('photo_url')}
    seats.append(newseat)
    save_room(req.code, gid, room['host_id'], seats)
    # Rebuild the deck only when all four places have been assigned.
    if len(seats) < 4:
        return {'waiting': True, 'code': req.code, 'players': [s['name'] for s in seats], 'you': newseat['id'], 'game_id': gid}
    roster = [(s['id'], s['name'], False, s['telegram_id'], s.get('username'), s.get('photo_url')) for s in seats]
    game = Game.new(gid, roster, room['host_id'])
    save_game(game)
    return {'game': game.public_state(newseat['id']), 'you': newseat['id'], 'code': req.code, 'waiting': False, 'game_id': gid}


@app.get('/api/rooms/{code}')
def room_status(code: str, init_data: str):
    u = validate_init_data(init_data)
    room = get_room(code)
    if not room:
        raise HTTPException(404, 'دعوت پیدا نشد یا بازی تمام شده است.')
    seats = json.loads(room['seats'])
    game = load_game(room['game_id'])
    if not game:
        raise HTTPException(410, 'این بازی قبلاً تمام شده است.')
    return {'code': code.upper(), 'players': [s['name'] for s in seats], 'count': len(seats),
            'ready': len(seats) == 4, 'game_id': room['game_id'], 'you': f"tg{u['id']}"}


@app.post('/api/rooms/{code}/fill-bots')
def fill_room_bots(code: str, req: Auth):
    u = validate_init_data(req.init_data)
    room = get_room(code)
    if not room:
        raise HTTPException(404, 'اتاق پیدا نشد.')
    if int(room['host_id'] or 0) != int(u['id']):
        raise HTTPException(403, 'فقط سازنده اتاق می‌تواند جای خالی را با ربات پر کند.')
    seats = json.loads(room['seats'])
    if len(seats) < 2:
        raise HTTPException(400, 'برای شروع با ربات‌ها حداقل دو بازیکن واقعی لازم است.')
    while len(seats) < 4:
        n = len(seats)
        seats.append({'id': f'bot{n}', 'name': ['ربات نابغه', 'ربات استاد', 'ربات حرفه‌ای'][n-1], 'telegram_id': None, 'is_bot': True})
    roster = [(s['id'], s['name'], s['is_bot'], s.get('telegram_id'), s.get('username'), s.get('photo_url')) for s in seats]
    game = Game.new(room['game_id'], roster, room['host_id'])
    save_game(game)
    save_room(code, room['game_id'], room['host_id'], seats)
    return game.public_state(f"tg{u['id']}")


@app.get('/api/games/{gid}')
def state(gid: str, init_data: str, player_id: Optional[str] = None):
    u = validate_init_data(init_data)
    pid = player_id or f"tg{u['id']}"
    game = load_game(gid)
    if not game:
        raise HTTPException(404, 'بازی پیدا نشد یا قبلاً تمام شده است.')
    try:
        game.player(pid)
    except ValueError:
        raise HTTPException(403, 'تو عضو این میز نیستی.')
    game.mark_seen(pid)
    # Advance at most one bot turn per request; the engine enforces a visible pause.
    game.bot_turn()
    save_game(game)
    return game.public_state(pid)


@app.post('/api/pair')
def pair(req: PairRequest):
    u = validate_init_data(req.init_data)
    pid = f"tg{u['id']}"
    game = load_game(req.game_id)
    if not game:
        raise HTTPException(404, 'بازی پیدا نشد.')
    try:
        game.remove_pair(pid, req.card_a, req.card_b)
    except ValueError as e:
        raise HTTPException(400, str(e))
    save_game(game)
    return game.public_state(pid)


@app.post('/api/start')
def start(req: GameRequest):
    u = validate_init_data(req.init_data)
    game = load_game(req.game_id)
    if not game:
        raise HTTPException(404, 'بازی پیدا نشد.')
    pid = f"tg{u['id']}"
    try:
        player = game.player(pid)
    except ValueError:
        raise HTTPException(403, 'تو عضو این میز نیستی.')
    if game.phase == 'pairing':
        player.ready = True
        if all(p.ready or p.is_bot or p.eliminated for p in game.players):
            game.finish_pairing()
    save_game(game)
    return game.public_state(pid)


@app.post('/api/draw')
def draw(req: DrawRequest):
    u = validate_init_data(req.init_data)
    pid = f"tg{u['id']}"
    game = load_game(req.game_id)
    if not game:
        raise HTTPException(404, 'بازی پیدا نشد.')
    try:
        result = game.draw_from_left(pid, req.card_index)
    except ValueError as e:
        raise HTTPException(400, str(e))
    save_game(game)
    return {'result': result, 'game': game.public_state(pid)}


@app.post('/api/end-turn')
def end_turn(req: GameRequest):
    u = validate_init_data(req.init_data)
    pid = f"tg{u['id']}"
    game = load_game(req.game_id)
    if not game:
        raise HTTPException(404, 'بازی پیدا نشد.')
    try:
        game.finish_turn(pid)
    except ValueError as e:
        raise HTTPException(400, str(e))
    save_game(game)
    return game.public_state(pid)


@app.post('/api/replace-bot')
def replace_bot(req: GameRequest, target_id: str):
    u = validate_init_data(req.init_data)
    game = load_game(req.game_id)
    if not game:
        raise HTTPException(404, 'بازی پیدا نشد.')
    try:
        game.player(f"tg{u['id']}")
        game.replace_with_bot(target_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    save_game(game)
    return game.public_state(f"tg{u['id']}")


@app.post('/api/leave')
def leave(req: GameRequest):
    u = validate_init_data(req.init_data)
    game = load_game(req.game_id)
    if not game:
        return {'ok': True}
    pid = f"tg{u['id']}"
    try:
        p = game.player(pid)
        p.online = False
        p.last_seen = 0
    except ValueError:
        return {'ok': True}
    save_game(game)
    return {'ok': True}


@app.post('/api/telegram/webhook')
async def webhook(request: Request):
    update = await request.json()
    msg = update.get('message') or update.get('edited_message')
    if not msg:
        return {'ok': True}
    chat = msg['chat']['id']
    text = msg.get('text', '')
    if text.startswith('/start'):
        payload = text.split(' ', 1)[1] if ' ' in text else ''
        url = WEBAPP_URL
        if payload and url:
            url += ('?startapp=' + urllib.parse.quote(payload))
        buttons = {'inline_keyboard': [[{'text': '🎴 ورود به ماتکه دزدک', 'web_app': {'url': url}}]]} if url else None
        await telegram('sendMessage', {'chat_id': chat,
            'text': 'به بازی ماتکه دزدک هراتی خوش آمدی!\nچهار بازیکن، سه ماتکه و یک دزد.',
            'reply_markup': buttons} if buttons else {'chat_id': chat, 'text': 'آدرس Mini App هنوز تنظیم نشده است.'})
    elif text.startswith('/help'):
        await telegram('sendMessage', {'chat_id': chat, 'text': 'برای بازی، دکمه ورود به Mini App را بزن. می‌توانی با دوستان یا ربات‌ها بازی کنی.'})
    return {'ok': True}


@app.post('/api/telegram/set-webhook')
async def set_webhook(request: Request):
    secret = os.getenv('WEBHOOK_SETUP_SECRET', '')
    if not secret or request.headers.get('x-setup-secret') != secret:
        raise HTTPException(403, 'Forbidden')
    base = str(request.base_url).rstrip('/')
    return await telegram('setWebhook', {'url': base + '/api/telegram/webhook'})
