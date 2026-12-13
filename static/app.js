const tg = window.Telegram?.WebApp;
tg?.ready(); tg?.expand();
let mode='friends', game=null, me=null, code='', inviteUrl='', selected=[], poller=null, roomPoller=null, waitingRoom=false, roomReady=false, lastPrivateShown='', introActive=false, introPlayedFor='';
const $ = id => document.getElementById(id);
const initData = tg?.initData || '';
const tgUser = tg?.initDataUnsafe?.user || {};
const displayName = [tgUser.first_name, tgUser.last_name].filter(Boolean).join(' ') || tgUser.username || 'بازیکن';
const startParam = tg?.initDataUnsafe?.start_param || new URLSearchParams(location.search).get('startapp') || '';
const api = (path, body, method='POST') => fetch(path, {method, headers:{'Content-Type':'application/json'}, body:body ? JSON.stringify({...body, init_data:initData}) : undefined});
async function parse(response){const data=await response.json();if(!response.ok)throw Error(data.detail||'خطا در ارتباط با سرور');return data;}
function msg(text, error=false){$('message').textContent=text||'';$('message').classList.toggle('error',error);}
function lobbyMsg(text){$('lobbyMessage').textContent=text||'';}
function stopPolling(){if(poller)clearInterval(poller);if(roomPoller)clearInterval(roomPoller);poller=roomPoller=null;}
function showScreen(id){['lobby','roomPanel','tableScreen'].forEach(x=>$(x).classList.toggle('hidden',x!==id));}

document.querySelectorAll('.choice').forEach(button=>button.addEventListener('click',()=>{document.querySelectorAll('.choice').forEach(x=>x.classList.remove('active'));button.classList.add('active');mode=button.dataset.mode;}));
$('create').onclick=async()=>{
  try{
    const data=await parse(await api('/api/games',{player_name:displayName,mode}));
    me=data.you;code=data.code||'';inviteUrl=data.invite_url||'';game=data.game;waitingRoom=!!data.waiting;roomReady=!waitingRoom;
    if(waitingRoom){showScreen('roomPanel');$('roomStatus').textContent='اتاق ساخته شد؛ لینک را برای دوستت بفرست.';renderRoom([$('playerName').value||'شما']);$('fillBots').classList.add('hidden');roomPoller=setInterval(checkRoom,1500);}
    else{showScreen('tableScreen');render();beginGameSequence();startPolling();msg('جفت‌های هم‌رتبه را خودت انتخاب کن.');}
  }catch(e){lobbyMsg(e.message);}
};
async function joinRoom(joinCode){
  const data=await parse(await api('/api/join',{code:joinCode}));
  me=data.you;code=data.code||joinCode;game=data.game||null;waitingRoom=!!data.waiting;roomReady=!waitingRoom;
  if(waitingRoom){showScreen('roomPanel');$('roomStatus').textContent='وارد اتاق شدی؛ منتظر شروع میز هستیم.';roomPoller=setInterval(checkRoom,1500);return;}
  showScreen('tableScreen');render();beginGameSequence();startPolling();
}
$('shareInvite').onclick=shareInvite;
$('copyInvite').onclick=async()=>{if(!inviteUrl){$('roomMessage').textContent='لینک دعوت هنوز آماده نیست.';return;}try{await navigator.clipboard.writeText(inviteUrl);$('roomMessage').textContent='لینک دعوت کپی شد.';}catch{shareInvite();}};
function shareInvite(){
  if(!inviteUrl){$('roomMessage').textContent='نام کاربری ربات در تنظیمات Render تنظیم نشده؛ TELEGRAM_BOT_USERNAME را بررسی کن.';return;}
  const text='برای بازی ماتکه دزدک هراتی به من بپیوند!';
  const share=`https://t.me/share/url?url=${encodeURIComponent(inviteUrl)}&text=${encodeURIComponent(text)}`;
  if(tg?.openTelegramLink)tg.openTelegramLink(share);else if(navigator.share)navigator.share({title:'ماتکه دزدک',text,url:inviteUrl}).catch(()=>{});else location.href=share;
}
$('fillBots').onclick=async()=>{try{const data=await parse(await api(`/api/rooms/${code}/fill-bots`,{}));game=data;waitingRoom=false;roomReady=true;showScreen('tableScreen');render();beginGameSequence();startPolling();msg('جای خالی با ربات‌های هوشمند پر شد.');}catch(e){$('roomMessage').textContent=e.message;}};
$('cancelRoom').onclick=()=>{stopPolling();showScreen('lobby');};
$('resumeBtn').onclick=async()=>{try{$('resumeText').textContent='در حال بررسی بازی قبلی...';await joinRoom(startParam);$('resumeBox').classList.add('hidden');}catch(e){$('resumeText').textContent='این بازی قبلاً تمام شده است یا لینک آن معتبر نیست.';lobbyMsg(e.message);}};
async function checkRoom(){
  if(!code)return;
  try{
    const data=await parse(await fetch(`/api/rooms/${code}?init_data=${encodeURIComponent(initData)}`));
    $('roomStatus').textContent=`بازیکنان حاضر: ${data.count} از ۴`;
    renderRoom(data.players||[]);
    $('fillBots').classList.toggle('hidden',data.count<2||data.count>=4||!data.ready&&data.count<2);
    if(data.ready){stopPolling();game=await parse(await fetch(`/api/games/${data.game_id}?init_data=${encodeURIComponent(initData)}&player_id=${encodeURIComponent(me)}`));waitingRoom=false;showScreen('tableScreen');render();beginGameSequence();startPolling();}
  }catch(e){$('roomMessage').textContent=e.message;}
}
function renderRoom(players){const list=$('roomPlayers');list.innerHTML='';for(let i=0;i<4;i++){const item=document.createElement('div');item.className='room-player';item.textContent=players[i]||'در انتظار بازیکن';list.appendChild(item);}}
function startPolling(){if(poller)clearInterval(poller);poller=setInterval(refresh,1200);}
async function refresh(){if(!game)return;try{game=await parse(await fetch(`/api/games/${game.id}?init_data=${encodeURIComponent(initData)}&player_id=${encodeURIComponent(me)}`));render();}catch(e){if(e.message.includes('تمام شده')){msg('این بازی قبلاً تمام شده است.',true);stopPolling();}else if(!e.message.includes('پیدا نشد'))msg(e.message,true);}}
$('start').onclick=async()=>{try{game=await parse(await api(`/api/start`,{game_id:game.id}));render();msg(game.phase==='passing'?'مرحله برداشتن کارت آغاز شد.':'آمادگی تو ثبت شد؛ منتظر دیگران بمان.');}catch(e){msg(e.message,true);}};
$('endTurn').onclick=async()=>{try{game=await parse(await api('/api/end-turn',{game_id:game.id}));selected=[];render();msg('نوبتت تمام شد؛ نوبت بازیکن بعدی است.');}catch(e){msg(e.message,true);}};
$('back').onclick=async()=>{if(game){try{await api('/api/leave',{game_id:game.id});}catch{}}stopPolling();showScreen('lobby');};

function rank(card){return card.slice(0,-1);}function suit(card){return card.slice(-1);}
function render(){
  if(!game)return;
  const players=game.players||[];const self=players.find(p=>p.id===me);if(!self)return;
  const myIndex=players.findIndex(p=>p.id===me);
  const seatMap=[{id:0,index:myIndex},{id:1,index:(myIndex+1)%4},{id:2,index:(myIndex+2)%4},{id:3,index:(myIndex+3)%4}];
  seatMap.forEach(({id,index})=>{const p=players[index];const node=$(`seat-${id}`);if(!p)return;node.querySelector('.seat-name').textContent=p.name;
    const avatar=node.querySelector('.avatar');
    if(p.photo_url){avatar.style.backgroundImage=`url("${p.photo_url}")`;avatar.style.backgroundSize='cover';avatar.style.backgroundPosition='center';avatar.textContent='';}
    else{avatar.style.backgroundImage='';avatar.textContent=p.is_bot?'♟':(p.name||'ب').slice(0,1);}
    node.querySelector('.seat-count').textContent=p.eliminated?'مفلس':`${p.card_count} کارت`;node.querySelector('.seat-status').textContent=p.is_bot?'ربات':(p.online?'آنلاین':'آفلاین');node.classList.toggle('offline',!p.online&&!p.is_bot);node.classList.toggle('eliminated',p.eliminated);node.classList.toggle('active-turn',p.id===game.turn_player_id);});
  $('mycount').textContent=`${self.card_count} کارت`;
  $('phaseLabel').textContent=game.phase==='pairing'?'جفت‌کردن کارت‌ها':game.phase==='passing'?'مرحله برداشتن':'پایان بازی';
  const turn=players.find(p=>p.id===game.turn_player_id),source=players.find(p=>p.id===game.source_player_id);
  $('turnbar').textContent=game.phase==='pairing'?'جفت‌های خودت را انتخاب کن':game.phase==='passing'?(turn?.id===me?(game.turn_has_drawn?'کارت را بررسی کن و نوبت را تمام کن':`نوبت تو؛ از ${source?.name||'نفر سمت چپ'} کارت انتخاب کن`):`نوبت ${turn?.name||'—'} است`):'بازی تمام شد';
  $('start').classList.toggle('hidden',game.phase!=='pairing');$('start').textContent=self.ready?'آماده شدی؛ منتظر دیگران':'من جفت‌کردن را تمام کردم';$('start').disabled=!!self.ready||introActive;
  $('endTurn').classList.toggle('hidden',game.phase!=='passing'||turn?.id!==me||!game.turn_has_drawn);
  renderHand(self,source,turn);
  const pair=$('pairReveal');pair.innerHTML='';(game.last_pair||[]).forEach(card=>{const el=document.createElement('span');el.className='pair-card '+('♥♦'.includes(suit(card))?'red':'');el.textContent=card;pair.appendChild(el);});
  if(game.last_pair?.length)$('centerNotice').textContent=`جفت ${players.find(p=>p.id===game.pair_owner)?.name||''}`;else $('centerNotice').textContent='ماتکه دزدک';
  if(game.last_action?.text)$('actionFeed').textContent=game.last_action.text;
  if(game.private_card&&lastPrivateShown!==`${game.last_action?.actor_id}:${game.private_card}`){$('actionFeed').textContent+=` کارت دیده‌شده: ${game.private_card}`;lastPrivateShown=`${game.last_action?.actor_id}:${game.private_card}`;}
  renderReplaceButtons(players);
  if(game.phase==='finished'){
    $('results').classList.remove('hidden');
    const loser=players.find(p=>p.id===game.loser_id);
    const winners=(game.winner_order||[]).map(id=>players.find(p=>p.id===id)?.name).filter(Boolean);
    $('resultTitle').textContent=`♛ ${loser?.name||'بازیکن'} دزد بازی شد!`;
    $('resultDetails').textContent=winners.length?`برنده‌ها: ${winners.join('، ')}`:'نتیجه بازی ثبت شد.';
    stopPolling();
  }
}
function renderHand(self,source,turn){
  const hand=$('hand');hand.innerHTML='';
  (self.hand||[]).forEach(card=>{const el=document.createElement('button');const possible=(self.hand||[]).some(v=>v!==card&&rank(v)===rank(card));el.className='card '+('♥♦'.includes(suit(card))?'red ':'')+(selected.includes(card)?'selected ':'')+(game.phase==='pairing'&&!possible?'dim':'');el.innerHTML=`<span>${rank(card)}</span><span>${suit(card)}</span>`;el.onclick=()=>selectCard(card);hand.appendChild(el);});
  if(game.phase==='passing'&&turn?.id===me&&!game.turn_has_drawn&&source){const backs=document.createElement('div');backs.className='source-pick';for(let i=0;i<source.card_count;i++){const b=document.createElement('button');b.className='backcard';b.textContent='♛';b.title='انتخاب کارت پشت‌ورو';b.onclick=()=>draw(i);backs.appendChild(b);}hand.appendChild(backs);}
}
async function selectCard(card){
  const canPair=game.phase==='pairing'||(game.phase==='passing'&&game.turn_has_drawn);
  if(!canPair||introActive)return;
  selected=selected.includes(card)?selected.filter(x=>x!==card):[...selected,card];
  if(selected.length===2){const [a,b]=selected;try{game=await parse(await api('/api/pair',{game_id:game.id,card_a:a,card_b:b}));selected=[];msg('جفت روی میز نمایش داده شد.');}catch(e){selected=[];msg(e.message,true);}}
  render();
}
async function draw(index){try{const data=await parse(await api('/api/draw',{game_id:game.id,card_index:index}));game=data.game;selected=[];msg('کارت برداشته شد؛ کارت را بررسی کن و در صورت داشتن جفت، خودت انتخابش کن.');render();}catch(e){msg(e.message,true);}}
async function replaceBot(targetId){try{game=await parse(await api(`/api/replace-bot?target_id=${encodeURIComponent(targetId)}`,{game_id:game.id}));render();msg('جایگاه بازیکن آفلاین به ربات سپرده شد.');}catch(e){msg(e.message,true);}}
function renderReplaceButtons(players){const area=$('replaceArea');area.innerHTML='';players.forEach(p=>{if(p.id!==me&&!p.is_bot&&!p.online&&!p.eliminated){const b=document.createElement('button');b.textContent=`جایگزینی ${p.name} با ربات`;b.onclick=()=>replaceBot(p.id);area.appendChild(b);}});}
function animateDeal(){
  const layer=$('dealLayer');if(!layer||layer.dataset.played==='1')return;layer.dataset.played='1';
  const players=game?.players||[], myIndex=players.findIndex(p=>p.id===me), dealerIndex=players.findIndex(p=>p.id===game?.dealer_id);
  const dealerSeat=(dealerIndex-myIndex+4)%4;
  const seatTargets=[['50%','88%'],['12%','45%'],['50%','12%'],['88%','45%']];
  for(let i=0;i<51;i++){
    const card=document.createElement('span');card.className='deal-fly';
    const seat=(dealerSeat+i)%4, t=seatTargets[seat];
    card.style.setProperty('--x',t[0]);card.style.setProperty('--y',t[1]);
    card.style.setProperty('--delay',`${i*28}ms`);layer.appendChild(card);
    setTimeout(()=>card.remove(),2100+i*28);
  }
}

function beginGameSequence(){
  if(!game || introPlayedFor===game.id)return;
  introPlayedFor=game.id;introActive=true;
  const overlay=$('introOverlay');overlay.classList.remove('hidden');
  $('introText').textContent='ماتکه دزدک';
  $('introSub').textContent='آماده‌سازی میز؛ همه بازیکنان آماده باشند';
  let count=5;
  const timer=setInterval(()=>{
    count--;
    $('introSub').textContent=count>0?`آغاز بازی در ${count}...`:'۳';
    if(count<=0){
      clearInterval(timer);
      let n=3;
      const countdown=setInterval(()=>{
        $('introText').textContent=['۳','۲','۱'][3-n]||'شروع!';
        $('introSub').textContent='کارت‌ها در حال تقسیم هستند';
        n--;
        if(n<0){
          clearInterval(countdown);
          overlay.classList.add('hidden');
          introActive=false;
          animateDeal();
          render();
        }
      },750);
    }
  },1000);
}
$('settingsBack').onclick=()=>{
  if(!game)return;
  $('resumeBox').classList.remove('hidden');
  $('resumeText').textContent='بازی هنوز فعال است؛ برای ادامه، بازگشت به بازی قبلی را بزن.';
  showScreen('lobby');
};
$('resumeBtn').onclick=async()=>{
  if(game && game.phase!=='finished'){
    $('resumeBox').classList.add('hidden');showScreen('tableScreen');render();startPolling();return;
  }
  if(startParam){
    try{$('resumeText').textContent='در حال پیوستن به بازی...';await joinRoom(startParam);$('resumeBox').classList.add('hidden');}
    catch(e){$('resumeText').textContent='این بازی قبلاً تمام شده است یا لینک معتبر نیست.';lobbyMsg(e.message);}
  }
};
$('shareBot').onclick=()=>{
  const username=window.__BOT_USERNAME__||'';
  const link=username?`https://t.me/${username}`:'https://t.me/Lanat_Ba_To_Lanati';
  const share=`https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent('بازی ماتکه دزدک هراتی را امتحان کن!')}`;
  if(tg?.openTelegramLink)tg.openTelegramLink(share);else location.href=share;
};
$('restartGame').onclick=()=>{
  game=null;me=null;code='';inviteUrl='';selected=[];introPlayedFor='';stopPolling();
  $('results').classList.add('hidden');showScreen('lobby');$('create').click();
};
fetch('/api/config').then(r=>r.json()).then(c=>{window.__BOT_USERNAME__=c.bot_username||'';}).catch(()=>{});

if(startParam){showScreen('lobby');$('resumeBox').classList.remove('hidden');$('resumeText').textContent='دعوت بازی دریافت شد؛ برای ورود به میز، دکمه زیر را بزن.';}
