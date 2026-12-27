import random, uuid
SUITS=['♠','♥','♦','♣']; RANKS=['2','3','4','5','6','7','8','9','10','J','Q','K','A']; VALUE={r:i for i,r in enumerate(RANKS)}

def new_game(gid, seats):
    # Draw cards clockwise until an Ace appears; that player becomes Hakem.
    deck=[r+s for s in SUITS for r in RANKS]; random.shuffle(deck); draw=[]; hakem=0
    while deck:
        for i in range(4):
            c=deck.pop(); draw.append(c)
            if c.startswith('A'):
                hakem=i; deck=[]; break
        if not deck: break
    deck=[r+s for s in SUITS for r in RANKS]; random.shuffle(deck)
    hands=[[] for _ in range(4)]
    # First five cards are dealt before Hakem selects trump.
    dealer=(hakem+1)%4; first=(dealer+1)%4; order=[(first+i)%4 for i in range(4)]
    for _ in range(5):
        for p in order: hands[p].append(deck.pop())
    return {'id':gid,'players':seats,'hands':hands,'deck':deck,'deal_order':order,'hakem':hakem,'trump':None,'phase':'trump','turn':hakem,'leader':hakem,'trick':[],'tricks':[0,0],'match':[0,0],'hand_no':1,'last_trick':[],'draw_rule':'Ace','created':__import__('time').time()}

def team(i): return i%2

def legal(hand, trick):
    if not trick:return hand[:]
    lead=trick[0]['card'][-1]; same=[c for c in hand if c[-1]==lead]
    return same or hand[:]

def winner(trick,trump):
    lead=trick[0]['card'][-1]
    def score(item):
        c=item['card']; s=c[-1]; r=c[:-1]
        return (2 if s==trump else 1 if s==lead else 0, VALUE[r])
    return max(trick,key=score)['player']

def bot_trump(hand):
    counts={s:sum(c.endswith(s) for c in hand) for s in SUITS}
    return max(SUITS,key=lambda s:(counts[s],max((VALUE[c[:-1]] for c in hand if c.endswith(s)),default=0)))

def bot_card(g,p):
    opts=legal(g['hands'][p],g['trick'])
    # Simple partner-aware heuristic: win cheaply when possible, otherwise shed low cards.
    if g['trick']:
        current=winner(g['trick'],g['trump']); lead=g['trick'][0]['card'][-1]
        scored=[]
        for c in opts:
            trial=g['trick']+[{'player':p,'card':c}]
            wins=winner(trial,g['trump'])==p
            scored.append((0 if (wins and team(current)!=team(p)) else 1 if not wins else 2, VALUE[c[:-1]],c))
        return min(scored)[2]
    return min(opts,key=lambda c:(2 if c.endswith(g['trump']) else 1,VALUE[c[:-1]]))

def play(g,p,card):
    if g['phase']!='play' or p!=g['turn']: raise ValueError('اکنون نوبت شما نیست.')
    if card not in legal(g['hands'][p],g['trick']): raise ValueError('باید از خال شروع‌شده کارت بازی کنی.')
    g['hands'][p].remove(card); g['trick'].append({'player':p,'card':card}); g['turn']=(p+1)%4
    if len(g['trick'])==4:
        w=winner(g['trick'],g['trump']); g['tricks'][team(w)]+=1; g['last_trick']=g['trick']; g['trick']=[]; g['leader']=w; g['turn']=w
        if max(g['tricks'])>=7:
            t=0 if g['tricks'][0]>g['tricks'][1] else 1; g['match'][t]+=1
            if g['match'][t]>=13: g['phase']='finished'
            else:
                g['hand_no']+=1; deck=[r+s for s in SUITS for r in RANKS];random.shuffle(deck);g['hands']=[[] for _ in range(4)]
                dealer=(g['hakem']+1)%4; first=(dealer+1)%4; order=[(first+i)%4 for i in range(4)]
                for _ in range(5):
                    for q in order:g['hands'][q].append(deck.pop())
                g['deck']=deck;g['deal_order']=order
                g['tricks']=[0,0];g['trump']=None;g['phase']='trump';g['turn']=g['hakem'];g['leader']=g['hakem']
    return g

def advance_bots(g):
    guard=0
    while g['phase'] in ('trump','play') and g['players'][g['turn']]['is_bot'] and guard<60:
        guard+=1;p=g['turn']
        if g['phase']=='trump':g['trump']=bot_trump(g['hands'][p]);
        if g['phase']=='trump':
            for _ in range(8):
                for q in g['deal_order']:g['hands'][q].append(g['deck'].pop())
            g['phase']='play';g['turn']=p
        else:play(g,p,bot_card(g,p))
    return g

def public(g,viewer):
    ps=[]
    for i,p in enumerate(g['players']):
        ps.append({'id':p['id'],'name':p['name'],'is_bot':p['is_bot'],'seat':i,'team':team(i),'card_count':len(g['hands'][i]),'hand':g['hands'][i] if i==viewer else []})
    return {'id':g['id'],'players':ps,'you':viewer,'hakem':g['hakem'],'trump':g['trump'],'phase':g['phase'],'turn':g['turn'],'leader':g['leader'],'trick':g['trick'],'tricks':g['tricks'],'match':g['match'],'hand_no':g['hand_no'],'last_trick':g['last_trick'],'team_names':['تیم شما و هم‌تیمی','تیم حریف'] if viewer%2==0 else ['تیم حریف','تیم شما و هم‌تیمی']}
