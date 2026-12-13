from __future__ import annotations
from dataclasses import dataclass, asdict, field
from random import shuffle, choice
from typing import Optional
import uuid

SUITS = ("♠", "♥", "♦", "♣")
RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")

def rank(card: str) -> str: return card[:-1]
def make_deck() -> list[str]:
    deck=[f'{r}{s}' for s in SUITS for r in RANKS]
    deck.remove('Q♠')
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

@dataclass
class Game:
    id: str
    players: list[Player]
    phase: str='pairing'
    turn: int=0
    last_pair: list[str]=field(default_factory=list)
    pair_owner: Optional[str]=None
    winner_order: list[str]=field(default_factory=list)
    loser_id: Optional[str]=None
    log: list[str]=field(default_factory=list)
    created_by: Optional[int]=None

    @staticmethod
    def new(game_id: str, players: list[tuple], created_by=None) -> 'Game':
        if len(players)!=4: raise ValueError('بازی دقیقاً چهار بازیکن می‌خواهد.')
        seats=[Player(*p[:2], is_bot=(p[2] if len(p)>2 else False), telegram_id=(p[3] if len(p)>3 else None), ready=(p[2] if len(p)>2 else False)) for p in players]
        deck=make_deck()
        # deal in a round-robin; the first seat receives 13, last receives 12
        for i,c in enumerate(deck): seats[i%4].hand.append(c)
        g=Game(game_id,seats,created_by=created_by)
        g.log.append('۵۱ کارت تقسیم شد؛ یک ماتکه از دسته خارج است.')
        return g

    def player(self,pid):
        p=next((x for x in self.players if x.id==pid),None)
        if not p: raise ValueError('بازیکن در این میز نیست.')
        return p
    def active(self): return [p for p in self.players if not p.eliminated]
    def left_of(self,idx):
        for step in range(1,5):
            j=(idx+step)%4
            if not self.players[j].eliminated and self.players[j].hand: return j
        return None
    def pairs(self,p):
        out=[]; seen=set()
        for c in p.hand:
            r=rank(c)
            if r in seen: continue
            group=[x for x in p.hand if rank(x)==r]
            while len(group)>=2:
                a,b=group[:2]; out.append((a,b)); group=group[2:]
            seen.add(r)
        return out
    def auto_remove_pairs(self,p):
        pairs=self.pairs(p)
        for a,b in pairs:
            if a in p.hand and b in p.hand:
                p.hand.remove(a);p.hand.remove(b)
                self.last_pair=[a,b];self.pair_owner=p.id
                self.log.append(f'{p.name} یک جفت ساخت.')
        return pairs
    def remove_pair(self,pid,a,b):
        if self.phase!='pairing': raise ValueError('مرحله جفت‌کردن تمام شده است.')
        p=self.player(pid)
        if p.eliminated or a==b or a not in p.hand or b not in p.hand or rank(a)!=rank(b):
            raise ValueError('فقط دو کارت هم‌رتبه را می‌توانی جفت کنی.')
        p.hand.remove(a);p.hand.remove(b);self.last_pair=[a,b];self.pair_owner=p.id
        self.log.append(f'{p.name} یک جفت را خارج کرد.')
    def finish_pairing(self):
        if self.phase!='pairing': return
        # bots remove all pairs automatically; humans confirm readiness after their own pairs
        for p in self.players:
            if p.is_bot: self.auto_remove_pairs(p)
        self._eliminate_empty()
        # The fourth seat receives 12 cards in this round-robin deal and starts.
        self.turn=3 if not self.players[3].eliminated else next((i for i,p in enumerate(self.players) if not p.eliminated),0)
        self.phase='passing'
        self._finish_if_last()
    def _eliminate_empty(self):
        for p in self.players:
            if not p.eliminated and not p.hand:
                p.eliminated=True;self.winner_order.append(p.id)
                self.log.append(f'{p.name} مفلس شد و از بازی آزاد شد.')
    def _finish_if_last(self):
        alive=self.active()
        if len(alive)<=1:
            self.phase='finished';self.loser_id=alive[0].id if alive else None
            if alive:self.log.append(f'{alive[0].name} دزد بازی شد!')
    def draw_from_left(self,pid,card_index):
        if self.phase!='passing': raise ValueError('بازی در مرحله برداشتن کارت نیست.')
        actor=self.players[self.turn]
        if actor.id!=pid: raise ValueError('هنوز نوبت تو نیست.')
        src_idx=self.left_of(self.turn)
        if src_idx is None: raise ValueError('بازیکن سمت چپ کارت قابل برداشتن ندارد.')
        src=self.players[src_idx]
        if not 0<=card_index<len(src.hand): raise ValueError('انتخاب کارت نامعتبر است.')
        picked=src.hand.pop(card_index);actor.hand.append(picked)
        matching=next((c for c in actor.hand if c!=picked and rank(c)==rank(picked)),None)
        pair=None
        if matching:
            actor.hand.remove(matching);actor.hand.remove(picked)
            pair=[matching,picked];self.last_pair=pair;self.pair_owner=actor.id
            self.log.append(f'{actor.name} یک جفت ساخت.')
        else:self.log.append(f'{actor.name} یک کارت برداشت.')
        self._eliminate_empty();self._finish_if_last()
        if self.phase!='finished':
            self.turn=self._next_active(self.turn)
        return {'picked_card':picked,'pair':pair,'actor_id':actor.id,'source_id':src.id}
    def _next_active(self,idx):
        for step in range(1,5):
            j=(idx+step)%4
            if not self.players[j].eliminated and self.players[j].hand:return j
        return idx
    def bot_turn(self):
        if self.phase!='passing' or not self.players[self.turn].is_bot:return False
        actor=self.players[self.turn];src_idx=self.left_of(self.turn)
        if src_idx is None:self._finish_if_last();return False
        src=self.players[src_idx]
        # Fair AI: it cannot inspect the hidden faces in the other player's hand.
        # It chooses a concealed card, using a non-deterministic strategy.
        idx=choice(range(len(src.hand)))
        self.draw_from_left(actor.id,idx)
        return True
    def public_state(self,viewer_id=None):
        left=self.left_of(self.turn) if self.phase=='passing' else None
        return {'id':self.id,'phase':self.phase,'turn_player_id':self.players[self.turn].id if self.phase=='passing' else None,
          'source_player_id':self.players[left].id if left is not None else None,
          'players':[{'id':p.id,'name':p.name,'card_count':len(p.hand),'eliminated':p.eliminated,'is_bot':p.is_bot,'ready':p.ready,
                      'hand':p.hand if p.id==viewer_id else None,'is_you':p.id==viewer_id} for p in self.players],
          'last_pair':self.last_pair,'pair_owner':self.pair_owner,'winner_order':self.winner_order,'loser_id':self.loser_id,'log':self.log[-15:]}
    def to_dict(self):
        return {'id':self.id,'players':[asdict(p) for p in self.players],'phase':self.phase,'turn':self.turn,'last_pair':self.last_pair,
                'pair_owner':self.pair_owner,'winner_order':self.winner_order,'loser_id':self.loser_id,'log':self.log,'created_by':self.created_by}
    @staticmethod
    def from_dict(d):
        return Game(d['id'],[Player(**p) for p in d['players']],d['phase'],d['turn'],d.get('last_pair',[]),d.get('pair_owner'),d.get('winner_order',[]),d.get('loser_id'),d.get('log',[]),d.get('created_by'))
