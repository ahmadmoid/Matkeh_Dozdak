const tg = window.Telegram?.WebApp;
tg?.ready(); tg?.expand();
let mode='friends', game=null, me=null, code='', inviteUrl='', selected=[], poller=null, roomPoller=null, waitingRoom=false, roomReady=false, lastPrivateShown='', isHost=false, introRunning=false;
const $ = id => document.getElementById(id);
const initData = tg?.initData || '';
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
    const data=await parse(await api('/api/games',{player_name:$('playerName').value||'بازیکن',mode}));
    me=data.you;code=data.code||'';inviteUrl=data.invite_url||'';game=data.game;waitingRoom=!!data.waiting;roomReady=!waitingRoom;
    if(waitingRoom){showScreen('roomPanel');$('roomStatus').textContent='اتاق ساخته شد؛ لینک را برای دوستت بفرست.';renderRoom([$('playerName').value||'شما']);$('fillBots').classList.add('hidden');roomPoller=setInterval(checkRoom,1500);}
    else{showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();msg('جفت‌های هم‌رتبه را خودت انتخاب کن.');}
  }catch(e){lobbyMsg(e.message);}
};
async function joinRoom(joinCode){
  const data=await parse(await api('/api/join',{code:joinCode}));
  me=data.you;code=data.code||joinCode;game=data.game||null;waitingRoom=!!data.waiting;roomReady=!waitingRoom;
  if(waitingRoom){showScreen('roomPanel');$('roomStatus').textContent='وارد اتاق شدی؛ روی صندلی منتظر شروع میزبان هستی.';roomPoller=setInterval(checkRoom,1500);return;}
  showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();
}
$('shareInvite').onclick=shareInvite;
$('copyInvite').onclick=async()=>{if(!inviteUrl){$('roomMessage').textContent='لینک دعوت هنوز آماده نیست.';return;}try{await navigator.clipboard.writeText(inviteUrl);$('roomMessage').textContent='لینک دعوت کپی شد.';}catch{shareInvite();}};
function shareInvite(){
  if(!inviteUrl){$('roomMessage').textContent='لینک دعوت آماده نیست.';return;}
  const text='برای بازی ماتکه دزدک هراتی به من بپیوند!';
  const share=`https://t.me/share/url?url=${encodeURIComponent(inviteUrl)}&text=${encodeURIComponent(text)}`;
  if(tg?.openTelegramLink)tg.openTelegramLink(share);else if(navigator.share)navigator.share({title:'ماتکه دزدک',text,url:inviteUrl}).catch(()=>{});else location.href=share;
}
$('fillBots').onclick=async()=>{try{const data=await parse(await api(`/api/rooms/${code}/fill-bots`,{}));game=data.game;me=data.you;waitingRoom=false;roomReady=true;showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();msg('بازی با دو ربات آغاز شد.');}catch(e){$('roomMessage').textContent=e.message;}};
$('startHumans').onclick=async()=>{try{const data=await parse(await api(`/api/rooms/${code}/start`,{}));game=data.game;me=data.you;waitingRoom=false;roomReady=true;showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();}catch(e){$('roomMessage').textContent=e.message;}};
$('cancelRoom').onclick=()=>{stopPolling();showScreen('lobby');};
$('resumeBtn').onclick=async()=>{try{$('resumeText').textContent='در حال بررسی بازی قبلی...';await joinRoom(startParam);$('resumeBox').classList.add('hidden');}catch(e){$('resumeText').textContent='این بازی قبلاً تمام شده است یا لینک آن معتبر نیست.';lobbyMsg(e.message);}};
async function checkRoom(){
  if(!code)return;
  try{
    const data=await parse(await fetch(`/api/rooms/${code}?init_data=${encodeURIComponent(initData)}`));
    isHost=!!data.is_host;
    $('roomStatus').textContent=`بازیکنان حاضر: ${data.count} از ۴`;
    renderRoom(data.players||[]);
    $('startHumans').classList.toggle('hidden',!data.can_start_humans);
    $('fillBots').classList.toggle('hidden',!data.can_start_bots);
    if(data.started){
      stopPolling();
      game=await parse(await fetch(`/api/games/${data.game_id}?init_data=${encodeURIComponent(initData)}&player_id=${encodeURIComponent(me)}`));
      waitingRoom=false;showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();
    }
  }catch(e){$('roomMessage').textContent=e.message;}
}
function renderRoom(players){const list=$('roomPlayers');list.innerHTML='';for(let i=0;i<4;i++){const item=document.createElement('div');item.className='room-player';item.textContent=players[i]||'در انتظار بازیکن';list.appendChild(item);}}
function startPolling(){if(poller)clearInterval(poller);poller=setInterval(refresh,1200);}
async function refresh(){if(!game)return;try{game=await parse(await fetch(`/api/games/${game.id}?init_data=${encodeURIComponent(initData)}&player_id=${encodeURIComponent(me)}`));render();}catch(e){if(e.message.includes('تمام شده')){msg('این بازی قبلاً تمام شده است.',true);stopPolling();}else if(!e.message.includes('پیدا نشد'))msg(e.message,true);}}
$('start').onclick=async()=>{try{game=await parse(await api(`/api/start`,{game_id:game.id}));render();msg(game.phase==='passing'?'مرحله برداشتن کارت آغاز شد.':'آمادگی تو ثبت شد؛ منتظر دیگران بمان.');}catch(e){msg(e.message,true);}};
$('endTurn').onclick=async()=>{try{game=await parse(await api('/api/end-turn',{game_id:game.id}));selected=[];render();msg('نوبتت تمام شد؛ نوبت بازیکن بعدی است.');}catch(e){msg(e.message,true);}};
$('back').onclick=()=>{stopPolling();showScreen('lobby');};

function rank(card){return card.slice(0,-1);}function suit(card){return card.slice(-1);}
function render(){
  if(!game)return;
  const players=game.players||[];const self=players.find(p=>p.id===me);if(!self)return;
  document.body.dataset.theme=game.theme||'purple';document.body.dataset.cardTheme=game.card_theme||'classic';
  $('themePanel').classList.toggle('host-theme',game.created_by===Number(tg?.initDataUnsafe?.user?.id));$('themeToggle').classList.toggle('hidden',game.created_by!==Number(tg?.initDataUnsafe?.user?.id));
  const myIndex=players.findIndex(p=>p.id===me);
  const seatMap=[{id:0,index:myIndex},{id:1,index:(myIndex+1)%4},{id:2,index:(myIndex+2)%4},{id:3,index:(myIndex+3)%4}];
  seatMap.forEach(({id,index})=>{const p=players[index];const node=$(`seat-${id}`);if(!p)return;node.querySelector('.seat-name').textContent=p.name;node.querySelector('.seat-count').textContent=p.eliminated?'مفلس':`${p.card_count} کارت`;node.querySelector('.seat-status').textContent=p.is_bot?'ربات':(p.online?'آنلاین':'آفلاین');const avatar=node.querySelector('.avatar');avatar.textContent=p.is_bot?'🤖':(Array.from((p.name||'؟').trim())[0]||'؟');avatar.setAttribute('aria-label',p.is_bot?'ربات':p.name);node.classList.toggle('offline',!p.online&&!p.is_bot);node.classList.toggle('eliminated',p.eliminated);node.classList.toggle('active-turn',p.id===game.turn_player_id);});
  $('mycount').textContent=`${self.card_count} کارت`;
  $('phaseLabel').textContent=game.phase==='pairing'?'جفت‌کردن کارت‌ها':game.phase==='passing'?'مرحله برداشتن':'پایان بازی';
  const turn=players.find(p=>p.id===game.turn_player_id),source=players.find(p=>p.id===game.source_player_id);
  $('turnbar').textContent=game.phase==='pairing'?'جفت‌های خودت را انتخاب کن':game.phase==='passing'?(turn?.id===me?(game.turn_has_drawn?'کارت را بررسی کن و نوبت را تمام کن':`نوبت تو؛ از ${source?.name||'نفر سمت چپ'} کارت انتخاب کن`):`نوبت ${turn?.name||'—'} است`):'بازی تمام شد';
  $('start').classList.toggle('hidden',game.phase!=='pairing');$('start').textContent=self.ready?'آماده شدی؛ منتظر دیگران':'من جفت‌کردن را تمام کردم';$('start').disabled=!!self.ready;
  $('endTurn').classList.toggle('hidden',game.phase!=='passing'||turn?.id!==me||!game.turn_has_drawn);
  renderHand(self,source,turn);
  const pair=$('pairReveal');pair.innerHTML='';(game.last_pair||[]).forEach(card=>{const el=document.createElement('span');el.className='pair-card '+('♥♦'.includes(suit(card))?'red':'');el.textContent=card;pair.appendChild(el);});
  if(game.last_pair?.length)$('centerNotice').textContent=`جفت ${players.find(p=>p.id===game.pair_owner)?.name||''}`;else $('centerNotice').textContent='ماتکه دزدک';
  if(game.last_action?.text)$('actionFeed').textContent=game.last_action.text;
  if(game.private_card&&lastPrivateShown!==`${game.last_action?.actor_id}:${game.private_card}`){$('actionFeed').textContent+=` کارت دیده‌شده: ${game.private_card}`;lastPrivateShown=`${game.last_action?.actor_id}:${game.private_card}`;}
  renderReplaceButtons(players);
  if(game.phase==='finished'){renderResults(players);$('results').classList.remove('hidden');$('restartGame').classList.toggle('hidden',game.created_by!==Number(tg?.initDataUnsafe?.user?.id));}else{$('results').classList.add('hidden');}
}
function renderResults(players){
  const area=$('resultPlayers');area.innerHTML='';
  const loser=players.find(p=>p.id===game.loser_id);
  const winners=(game.winner_order||[]).map(id=>players.find(p=>p.id===id)).filter(Boolean);
  winners.forEach(p=>{const card=document.createElement('div');card.className='result-person winner';const avatar=document.createElement('div');avatar.className='result-avatar';avatar.textContent='👑';const name=document.createElement('b');name.textContent=p.name;card.append(avatar,name);area.append(card);});
  if(loser){const card=document.createElement('div');card.className='result-person loser';const avatar=document.createElement('div');avatar.className='result-avatar';avatar.textContent='😢';const name=document.createElement('b');name.textContent=loser.name;const tag=document.createElement('small');tag.textContent='دزد بازی';card.append(avatar,name,tag);area.append(card);}
}
$('themeToggle').onclick=()=>$('themePanel').classList.toggle('hidden');
document.querySelectorAll('[data-theme]').forEach(b=>b.addEventListener('click',async()=>{if(!game)return;try{game=await parse(await api('/api/theme',{game_id:game.id,theme:b.dataset.theme,card_theme:game.card_theme||'classic'}));render();}catch(e){msg(e.message,true);}}));
document.querySelectorAll('[data-card-theme]').forEach(b=>b.addEventListener('click',async()=>{if(!game)return;try{game=await parse(await api('/api/theme',{game_id:game.id,theme:game.theme||'green',card_theme:b.dataset.cardTheme}));render();}catch(e){msg(e.message,true);}}));
$('shareBot').onclick=()=>{const username=window.BOT_USERNAME||'MatkehDozdakBot';const url=`https://t.me/${username}`;if(tg?.openTelegramLink)tg.openTelegramLink(url);else location.href=url;};
$('creatorLink').onclick=()=>{if(tg?.openTelegramLink)tg.openTelegramLink('https://t.me/Lanat_Ba_To_Lanati');else location.href='https://t.me/Lanat_Ba_To_Lanati';};
$('restartGame').onclick=async()=>{try{game=await parse(await api('/api/restart',{game_id:game.id}));$('results').classList.add('hidden');render();await playStartSequence(game.deal_started_at);startPolling();}catch(e){msg(e.message,true);}};
function renderHand(self,source,turn){
  const hand=$('hand');hand.innerHTML='';
  (self.hand||[]).forEach(card=>{const el=document.createElement('button');const possible=(self.hand||[]).some(v=>v!==card&&rank(v)===rank(card));el.className='card '+('♥♦'.includes(suit(card))?'red ':'')+(selected.includes(card)?'selected ':'')+(game.phase==='pairing'&&!possible?'dim':'');el.innerHTML=`<span>${rank(card)}</span><span>${suit(card)}</span>`;el.onclick=()=>selectCard(card);hand.appendChild(el);});
  if(game.phase==='passing'&&turn?.id===me&&!game.turn_has_drawn&&source){const backs=document.createElement('div');backs.className='source-pick';for(let i=0;i<source.card_count;i++){const b=document.createElement('button');b.className='backcard';b.textContent='♛';b.title='انتخاب کارت پشت‌ورو';b.onclick=()=>draw(i);backs.appendChild(b);}hand.appendChild(backs);}
}
async function selectCard(card){
  const canPair=game.phase==='pairing'||(game.phase==='passing'&&game.turn_has_drawn);
  if(!canPair)return;
  selected=selected.includes(card)?selected.filter(x=>x!==card):[...selected,card];
  if(selected.length===2){const [a,b]=selected;try{game=await parse(await api('/api/pair',{game_id:game.id,card_a:a,card_b:b}));selected=[];msg('جفت روی میز نمایش داده شد.');}catch(e){selected=[];msg(e.message,true);}}
  render();
}
async function draw(index){try{const data=await parse(await api('/api/draw',{game_id:game.id,card_index:index}));game=data.game;selected=[];msg('کارت برداشته شد؛ کارت را بررسی کن و در صورت داشتن جفت، خودت انتخابش کن.');render();}catch(e){msg(e.message,true);}}
async function replaceBot(targetId){try{game=await parse(await api(`/api/replace-bot?target_id=${encodeURIComponent(targetId)}`,{game_id:game.id}));render();msg('جایگاه بازیکن آفلاین به ربات سپرده شد.');}catch(e){msg(e.message,true);}}
function renderReplaceButtons(players){const area=$('replaceArea');area.innerHTML='';players.forEach(p=>{if(p.id!==me&&!p.is_bot&&!p.online&&!p.eliminated){const b=document.createElement('button');b.textContent=`جایگزینی ${p.name} با ربات`;b.onclick=()=>replaceBot(p.id);area.appendChild(b);}});}
async function playStartSequence(startedAt){
  if(introRunning)return;
  introRunning=true;
  const layer=$('introLayer');
  if(!layer){animateDeal();introRunning=false;return;}
  layer.classList.remove('hidden');
  const total=8.0, elapsed=startedAt?Math.max(0,(Date.now()/1000-startedAt)):0;
  const steps=[{t:0,text:'ماتکه دزدک'},{t:5,text:'۳'},{t:6,text:'۲'},{t:7,text:'۱'}];
  const end=Date.now()+Math.max(0,(total-elapsed)*1000);
  for(const step of steps){
    const wait=Math.max(0,step.t-elapsed);
    if(wait>0)await new Promise(r=>setTimeout(r,wait*1000));
    if(Date.now()>end)break;
    $('introText').textContent=step.text;
    $('introText').classList.remove('intro-pop');void $('introText').offsetWidth;$('introText').classList.add('intro-pop');
  }
  const remaining=end-Date.now();if(remaining>0)await new Promise(r=>setTimeout(r,remaining));
  layer.classList.add('hidden');animateDeal();introRunning=false;
}

function animateDeal(){
  const layer=$('dealLayer');if(!layer||layer.dataset.played==='1')return;layer.dataset.played='1';
  const targets=[['50%','12%'],['12%','45%'],['50%','86%'],['88%','45%']];
  for(let i=0;i<51;i++){const card=document.createElement('span');card.className='deal-fly';const t=targets[i%4];card.style.setProperty('--x',t[0]);card.style.setProperty('--y',t[1]);card.style.setProperty('--delay',`${i*22}ms`);layer.appendChild(card);setTimeout(()=>card.remove(),1900+i*22);}
}
fetch('/api/config').then(r=>r.json()).then(c=>{window.BOT_USERNAME=c.bot_username||'';}).catch(()=>{});
if(startParam){showScreen('lobby');$('resumeBox').classList.remove('hidden');$('resumeText').textContent='برای برگشت به مسابقه‌ای که از آن خارج شدی، دکمه زیر را بزن.';}
