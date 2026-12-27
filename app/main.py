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
app = FastAPI(title='Matake Dozdak Herati', version='1.2.0')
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
    c.execute("CREATE TABLE IF NOT EXISTS profiles (telegram_id INTEGER PRIMARY KEY, display_name TEXT NOT NULL, avatar_data TEXT NOT NULL DEFAULT '', updated REAL NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS player_sessions (telegram_id INTEGER PRIMARY KEY, game_id TEXT NOT NULL, player_id TEXT NOT NULL, room_code TEXT NOT NULL DEFAULT '', updated REAL NOT NULL)")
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
                c.execute('DELETE FROM games WHERE id=?', (row['id'],))
                c.execute('DELETE FROM rooms WHERE game_id=?', (row['id'],))
        c.execute('DELETE FROM rooms WHERE game_id NOT IN (SELECT id FROM games)')


def save_game(g: Game):
    # Keep a finished result briefly so every player can see the same winner/loser screen.
    # It is not retained as match history.
    with db() as c:
        c.execute('INSERT OR REPLACE INTO games VALUES(?,?,?)',
                  (g.id, json.dumps(g.to_dict(), ensure_ascii=False), time.time()))


def load_game(gid: str) -> Optional[Game]:
    with db() as c:
        row = c.execute('SELECT state,updated FROM games WHERE id=?', (gid,)).fetchone()
        if row and time.time() - row['updated'] > 300:
            try:
                if json.loads(row['state']).get('phase') == 'finished':
                    c.execute('DELETE FROM games WHERE id=?', (gid,))
                    c.execute('DELETE FROM rooms WHERE game_id=?', (gid,))
                    row = None
            except Exception:
                pass
    return Game.from_dict(json.loads(row['state'])) if row else None


def save_room(code: str, gid: str, host: int, seats: list):
    with db() as c:
        c.execute('INSERT OR REPLACE INTO rooms VALUES(?,?,?,?,?)',
                  (code, gid, host, json.dumps(seats, ensure_ascii=False), time.time()))


def get_room(code: str):
    with db() as c:
        row = c.execute('SELECT * FROM rooms WHERE code=?', (code.upper(),)).fetchone()
    return dict(row) if row else None


def save_player_session(telegram_id: int, game_id: str, player_id: str, room_code: str = ''):
    # One pointer per Telegram user: only the latest game can be resumed.
    with db() as c:
        c.execute('INSERT INTO player_sessions(telegram_id,game_id,player_id,room_code,updated) VALUES(?,?,?,?,?) '
                  'ON CONFLICT(telegram_id) DO UPDATE SET game_id=excluded.game_id, player_id=excluded.player_id, '
                  'room_code=excluded.room_code, updated=excluded.updated',
                  (telegram_id, game_id, player_id, room_code.upper(), time.time()))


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


class ProfileUpdate(Auth):
    display_name: str = Field(min_length=1, max_length=24)
    avatar_data: str = Field(default='', max_length=900000)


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


class ThemeRequest(GameRequest):
    theme: str
    card_theme: str = 'classic'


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
    global BOT_USERNAME
    try:
        if not BOT_USERNAME:
            me = await telegram('getMe', {})
            if me and me.get('ok'):
                BOT_USERNAME = me['result'].get('username', '')
    except Exception:
        logger.exception('Could not resolve bot username from Telegram.')
    webhook_url = WEBAPP_URL.rstrip('/') + '/api/telegram/webhook'
    try:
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


@app.get('/hokm', response_class=HTMLResponse)
def hokm_page():
    return (BASE / 'static' / 'hokm.html').read_text(encoding='utf-8')


@app.get('/health')
def health():
    return {'status': 'ok', 'app': 'matake-dozdak', 'version': '1.2.0'}


@app.get('/api/config')
def config():
    return {'telegram': bool(BOT_TOKEN), 'bot_username': BOT_USERNAME, 'webapp_url': WEBAPP_URL, 'dev_mode': DEV_MODE}


@app.post('/api/auth')
def auth(req: Auth):
    u = validate_init_data(req.init_data)
    uid = int(u['id'])
    fallback = (u.get('first_name', '') + ' ' + u.get('last_name', '')).strip() or u.get('username', 'بازیکن')
    with db() as c:
        row = c.execute('SELECT display_name, avatar_data FROM profiles WHERE telegram_id=?', (uid,)).fetchone()
        if not row:
            c.execute('INSERT OR IGNORE INTO profiles VALUES(?,?,?,?)', (uid, fallback[:24], '', time.time()))
            name, avatar = fallback[:24], ''
        else:
            name, avatar = row['display_name'], row['avatar_data']
    return {'user': {'id': uid, 'name': name, 'avatar_data': avatar, 'is_new': not bool(row)}}


@app.get('/api/profile')
def get_profile(init_data: str):
    u = validate_init_data(init_data)
    uid = int(u['id'])
    fallback = (u.get('first_name', '') + ' ' + u.get('last_name', '')).strip() or u.get('username', 'بازیکن')
    with db() as c:
        row = c.execute('SELECT display_name, avatar_data FROM profiles WHERE telegram_id=?', (uid,)).fetchone()
        if not row:
            return {'display_name': fallback[:24], 'avatar_data': '', 'is_new': True}
    return {'display_name': row['display_name'], 'avatar_data': row['avatar_data'], 'is_new': False}


@app.post('/api/profile')
def update_profile(req: ProfileUpdate):
    u = validate_init_data(req.init_data)
    uid = int(u['id'])
    name = req.display_name.strip()
    if not name:
        raise HTTPException(400, 'نام نمایشی نمی‌تواند خالی باشد.')
    avatar = req.avatar_data or ''
    if avatar and not avatar.startswith('data:image/'):
        raise HTTPException(400, 'تصویر پروفایل معتبر نیست.')
    with db() as c:
        c.execute('INSERT INTO profiles(telegram_id,display_name,avatar_data,updated) VALUES(?,?,?,?) ON CONFLICT(telegram_id) DO UPDATE SET display_name=excluded.display_name, avatar_data=excluded.avatar_data, updated=excluded.updated', (uid, name[:24], avatar, time.time()))
    return {'ok': True, 'display_name': name[:24], 'avatar_data': avatar}


@app.post('/api/games')
def create_game(req: CreateGame):
    u = validate_init_data(req.init_data)
    uid = int(u['id'])
    with db() as c:
        saved = c.execute('SELECT display_name FROM profiles WHERE telegram_id=?', (uid,)).fetchone()
    name = ((saved['display_name'] if saved else '') or req.player_name.strip() or u.get('first_name') or 'بازیکن')[:24]
    if req.mode not in ('friends', 'bots'):
        raise HTTPException(400, 'حالت بازی نامعتبر است.')
    gid = uuid.uuid4().hex[:10]
    code = uuid.uuid4().hex[:8].upper()
    host_id = f'tg{uid}'
    if req.mode == 'bots':
        seats = [(host_id, name, False, uid)] + [(f'bot{i}', f'ربات {i}', True, None) for i in range(1, 4)]
        game = Game.new(gid, seats, uid)
        save_game(game)
    else:
        seats = [{'id': host_id, 'name': name, 'telegram_id': uid, 'is_bot': False, 'is_host': True}]
        # Waiting room state is persisted. Hands are dealt again once the host starts with friends/bots.
        placeholders = [(host_id, name, False, uid), ('waiting1', 'جای خالی', False), ('waiting2', 'جای خالی', False), ('waiting3', 'جای خالی', False)]
        game = Game.new(gid, placeholders, uid)
        game.phase = 'waiting'
        save_game(game)
        save_room(code, gid, uid, seats)
    save_player_session(uid, gid, host_id, code if req.mode == 'friends' else '')
    username = BOT_USERNAME.lstrip('@')
    invite = f'https://t.me/{username}?start={code}' if username else None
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
        pid = f"tg{uid}"
        if game.phase != 'waiting':
            game.reclaim(uid)
            game.mark_seen(pid)
            save_game(game)
            save_player_session(uid, gid, pid, req.code)
            return {'game': game.public_state(pid), 'you': pid, 'code': req.code, 'waiting': False, 'game_id': gid}
        save_player_session(uid, gid, pid, req.code)
        return {'waiting': True, 'code': req.code, 'players': [s['name'] for s in seats], 'you': pid, 'game_id': gid}
    if game.phase != 'waiting':
        raise HTTPException(409, 'بازی شروع شده و جای خالی جدید ندارد.')
    if len(seats) >= 4:
        raise HTTPException(409, 'ظرفیت میز تکمیل است.')
    with db() as c:
        profile = c.execute('SELECT display_name FROM profiles WHERE telegram_id=?', (uid,)).fetchone()
    name = (profile['display_name'] if profile else ((u.get('first_name', '') + ' ' + u.get('last_name', '')).strip() or u.get('username') or 'بازیکن'))
    newseat = {'id': f'tg{uid}', 'name': name[:24], 'telegram_id': uid, 'is_bot': False, 'is_host': False}
    seats.append(newseat)
    save_room(req.code, gid, room['host_id'], seats)
    save_player_session(uid, gid, newseat['id'], req.code)
    return {'waiting': True, 'code': req.code, 'players': [s['name'] for s in seats], 'you': newseat['id'], 'game_id': gid}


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
    started = game.phase != 'waiting'
    is_host = int(room['host_id'] or 0) == int(u['id'])
    public_seats = [{'name': seat.get('name', 'بازیکن'), 'is_bot': bool(seat.get('is_bot')), 'is_host': int(seat.get('telegram_id') or 0) == int(room['host_id'] or 0)} for seat in seats]
    return {'code': code.upper(), 'players': public_seats, 'count': len(seats),
            'ready': len(seats) == 4, 'started': started, 'is_host': is_host,
            'can_start_humans': is_host and len(seats) == 4 and not started,
            'can_start_bots': is_host and 1 <= len(seats) < 4 and not started,
            'game_id': room['game_id'], 'you': f"tg{u['id']}"}


@app.post('/api/rooms/{code}/start')
def start_room(code: str, req: Auth):
    u = validate_init_data(req.init_data)
    room = get_room(code)
    if not room:
        raise HTTPException(404, 'اتاق پیدا نشد.')
    if int(room['host_id'] or 0) != int(u['id']):
        raise HTTPException(403, 'فقط میزبان می‌تواند بازی را شروع کند.')
    seats = json.loads(room['seats'])
    if len(seats) != 4:
        raise HTTPException(400, 'برای شروع بازی با دوستان، هر چهار صندلی باید بازیکن داشته باشد.')
    old = load_game(room['game_id'])
    if not old or old.phase != 'waiting':
        raise HTTPException(409, 'بازی قبلاً شروع شده است.')
    roster = [(s['id'], s['name'], False, s['telegram_id']) for s in seats]
    game = Game.new(room['game_id'], roster, int(u['id']))
    save_game(game)
    return {'game': game.public_state(f"tg{u['id']}"), 'you': f"tg{u['id']}", 'game_id': game.id}


@app.post('/api/rooms/{code}/fill-bots')
def fill_room_bots(code: str, req: Auth):
    u = validate_init_data(req.init_data)
    room = get_room(code)
    if not room:
        raise HTTPException(404, 'اتاق پیدا نشد.')
    if int(room['host_id'] or 0) != int(u['id']):
        raise HTTPException(403, 'فقط میزبان می‌تواند بازی را شروع کند.')
    seats = json.loads(room['seats'])
    if not 1 <= len(seats) < 4:
        raise HTTPException(400, 'برای پرکردن صندلی‌ها با ربات، دست‌کم یک بازیکن واقعی و یک صندلی خالی لازم است.')
    old = load_game(room['game_id'])
    if not old or old.phase != 'waiting':
        raise HTTPException(409, 'بازی قبلاً شروع شده است.')
    next_bot = 1
    while len(seats) < 4:
        seats.append({'id': f'bot{next_bot}', 'name': f'ربات {next_bot}', 'telegram_id': None, 'is_bot': True})
        next_bot += 1
    roster = [(s['id'], s['name'], s['is_bot'], s.get('telegram_id')) for s in seats]
    game = Game.new(room['game_id'], roster, int(u['id']))
    save_game(game)
    save_room(code, room['game_id'], room['host_id'], seats)
    return {'game': game.public_state(f"tg{u['id']}"), 'you': f"tg{u['id']}", 'game_id': game.id}


@app.post('/api/resume')
def resume_previous_game(req: Auth):
    u = validate_init_data(req.init_data)
    uid = int(u['id'])
    with db() as c:
        session = c.execute('SELECT game_id,player_id,room_code FROM player_sessions WHERE telegram_id=?', (uid,)).fetchone()
    if not session:
        raise HTTPException(404, 'بازی قبلی برای ادامه پیدا نشد.')
    gid, pid, room_code = session['game_id'], session['player_id'], session['room_code'] or ''
    game = load_game(gid)
    if not game or game.phase == 'finished':
        raise HTTPException(410, 'بازی قبلی تمام شده است و دیگر امکان ادامه آن وجود ندارد.')
    try:
        game.player(pid)
    except ValueError:
        raise HTTPException(410, 'بازی قبلی دیگر قابل ادامه نیست.')
    game.mark_seen(pid)
    save_game(game)
    if game.phase == 'waiting':
        if not room_code or not get_room(room_code):
            raise HTTPException(410, 'اتاق بازی قبلی دیگر فعال نیست.')
        return {'waiting': True, 'code': room_code, 'you': pid, 'game_id': gid}
    return {'waiting': False, 'code': room_code, 'you': pid, 'game': game.public_state(pid), 'game_id': gid}


@app.post('/api/restart')
def restart_game(req: GameRequest):
    u = validate_init_data(req.init_data)
    old = load_game(req.game_id)
    if not old:
        raise HTTPException(404, 'نتیجه بازی پیدا نشد یا مهلت آن تمام شده است.')
    if old.created_by != int(u['id']):
        raise HTTPException(403, 'فقط میزبان می‌تواند بازی را دوباره شروع کند.')
    if old.phase != 'finished':
        raise HTTPException(409, 'بازی هنوز تمام نشده است.')
    roster = [(p.id, p.name, p.is_bot, p.telegram_id) for p in old.players]
    new_game = Game.new(old.id, roster, old.created_by)
    new_game.theme = old.theme
    new_game.card_theme = old.card_theme
    save_game(new_game)
    return new_game.public_state(f"tg{u['id']}")


@app.post('/api/theme')
def update_theme(req: ThemeRequest):
    u = validate_init_data(req.init_data)
    game = load_game(req.game_id)
    if not game:
        raise HTTPException(404, 'بازی پیدا نشد.')
    if game.created_by != int(u['id']):
        raise HTTPException(403, 'فقط میزبان می‌تواند ظاهر میز را تغییر دهد.')
    if req.theme not in ('green', 'purple', 'blueglass', 'herati', 'fire'):
        raise HTTPException(400, 'طرح میز نامعتبر است.')
    if req.card_theme not in ('classic', 'ruby', 'ocean', 'ivory', 'emerald'):
        raise HTTPException(400, 'طرح کارت نامعتبر است.')
    game.theme = req.theme
    game.card_theme = req.card_theme
    save_game(game)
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
    # Resolve automatic skips/bot pairing turns before publishing the current state.
    game.advance_pairing()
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
        try:
            game.mark_pairing_ready(pid)
        except ValueError as e:
            raise HTTPException(400, str(e))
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
        buttons = {'inline_keyboard': [[{'text': '🎴 ورود به بازی‌های CACTUC', 'web_app': {'url': url}}]]} if url else None
        await telegram('sendMessage', {'chat_id': chat,
            'text': 'به بازی‌های CACTUC خوش آمدی!\nماتکه دزدک و حکم (فیسکوت) آماده بازی هستند.',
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

# Independent Hokm (Fiskoot) game service. Existing Matkeh Dozdak routes and storage remain unchanged.
from app import hokm as hokm_engine

class HokmCreate(Auth):
    mode: str = 'bots'

class HokmJoin(Auth):
    code: str

class HokmAction(Auth):
    game_id: str
    card: str = ''
    trump: str = ''


def hokm_db():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS hokm_games (id TEXT PRIMARY KEY, state TEXT NOT NULL, updated REAL NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS hokm_rooms (code TEXT PRIMARY KEY, game_id TEXT NOT NULL, seats TEXT NOT NULL, host_id INTEGER, created REAL NOT NULL)')
        c.execute('CREATE TABLE IF NOT EXISTS hokm_sessions (telegram_id INTEGER PRIMARY KEY, game_id TEXT NOT NULL, player_index INTEGER NOT NULL, room_code TEXT NOT NULL DEFAULT \'\', updated REAL NOT NULL)')

def hokm_save(g):
    hokm_db()
    with db() as c:c.execute('INSERT OR REPLACE INTO hokm_games VALUES(?,?,?)',(g['id'],json.dumps(g,ensure_ascii=False),time.time()))

def hokm_load(gid):
    hokm_db()
    with db() as c:r=c.execute('SELECT state FROM hokm_games WHERE id=?',(gid,)).fetchone()
    return json.loads(r['state']) if r else None

def hokm_session(uid,gid,idx,code=''):
    hokm_db()
    with db() as c:c.execute('INSERT OR REPLACE INTO hokm_sessions VALUES(?,?,?,?,?)',(uid,gid,idx,code,time.time()))

def hokm_identity(req):
    u=validate_init_data(req.init_data);uid=int(u['id'])
    with db() as c:r=c.execute('SELECT display_name FROM profiles WHERE telegram_id=?',(uid,)).fetchone()
    return u,uid,(r['display_name'] if r else ((u.get('first_name','')+' '+u.get('last_name','')).strip() or 'بازیکن'))[:24]

def hokm_begin(gid,seats):
    g=hokm_engine.new_game(gid,seats);hokm_engine.advance_bots(g);hokm_save(g);return g

@app.post('/api/hokm/create')
def hokm_create(req:HokmCreate):
    u,uid,name=hokm_identity(req);gid=uuid.uuid4().hex[:12];code=uuid.uuid4().hex[:8].upper();host=f'tg{uid}'
    if req.mode=='bots':
        seats=[{'id':host,'name':name,'is_bot':False},{'id':'bot1','name':'ربات ۱','is_bot':True},{'id':'bot2','name':'ربات ۲','is_bot':True},{'id':'bot3','name':'ربات ۳','is_bot':True}]
        g=hokm_begin(gid,seats);idx=0;waiting=False
    elif req.mode=='friends':
        seats=[{'id':host,'name':name,'is_bot':False}]
        hokm_db()
        with db() as c:
            c.execute('INSERT INTO hokm_games VALUES(?,?,?)',(gid,json.dumps({'id':gid,'phase':'waiting','players':seats},ensure_ascii=False),time.time()))
            c.execute('INSERT INTO hokm_rooms VALUES(?,?,?,?,?)',(code,gid,json.dumps(seats,ensure_ascii=False),uid,time.time()))
        idx=0;waiting=True;g=None
    else:raise HTTPException(400,'حالت بازی حکم نامعتبر است.')
    hokm_session(uid,gid,idx,code if waiting else '')
    return {'waiting':waiting,'code':code,'game_id':gid,'game':hokm_engine.public(g,idx) if g else None,'you':idx}

@app.post('/api/hokm/join')
def hokm_join(req:HokmJoin):
    u,uid,name=hokm_identity(req);hokm_db()
    with db() as c:r=c.execute('SELECT * FROM hokm_rooms WHERE code=?',(req.code.upper(),)).fetchone()
    if not r:raise HTTPException(404,'اتاق حکم پیدا نشد.')
    seats=json.loads(r['seats']);existing=next((i for i,s in enumerate(seats) if s['id']==f'tg{uid}'),None)
    if existing is None:
        if len(seats)>=4:raise HTTPException(409,'ظرفیت اتاق تکمیل است.')
        existing=len(seats);seats.append({'id':f'tg{uid}','name':name,'is_bot':False})
        with db() as c:c.execute('UPDATE hokm_rooms SET seats=? WHERE code=?',(json.dumps(seats,ensure_ascii=False),req.code.upper()))
    hokm_session(uid,r['game_id'],existing,req.code.upper())
    return {'waiting':True,'code':req.code.upper(),'players':seats,'you':existing}

@app.get('/api/hokm/room/{code}')
def hokm_room(code:str,init_data:str):
    u=validate_init_data(init_data);uid=int(u['id']);hokm_db()
    with db() as c:r=c.execute('SELECT * FROM hokm_rooms WHERE code=?',(code.upper(),)).fetchone()
    if not r:raise HTTPException(404,'اتاق پیدا نشد.')
    seats=json.loads(r['seats']);g=hokm_load(r['game_id']);return {'players':seats,'ready':len(seats)==4,'is_host':uid==int(r['host_id']),'code':code.upper(),'game_id':r['game_id'],'started':bool(g and g.get('phase')!='waiting')}

@app.post('/api/hokm/start-room/{code}')
def hokm_start_room(code:str,req:Auth):
    u=validate_init_data(req.init_data);uid=int(u['id']);hokm_db()
    with db() as c:r=c.execute('SELECT * FROM hokm_rooms WHERE code=?',(code.upper(),)).fetchone()
    if not r:raise HTTPException(404,'اتاق پیدا نشد.')
    if uid!=int(r['host_id']):raise HTTPException(403,'فقط سازنده اتاق می‌تواند بازی را شروع کند.')
    seats=json.loads(r['seats'])
    if len(seats)!=4:raise HTTPException(400,'برای شروع، هر چهار بازیکن باید وارد شوند.')
    g=hokm_begin(r['game_id'],seats)
    return {'game':hokm_engine.public(g,next(i for i,s in enumerate(seats) if s['id']==f'tg{uid}'))}

@app.post('/api/hokm/resume')
def hokm_resume(req:Auth):
    u=validate_init_data(req.init_data);uid=int(u['id']);hokm_db()
    with db() as c:r=c.execute('SELECT game_id,player_index FROM hokm_sessions WHERE telegram_id=?',(uid,)).fetchone()
    if not r:raise HTTPException(404,'بازی حکم قبلی برای ادامه پیدا نشد.')
    g=hokm_load(r['game_id'])
    if not g or g.get('phase') in ('finished','waiting'):raise HTTPException(410,'بازی قبلی حکم دیگر فعال نیست.')
    hokm_engine.advance_bots(g);hokm_save(g)
    return hokm_engine.public(g,int(r['player_index']))


@app.get('/api/hokm/{gid}')
def hokm_state(gid:str,init_data:str):
    u=validate_init_data(init_data);uid=int(u['id']);hokm_db()
    with db() as c:r=c.execute('SELECT player_index FROM hokm_sessions WHERE telegram_id=? AND game_id=?',(uid,gid)).fetchone()
    if not r:raise HTTPException(403,'این بازی متعلق به نشست شما نیست.')
    g=hokm_load(gid)
    if not g:raise HTTPException(404,'بازی حکم پیدا نشد.')
    hokm_engine.advance_bots(g);hokm_save(g)
    return hokm_engine.public(g,int(r['player_index']))

@app.post('/api/hokm/action')
def hokm_action(req:HokmAction):
    u=validate_init_data(req.init_data);uid=int(u['id']);hokm_db()
    with db() as c:r=c.execute('SELECT player_index FROM hokm_sessions WHERE telegram_id=? AND game_id=?',(uid,req.game_id)).fetchone()
    if not r:raise HTTPException(403,'این بازی متعلق به نشست شما نیست.')
    g=hokm_load(req.game_id)
    if not g:raise HTTPException(404,'بازی حکم پیدا نشد.')
    p=int(r['player_index'])
    try:
        if g['phase']=='trump':
            if p!=g['turn']:raise ValueError('فقط حاکم می‌تواند خال حکم را انتخاب کند.')
            if req.trump not in hokm_engine.SUITS:raise ValueError('خال حکم معتبر نیست.')
            g['trump']=req.trump
            for _ in range(8):
                for q in g['deal_order']:g['hands'][q].append(g['deck'].pop())
            g['phase']='play'
        elif g['phase']=='play':hokm_engine.play(g,p,req.card)
        else:raise ValueError('این دست بازی تمام شده است.')
        hokm_engine.advance_bots(g);hokm_save(g)
    except ValueError as e:raise HTTPException(400,str(e))
    return hokm_engine.public(g,p)
