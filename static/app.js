const tg = window.Telegram?.WebApp;
tg?.ready(); tg?.expand();
let mode='friends', game=null, me=null, code='', inviteUrl='', selected=[], poller=null, roomPoller=null, waitingRoom=false, roomReady=false, lastPrivateShown='', isHost=false, introRunning=false;
let profileName='', profileAvatar='', profileIsNew=false, motionEnabled=true, menuThemeIndex=0, pendingInvite=false;
const $ = id => document.getElementById(id);
const initData = tg?.initData || '';
const startParam = tg?.initDataUnsafe?.start_param || new URLSearchParams(location.search).get('startapp') || '';
const api = (path, body, method='POST') => fetch(path, {method, headers:{'Content-Type':'application/json'}, body:body ? JSON.stringify({...body, init_data:initData}) : undefined});
async function parse(response){const data=await response.json();if(!response.ok)throw Error(data.detail||'خطا در ارتباط با سرور');return data;}
function msg(text, error=false){$('message').textContent=text||'';$('message').classList.toggle('error',error);}
function lobbyMsg(text){$('lobbyMessage').textContent=text||'';}
function stopPolling(){if(poller)clearInterval(poller);if(roomPoller)clearInterval(roomPoller);poller=roomPoller=null;}
const screenIds=['splashScreen','homeScreen','matkehMenuScreen','profileScreen','settingsScreen','aboutScreen','lobby','roomPanel','tableScreen'];
function showScreen(id){screenIds.forEach(x=>$(x)?.classList.toggle('hidden',x!==id));}
function goHome(){stopPolling();showScreen('homeScreen');updateResumeButton();}
function setMenuTheme(){menuThemeIndex=(Number(localStorage.getItem('cactucMenuTheme')||0)+1)%3;localStorage.setItem('cactucMenuTheme',String(menuThemeIndex));document.body.dataset.menuTheme=['violet','inferno','emerald'][menuThemeIndex];}
function updateResumeButton(){$('homeResume')?.classList.remove('hidden');}
async function loadProfile(){
  try{
    const data=await parse(await fetch(`/api/profile?init_data=${encodeURIComponent(initData)}`));
    profileName=data.is_new?'':(data.display_name||'');profileAvatar=data.avatar_data||'';profileIsNew=!!data.is_new;
    $('playerName').value=profileName;$('profileName').value=profileName;
    $('playerName').classList.toggle('hidden',!profileIsNew);$('playerNameLabel').classList.toggle('hidden',!profileIsNew);
    renderProfilePreview();
  }catch(e){profileName=tg?.initDataUnsafe?.user?.first_name||'';$('playerName').value=profileName;$('profileName').value=profileName;}
}
function renderProfilePreview(){const node=$('profilePreview');if(!node)return;node.textContent=profileAvatar?'':(Array.from(profileName||'؟')[0]||'؟');node.style.backgroundImage=profileAvatar?`url("${profileAvatar}")`:'';}
function openProfile(){ $('profileName').value=profileName;$('profileMessage').textContent=profileIsNew?'برای شروع، نام نمایشی خودت را ثبت کن.':'';renderProfilePreview();showScreen('profileScreen'); }
async function saveProfile(){
  const name=$('profileName').value.trim();if(!name){$('profileMessage').textContent='لطفاً یک نام وارد کن.';return;}
  try{const data=await parse(await api('/api/profile',{display_name:name,avatar_data:profileAvatar}));profileName=data.display_name;profileAvatar=data.avatar_data||'';profileIsNew=false;$('playerName').value=profileName;$('playerName').classList.add('hidden');$('playerNameLabel').classList.add('hidden');renderProfilePreview();$('profileMessage').textContent='پروفایل ذخیره شد.';if(pendingInvite){pendingInvite=false;await joinRoom(startParam);}else{setTimeout(()=>showScreen('homeScreen'),650);}}
  catch(e){$('profileMessage').textContent=e.message;}
}
$('profilePhoto').addEventListener('change',()=>{const file=$('profilePhoto').files?.[0];if(!file)return;if(!file.type.startsWith('image/')){$('profileMessage').textContent='یک تصویر معتبر انتخاب کن.';return;}const reader=new FileReader();reader.onload=()=>{const img=new Image();img.onload=()=>{const canvas=document.createElement('canvas');const size=256;canvas.width=size;canvas.height=size;const scale=Math.max(size/img.width,size/img.height);const w=img.width*scale,h=img.height*scale;canvas.getContext('2d').drawImage(img,(size-w)/2,(size-h)/2,w,h);profileAvatar=canvas.toDataURL('image/jpeg',.78);renderProfilePreview();};img.src=reader.result;};reader.readAsDataURL(file);});
$('saveProfile').onclick=saveProfile;
document.querySelectorAll('[data-gohome]').forEach(b=>b.onclick=goHome);
$('openMatkehMenu').onclick=()=>showScreen('matkehMenuScreen');
$('openHokm').onclick=()=>{location.href='/hokm';};
$('menuStart').onclick=()=>{showScreen('lobby');};
$('menuPractice').onclick=()=>createGame('bots');
$('menuProfile').onclick=openProfile;
$('menuSettings').onclick=()=>showScreen('settingsScreen');
$('menuAbout').onclick=()=>showScreen('aboutScreen');
$('changeMenuTheme').onclick=()=>{setMenuTheme();};
$('toggleMotion').onclick=()=>{motionEnabled=!motionEnabled;document.body.classList.toggle('motion-off',!motionEnabled);$('toggleMotion').textContent=`حرکت پس‌زمینه: ${motionEnabled?'روشن':'خاموش'}`;};
$('homeResumeBtn').onclick=async()=>{
  const button=$('homeResumeBtn');button.disabled=true;
  try{
    const data=await parse(await api('/api/resume',{}));
    me=data.you;code=data.code||'';game=data.game||null;
    if(code)localStorage.setItem('cactucLastRoom',code);
    if(data.waiting){
      waitingRoom=true;roomReady=false;
      inviteUrl=window.BOT_USERNAME?`https://t.me/${window.BOT_USERNAME.replace(/^@/,'')}?start=${code}`:'';
      showScreen('roomPanel');$('roomStatus').textContent='به اتاق بازی قبلی برگشتی.';
      await checkRoom();if(!roomPoller)roomPoller=setInterval(checkRoom,1500);
    }else{
      waitingRoom=false;roomReady=true;showScreen('tableScreen');render();startPolling();
    }
  }catch(e){$('homeMessage').textContent=e.message;}
  finally{button.disabled=false;}
};

document.querySelectorAll('.choice').forEach(button=>button.addEventListener('click',()=>{document.querySelectorAll('.choice').forEach(x=>x.classList.remove('active'));button.classList.add('active');mode=button.dataset.mode;}));
$('create').onclick=()=>createGame(mode);
async function createGame(selectedMode){
  mode=selectedMode;
  try{
    const name=profileName||$('playerName').value||'بازیکن';
    const data=await parse(await api('/api/games',{player_name:name,mode}));
    me=data.you;code=data.code||'';inviteUrl=data.invite_url||'';game=data.game;waitingRoom=!!data.waiting;roomReady=!waitingRoom;
    if(waitingRoom){localStorage.setItem('cactucLastRoom',code);showScreen('roomPanel');$('roomStatus').textContent='میز ساخته شد؛ دوستانت را دعوت کن.';renderRoom([{name:name,is_bot:false,is_host:true}]);$('fillBots').classList.add('hidden');checkRoom();roomPoller=setInterval(checkRoom,1500);}
    else{localStorage.removeItem('cactucLastRoom');showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();msg('جفت‌های هم‌رتبه را خودت انتخاب کن.');}
  }catch(e){lobbyMsg(e.message);}
}
async function joinRoom(joinCode){
  const data=await parse(await api('/api/join',{code:joinCode}));
  me=data.you;code=data.code||joinCode;localStorage.setItem('cactucLastRoom',code);game=data.game||null;waitingRoom=!!data.waiting;roomReady=!waitingRoom;
  if(waitingRoom){showScreen('roomPanel');$('roomStatus').textContent='وارد اتاق شدی؛ صندلی تو رزرو شد.';await checkRoom();if(!roomPoller)roomPoller=setInterval(checkRoom,1500);return;}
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
$('fillBots').onclick=async()=>{try{const data=await parse(await api(`/api/rooms/${code}/fill-bots`,{}));game=data.game;me=data.you;waitingRoom=false;roomReady=true;showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();msg('صندلی‌های خالی با ربات تکمیل شدند.');}catch(e){$('roomMessage').textContent=e.message;}};
$('startHumans').onclick=async()=>{try{const data=await parse(await api(`/api/rooms/${code}/start`,{}));game=data.game;me=data.you;waitingRoom=false;roomReady=true;showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();}catch(e){$('roomMessage').textContent=e.message;}};
$('cancelRoom').onclick=goHome;
$('resumeBtn').onclick=async()=>{try{$('resumeText').textContent='در حال بررسی بازی قبلی...';await joinRoom(startParam||localStorage.getItem('cactucLastRoom'));$('resumeBox').classList.add('hidden');}catch(e){$('resumeText').textContent='این بازی قبلاً تمام شده است یا لینک آن معتبر نیست.';lobbyMsg(e.message);}};
async function checkRoom(){
  if(!code)return;
  try{
    const data=await parse(await fetch(`/api/rooms/${code}?init_data=${encodeURIComponent(initData)}`));
    isHost=!!data.is_host;$('shareInvite').classList.toggle('hidden',!isHost);$('copyInvite').classList.toggle('hidden',!isHost);$('roomStatus').textContent=`بازیکنان حاضر: ${data.count} از ۴`;
    renderRoom(data.players||[]);
    $('startHumans').classList.toggle('hidden',!data.can_start_humans);
    $('fillBots').classList.toggle('hidden',!data.can_start_bots);
    if(data.started){stopPolling();game=await parse(await fetch(`/api/games/${data.game_id}?init_data=${encodeURIComponent(initData)}&player_id=${encodeURIComponent(me)}`));waitingRoom=false;showScreen('tableScreen');render();await playStartSequence(game.deal_started_at);startPolling();}
  }catch(e){$('roomMessage').textContent=e.message;}
}
function renderRoom(players){
  const list=$('roomPlayers');list.innerHTML='';
  for(let i=0;i<4;i++){
    const p=players[i];const item=document.createElement('div');item.className='room-player'+(p?.is_bot?' bot-seat':'')+(p?' occupied':'');
    const avatar=document.createElement('span');avatar.className='room-seat-avatar';avatar.textContent=p?(p.is_bot?'♟':(Array.from(p.name||'؟')[0]||'؟')):'＋';
    const info=document.createElement('span');info.className='room-seat-info';const name=document.createElement('b');name.textContent=p?(p.name||'بازیکن'):'در انتظار بازیکن';const status=document.createElement('small');status.textContent=p?(p.is_bot?'ربات':(p.is_host?'میزبان':'بازیکن حاضر')):'صندلی خالی';info.append(name,status);const num=document.createElement('em');num.textContent=`${i+1}`;item.append(num,avatar,info);list.appendChild(item);
  }
}
function startPolling(){if(poller)clearInterval(poller);poller=setInterval(refresh,1200);}
async function refresh(){if(!game)return;try{game=await parse(await fetch(`/api/games/${game.id}?init_data=${encodeURIComponent(initData)}&player_id=${encodeURIComponent(me)}`));render();}catch(e){if(e.message.includes('تمام شده')){msg('این بازی قبلاً تمام شده است.',true);stopPolling();}else if(!e.message.includes('پیدا نشد'))msg(e.message,true);}}
async function markReady(){try{game=await parse(await api(`/api/start`,{game_id:game.id}));render();msg(game.phase==='passing'?'مرحله برداشتن کارت آغاز شد.':'آمادگی تو ثبت شد؛ منتظر دیگران بمان.');}catch(e){msg(e.message,true);}}
$('start').onclick=markReady;
$('endTurn').onclick=async()=>{try{game=await parse(await api('/api/end-turn',{game_id:game.id}));selected=[];render();msg('نوبتت تمام شد؛ نوبت بازیکن بعدی است.');}catch(e){msg(e.message,true);}};
$('back').onclick=goHome;

async function boot(){
  setMenuTheme();
  await loadProfile();
  updateResumeButton();
  if(startParam.startsWith('hokm_')){location.href='/hokm?code='+encodeURIComponent(startParam.slice(5));return;}
  pendingInvite=!!(startParam && localStorage.getItem('cactucLastRoom')!==startParam);
  setTimeout(async()=>{
    if(profileIsNew){openProfile();$('profileMessage').textContent='برای اولین ورود، نام نمایشی خودت را انتخاب کن.';}
    else if(pendingInvite){pendingInvite=false;try{await joinRoom(startParam);}catch(e){showScreen('homeScreen');$('homeMessage').textContent=e.message;updateResumeButton();}}
    else{showScreen('homeScreen');updateResumeButton();}
  },5000);
  fetch('/api/config').then(r=>r.json()).then(c=>{window.BOT_USERNAME=c.bot_username||'';}).catch(()=>{});
}
boot();

function rank(card){return card.slice(0,-1);}function suit(card){return card.slice(-1);}
function render(){
  if(!game)return;
  const players=game.players||[];const self=players.find(p=>p.id===me);if(!self)return;
  document.body.dataset.theme=game.theme||'purple';document.body.dataset.cardTheme=game.card_theme||'classic';
  $('themePanel').classList.toggle('host-theme',game.created_by===Number(tg?.initDataUnsafe?.user?.id));$('themeToggle').classList.toggle('hidden',game.created_by!==Number(tg?.initDataUnsafe?.user?.id));
  const myIndex=players.findIndex(p=>p.id===me);
  const seatMap=[{id:0,index:myIndex},{id:1,index:(myIndex+1)%4},{id:2,index:(myIndex+2)%4},{id:3,index:(myIndex+3)%4}];
  seatMap.forEach(({id,index})=>{const p=players[index];const node=$(`seat-${id}`);if(!p)return;node.querySelector('.seat-name').textContent=p.name;node.querySelector('.seat-count').textContent=p.eliminated?'مفلس':`${p.card_count} کارت`;node.querySelector('.seat-status').textContent=p.is_bot?'ربات':(p.online?'آنلاین':'آفلاین');const readyBtn=node.querySelector('.seat-ready');readyBtn.textContent=p.ready?'منتظرم':(game.phase==='pairing'&&p.id!==game.turn_player_id?'منتظر نوبت':'جفت کردم');readyBtn.classList.toggle('is-ready',!!p.ready);readyBtn.disabled=game.phase!=='pairing'||p.id!==me||p.id!==game.turn_player_id||!!p.ready||p.eliminated;readyBtn.onclick=()=>{if(p.id===me&&p.id===game.turn_player_id&&!p.ready)markReady();};const avatar=node.querySelector('.avatar');avatar.textContent=p.is_bot?'🤖':(Array.from((p.name||'؟').trim())[0]||'؟');avatar.setAttribute('aria-label',p.is_bot?'ربات':p.name);node.classList.toggle('offline',!p.online&&!p.is_bot);node.classList.toggle('eliminated',p.eliminated);node.classList.toggle('active-turn',p.id===game.turn_player_id);});
  $('mycount').textContent=`${self.card_count} کارت`;
  $('phaseLabel').textContent=game.phase==='pairing'?'جفت‌کردن کارت‌ها':game.phase==='passing'?'مرحله برداشتن':'پایان بازی';
  const turn=players.find(p=>p.id===game.turn_player_id),source=players.find(p=>p.id===game.source_player_id);
  $('turnbar').textContent=game.phase==='pairing'?(turn?.id===me?'نوبت تو؛ جفت‌ها را انتخاب کن و سپس جفت کردم را بزن':`نوبت ${turn?.name||'—'} برای جفت‌کردن است`):game.phase==='passing'?(turn?.id===me?(game.turn_has_drawn?'کارت را بررسی کن و نوبت را تمام کن':`نوبت تو؛ از ${source?.name||'نفر سمت چپ'} کارت انتخاب کن`):`نوبت ${turn?.name||'—'} است`):'بازی تمام شد';
  $('start').classList.toggle('hidden',game.phase!=='pairing');$('start').textContent=self.ready?'منتظرم':(turn?.id===me?'جفت کردم':'منتظر نوبت');$('start').disabled=game.phase!=='pairing'||turn?.id!==me||!!self.ready;
  $('endTurn').classList.toggle('hidden',game.phase!=='passing'||turn?.id!==me||!game.turn_has_drawn);$('endTurn').textContent='پایان نوبت';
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
  (self.hand||[]).forEach(card=>{const el=document.createElement('button');const possible=(self.hand||[]).some(v=>v!==card&&rank(v)===rank(card));el.className='card '+('♥♦'.includes(suit(card))?'red ':'')+(selected.includes(card)?'selected ':'')+(game.phase==='pairing'&&!possible?'dim':'');el.innerHTML=`<span class="card-rank">${rank(card)}</span><span class="card-cactus" aria-hidden="true">🌵</span><span class="card-suit">${suit(card)}</span>`;el.onclick=()=>selectCard(card);hand.appendChild(el);});
  if(game.phase==='passing'&&turn?.id===me&&!game.turn_has_drawn&&source){const backs=document.createElement('div');backs.className='source-pick';for(let i=0;i<source.card_count;i++){const b=document.createElement('button');b.className='backcard';b.textContent='♛';b.title='انتخاب کارت پشت‌ورو';b.onclick=()=>draw(i);backs.appendChild(b);}hand.appendChild(backs);}
}
async function selectCard(card){
  const canPair=(game.phase==='pairing'&&game.turn_player_id===me)||(game.phase==='passing'&&game.turn_player_id===me&&game.turn_has_drawn);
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
  const welcome=$('introText'), countdown=$('introCountdown');
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const total=8; // سه ثانیه خوش‌آمدگویی + پنج ثانیه اجرای سینمایی و شمارش
  const elapsed=startedAt?Math.max(0,(Date.now()/1000-startedAt)):0;
  const end=Date.now()+Math.max(0,(total-elapsed)*1000);
  layer.classList.remove('hidden','intro-cinema');
  countdown?.classList.add('hidden');
  if(welcome){
    welcome.innerHTML='به ماتکه دزدک خوش آمدید<br><span>آماده یک رقابت دوستانه باشید!</span>';
    welcome.classList.remove('intro-pop');void welcome.offsetWidth;welcome.classList.add('intro-pop');
  }
  const welcomeRemaining=Math.max(0,3000-elapsed*1000);
  if(welcomeRemaining)await sleep(welcomeRemaining);
  if(Date.now()<end){
    layer.classList.add('intro-cinema');
    welcome?.classList.add('hidden');
    countdown?.classList.remove('hidden');
    const countdownStart=Date.now()-Math.max(0,elapsed*1000-3000);
    for(const [number,at] of [['۳',0],['۲',1667],['۱',3334]]){
      const wait=Math.max(0,at-(Date.now()-countdownStart));
      if(wait)await sleep(wait);
      if(Date.now()>=end)break;
      if(countdown){
        countdown.textContent=number;
        countdown.classList.remove('count-pop');void countdown.offsetWidth;countdown.classList.add('count-pop');
      }
    }
  }
  const remaining=end-Date.now();if(remaining>0)await sleep(remaining);
  layer.classList.add('hidden');
  layer.classList.remove('intro-cinema');
  welcome?.classList.remove('hidden');
  countdown?.classList.add('hidden');
  animateDeal();
  introRunning=false;
}

function animateDeal(){
  const layer=$('dealLayer');if(!layer||layer.dataset.played==='1')return;layer.dataset.played='1';
  const targets=[['50%','12%'],['12%','45%'],['50%','86%'],['88%','45%']];
  for(let i=0;i<51;i++){const card=document.createElement('span');card.className='deal-fly';const t=targets[i%4];card.style.setProperty('--x',t[0]);card.style.setProperty('--y',t[1]);card.style.setProperty('--delay',`${i*22}ms`);layer.appendChild(card);setTimeout(()=>card.remove(),1900+i*22);}
}
fetch('/api/config').then(r=>r.json()).then(c=>{window.BOT_USERNAME=c.bot_username||'';}).catch(()=>{});
if(startParam){showScreen('lobby');$('resumeBox').classList.remove('hidden');$('resumeText').textContent='برای برگشت به مسابقه‌ای که از آن خارج شدی، دکمه زیر را بزن.';}
