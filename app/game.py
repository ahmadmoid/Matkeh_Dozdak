from __future__ import annotations
from dataclasses import dataclass, asdict, field
from random import shuffle, choice, randrange
from typing import Optional
import time

SUITS = ("♠", "♥", "♦", "♣")
RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")


def rank(card: str) -> str:
    return card[:-1]


def make_deck() -> list[str]:
    deck = [f"{r}{s}" for s in SUITS for r in RANKS]
    deck.remove("Q♠")
    shuffle(deck)
    return deck


@dataclass
class Player:
    id: str
    name: str
    hand: list[str] = field(default_factory=list)
    is_bot: bool = False
    eliminated: bool = False
    telegram_id: Optional[int] = None
    ready: bool = False
    online: bool = True
    last_seen: float = field(default_factory=time.time)


@dataclass
class Game:
    id: str
    players: list[Player]
    phase: str = "pairing"
    turn: int = 0
    start_index: int = 0
    last_pair: list[str] = field(default_factory=list)
    pair_owner: Optional[str] = None
    pair_until: float = 0.0
    last_action: dict = field(default_factory=dict)
    action_until: float = 0.0
    private_card: Optional[str] = None
    private_viewers: list[str] = field(default_factory=list)
    private_until: float = 0.0
    turn_has_drawn: bool = False
    bot_due_at: float = 0.0
    winner_order: list[str] = field(default_factory=list)
    loser_id: Optional[str] = None
    log: list[str] = field(default_factory=list)
    created_by: Optional[int] = None
    theme: str = "purple"
    card_theme: str = "classic"
    deal_started_at: float = 0.0

    @staticmethod
    def new(game_id: str, players: list[tuple], created_by=None) -> "Game":
        if len(players) != 4:
            raise ValueError("بازی دقیقاً چهار بازیکن می‌خواهد.")
        seats = [Player(*p[:2], is_bot=(p[2] if len(p) > 2 else False),
                        telegram_id=(p[3] if len(p) > 3 else None),
                        ready=(p[2] if len(p) > 2 else False)) for p in players]
        deck = make_deck()
        # Randomize the starting seat: the 12-card hand is not tied to one player.
        deal_start = randrange(4)
        for i, card in enumerate(deck):
            seats[(deal_start + i) % 4].hand.append(card)
        # With 51 cards dealt round-robin, the seat immediately before deal_start gets 12.
        start = (deal_start + 3) % 4
        game = Game(game_id, seats, start_index=start, turn=start, created_by=created_by, deal_started_at=time.time())
        game.log.append(f"۵۱ کارت به‌صورت شانسی تقسیم شد؛ {seats[start].name} با ۱۲ کارت شروع می‌کند.")
        return game

    def player(self, pid: str) -> Player:
        p = next((x for x in self.players if x.id == pid), None)
        if not p:
            raise ValueError("بازیکن در این میز نیست.")
        return p

    def active(self) -> list[Player]:
        return [p for p in self.players if not p.eliminated]

    def left_of(self, idx: int) -> Optional[int]:
        # Seats are clockwise; the next seat is the player's left-hand neighbour.
        for step in range(1, 5):
            j = (idx + step) % 4
            if not self.players[j].eliminated and self.players[j].hand:
                return j
        return None

    def pairs(self, p: Player) -> list[tuple[str, str]]:
        groups: dict[str, list[str]] = {}
        for card in p.hand:
            groups.setdefault(rank(card), []).append(card)
        return [(cards[i], cards[i + 1]) for cards in groups.values() for i in range(0, len(cards) - 1, 2)]

    def _show_pair(self, owner: Player, a: str, b: str) -> None:
        self.last_pair = [a, b]
        self.pair_owner = owner.id
        self.pair_until = time.time() + 3.5
        self.log.append(f"{owner.name} یک جفت ساخت.")

    def remove_pair(self, pid: str, a: str, b: str) -> None:
        p = self.player(pid)
        allowed = ((self.phase == "pairing" and self.players[self.turn].id == pid and not p.ready)
                   or (self.phase == "passing" and self.players[self.turn].id == pid and self.turn_has_drawn))
        if not allowed:
            raise ValueError("اکنون نوبت جفت‌کردن تو نیست.")
        if p.eliminated or a == b or a not in p.hand or b not in p.hand or rank(a) != rank(b):
            raise ValueError("فقط دو کارت هم‌رتبه را می‌توانی جفت کنی.")
        p.hand.remove(a)
        p.hand.remove(b)
        self._show_pair(p, a, b)
        self._eliminate_empty()
        self._finish_if_last()

    def advance_pairing(self) -> None:
        """Advance automatic seats and bots during the repeated, turn-based opening pair phase."""
        if self.phase != "pairing":
            return
        # Skip empty/no-pair seats and let bots clear all pairs on their own turn.
        for _ in range(12):
            if all(p.ready or p.eliminated for p in self.players):
                remaining_pairs = any(self.pairs(p) for p in self.players if not p.eliminated)
                if not remaining_pairs:
                    self.finish_pairing()
                    return
                # A new pairing round is needed only if a player still has pairs.
                for p in self.players:
                    if not p.eliminated:
                        p.ready = False
                self.turn = self.start_index
                continue

            actor = self.players[self.turn]
            if actor.eliminated or not actor.hand or not self.pairs(actor):
                actor.ready = True
                self.turn = self._next_seat(self.turn)
                continue
            if actor.is_bot:
                for a, b in self.pairs(actor):
                    if a in actor.hand and b in actor.hand:
                        actor.hand.remove(a)
                        actor.hand.remove(b)
                        self._show_pair(actor, a, b)
                actor.ready = True
                self._eliminate_empty()
                self._finish_if_last()
                if self.phase != "finished":
                    self.turn = self._next_seat(self.turn)
                continue
            # A human with pairs must make them and press "جفت کردم".
            return

    def _next_seat(self, idx: int) -> int:
        for step in range(1, 5):
            j = (idx + step) % 4
            if not self.players[j].eliminated and not self.players[j].ready:
                return j
        return idx

    def mark_pairing_ready(self, pid: str) -> None:
        if self.phase != "pairing" or self.players[self.turn].id != pid:
            raise ValueError("هنوز نوبت جفت‌کردن تو نیست.")
        player = self.player(pid)
        if player.ready or player.eliminated:
            raise ValueError("نوبت تو قبلاً ثبت شده است.")
        player.ready = True
        self.turn = self._next_seat(self.turn)
        self.advance_pairing()

    def finish_pairing(self) -> None:
        if self.phase != "pairing":
            return
        self._eliminate_empty()
        self.turn = self.start_index
        if self.players[self.turn].eliminated or not self.players[self.turn].hand:
            self.turn = self._next_active(self.turn)
        self.phase = "passing"
        self.turn_has_drawn = False
        self._schedule_bot()
        self._finish_if_last()

    def _eliminate_empty(self) -> None:
        for p in self.players:
            if not p.eliminated and not p.hand:
                p.eliminated = True
                self.winner_order.append(p.id)
                self.log.append(f"{p.name} مفلس شد و از بازی آزاد شد.")

    def _finish_if_last(self) -> None:
        alive = self.active()
        if len(alive) <= 1:
            self.phase = "finished"
            self.loser_id = alive[0].id if alive else None
            if alive:
                self.log.append(f"{alive[0].name} دزد بازی شد!")

    def _next_active(self, idx: int) -> int:
        for step in range(1, 5):
            j = (idx + step) % 4
            if not self.players[j].eliminated and self.players[j].hand:
                return j
        return idx

    def _schedule_bot(self) -> None:
        self.bot_due_at = time.time() + (2.2 if self.phase == "passing" and self.players[self.turn].is_bot else 0)

    def draw_from_left(self, pid: str, card_index: int) -> dict:
        if self.phase != "passing":
            raise ValueError("بازی در مرحله برداشتن کارت نیست.")
        actor = self.players[self.turn]
        if actor.id != pid or actor.is_bot:
            raise ValueError("هنوز نوبت تو نیست.")
        if self.turn_has_drawn:
            raise ValueError("ابتدا نوبت قبلی را تمام کن.")
        src_idx = self.left_of(self.turn)
        if src_idx is None:
            raise ValueError("بازیکن سمت چپ کارت قابل برداشتن ندارد.")
        src = self.players[src_idx]
        if not 0 <= card_index < len(src.hand):
            raise ValueError("انتخاب کارت نامعتبر است.")
        picked = src.hand.pop(card_index)
        actor.hand.append(picked)
        self.turn_has_drawn = True
        now = time.time()
        self.last_action = {"kind": "draw", "actor_id": actor.id, "source_id": src.id,
                            "text": f"{actor.name} از {src.name} یک کارت برداشت."}
        self.action_until = now + 4.0
        self.private_card = picked
        self.private_viewers = [actor.id, src.id]
        self.private_until = now + 2.0
        self.log.append(self.last_action["text"])
        self._eliminate_empty()
        self._finish_if_last()
        return {"picked_card": picked, "actor_id": actor.id, "source_id": src.id}

    def finish_turn(self, pid: str) -> None:
        if self.phase != "passing" or self.players[self.turn].id != pid or not self.turn_has_drawn:
            raise ValueError("ابتدا کارت بردار و سپس نوبتت را تمام کن.")
        self.turn = self._next_active(self.turn)
        self.turn_has_drawn = False
        self._schedule_bot()
        self._finish_if_last()

    def bot_turn(self) -> bool:
        if self.phase != "passing" or not self.players[self.turn].is_bot or time.time() < self.bot_due_at:
            return False
        actor = self.players[self.turn]
        src_idx = self.left_of(self.turn)
        if src_idx is None:
            self._finish_if_last()
            return False
        src = self.players[src_idx]
        idx = choice(range(len(src.hand)))
        picked = src.hand.pop(idx)
        actor.hand.append(picked)
        self.last_action = {"kind": "draw", "actor_id": actor.id, "source_id": src.id,
                            "text": f"{actor.name} از {src.name} یک کارت برداشت."}
        self.action_until = time.time() + 3.5
        self.private_card = picked
        self.private_viewers = [actor.id, src.id]
        self.private_until = time.time() + 2.0
        match = next((c for c in actor.hand if c != picked and rank(c) == rank(picked)), None)
        if match:
            actor.hand.remove(match); actor.hand.remove(picked)
            self._show_pair(actor, match, picked)
        self.log.append(self.last_action["text"])
        self._eliminate_empty(); self._finish_if_last()
        if self.phase != "finished":
            self.turn = self._next_active(self.turn)
            self._schedule_bot()
        return True

    def mark_seen(self, pid: str) -> None:
        try:
            p = self.player(pid)
            p.online = True
            p.last_seen = time.time()
        except ValueError:
            return
        now = time.time()
        for p in self.players:
            if not p.is_bot and not p.eliminated and now - p.last_seen > 25:
                p.online = False

    def replace_with_bot(self, pid: str) -> None:
        p = self.player(pid)
        if p.eliminated or p.is_bot:
            raise ValueError("این جایگاه قابل جایگزینی نیست.")
        if p.online and time.time() - p.last_seen < 25:
            raise ValueError("این بازیکن هنوز آنلاین است.")
        p.is_bot = True
        p.online = False
        p.ready = True
        p.name = (p.name + " · ربات")[:24]
        self.log.append(f"{p.name} به ربات سپرده شد.")
        self._schedule_bot()

    def reclaim(self, telegram_id: int) -> Optional[str]:
        for p in self.players:
            if p.telegram_id == telegram_id and not p.eliminated:
                p.is_bot = False
                p.online = True
                p.last_seen = time.time()
                p.name = p.name.replace(" · ربات", "")
                self.log.append(f"{p.name} به بازی برگشت.")
                return p.id
        return None

    def public_state(self, viewer_id: Optional[str] = None) -> dict:
        now = time.time()
        if self.pair_until <= now:
            shown_pair = []
        else:
            shown_pair = self.last_pair
        left = self.left_of(self.turn) if self.phase == "passing" else None
        players = []
        for p in self.players:
            players.append({"id": p.id, "name": p.name, "card_count": len(p.hand),
                "eliminated": p.eliminated, "is_bot": p.is_bot, "ready": p.ready,
                "online": p.online if not p.is_bot else True,
                "hand": p.hand if p.id == viewer_id else None, "is_you": p.id == viewer_id})
        private = self.private_card if viewer_id in self.private_viewers and now < self.private_until else None
        return {"id": self.id, "phase": self.phase,
            "turn_player_id": self.players[self.turn].id if self.phase in ("pairing", "passing") else None,
            "source_player_id": self.players[left].id if left is not None else None,
            "players": players, "last_pair": shown_pair, "pair_owner": self.pair_owner if shown_pair else None,
            "last_action": self.last_action if now < self.action_until else {},
            "private_card": private, "turn_has_drawn": self.turn_has_drawn,
            "winner_order": self.winner_order, "loser_id": self.loser_id, "log": self.log[-20:],
            "theme": self.theme, "card_theme": self.card_theme, "deal_started_at": self.deal_started_at,
            "created_by": self.created_by}

    def to_dict(self) -> dict:
        return {"id": self.id, "players": [asdict(p) for p in self.players], "phase": self.phase,
            "turn": self.turn, "start_index": self.start_index, "last_pair": self.last_pair,
            "pair_owner": self.pair_owner, "pair_until": self.pair_until, "last_action": self.last_action,
            "action_until": self.action_until, "private_card": self.private_card,
            "private_viewers": self.private_viewers, "private_until": self.private_until,
            "turn_has_drawn": self.turn_has_drawn, "bot_due_at": self.bot_due_at,
            "winner_order": self.winner_order, "loser_id": self.loser_id, "log": self.log,
            "created_by": self.created_by, "theme": self.theme, "card_theme": self.card_theme,
            "deal_started_at": self.deal_started_at}

    @staticmethod
    def from_dict(d: dict) -> "Game":
        players = [Player(**{**p, "online": p.get("online", True), "last_seen": p.get("last_seen", time.time())}) for p in d["players"]]
        return Game(
            id=d["id"], players=players, phase=d.get("phase", "pairing"),
            turn=d.get("turn", 0), start_index=d.get("start_index", 0),
            last_pair=d.get("last_pair", []), pair_owner=d.get("pair_owner"),
            pair_until=d.get("pair_until", 0), last_action=d.get("last_action", {}),
            action_until=d.get("action_until", 0), private_card=d.get("private_card"),
            private_viewers=d.get("private_viewers", []), private_until=d.get("private_until", 0),
            turn_has_drawn=d.get("turn_has_drawn", False), bot_due_at=d.get("bot_due_at", 0),
            winner_order=d.get("winner_order", []), loser_id=d.get("loser_id"),
            log=d.get("log", []), created_by=d.get("created_by"),
            theme=d.get("theme", "purple"), card_theme=d.get("card_theme", "classic"),
            deal_started_at=d.get("deal_started_at", 0),
        )
