const META={gold:['Gold','var(--gold)'],silver:['Silver','var(--silver)'],platinum:['Platinum','var(--plat)'],palladium:['Palladium','var(--pall)'],paper:['Numismatic','var(--paper)'],stock:['Private stock','var(--stock)'],crypto:['Crypto','var(--crypto)']};
const $=id=>document.getElementById(id);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let priv=false;try{priv=localStorage.getItem('vault-priv')==='1'}catch(e){}
const MASK='$••••';
const usd=n=>priv?MASK:n.toLocaleString('en-US',{style:'currency',currency:'USD',maximumFractionDigits:0});
const fmtSpot=n=>Number(n).toLocaleString('en-US',{style:'currency',currency:'USD'});
const usd2=n=>priv?MASK:n.toLocaleString('en-US',{style:'currency',currency:'USD'});
let spot={gold:4000,silver:48,platinum:1600,palladium:1400};
let items=[];
const GRADES=['G4','VG8','F12','VF20','XF40','AU50','AU55','AU58','MS60','MS62','MS63','MS64','MS65'];
const COINS=[['Morgan dollar',0.7734],['Peace dollar',0.7734],['Trade dollar',0.7875],['Eisenhower dollar (1971-76, 40% silver)',0.3162],
 ['Barber dime',0.07234],['Mercury dime',0.07234],['Roosevelt dime (1946-64)',0.07234],
 ['Barber quarter',0.18084],['Standing Liberty quarter',0.18084],['Washington quarter (1932-64)',0.18084],
 ['Barber half dollar',0.36169],['Walking Liberty half',0.36169],['Franklin half dollar',0.36169],['Kennedy half dollar (1964)',0.36169],['Kennedy half dollar (1965-70, 40% silver)',0.1479],
 ['Liberty Head V nickel',0],['Jefferson war nickel (1942-45, 35% silver)',0.05626],['Other silver coin',0],['Other (no silver)',0]];
const CTYPES=COINS.filter(c=>!/^Other/.test(c[0])).map(c=>c[0]);
let gp={};
let tab='all',filterMetal='all',typeImg={};
const ymOf=s=>{const m=String(s||'').trim().match(/^(\d{4})\s*[-\/ ]?\s*([A-Za-z]{1,2})?$/);return m?[m[1],(m[2]||'').toUpperCase()]:null};
/* Password managers should only offer to fill the sign-in and password fields, not search or key boxes. */
function quietPM(root){(root||document).querySelectorAll('input:not([id^="au"]):not(#user):not(#pass):not(#pass2)').forEach(i=>{
  i.setAttribute('data-bwignore','true');i.setAttribute('data-lpignore','true');i.setAttribute('data-1p-ignore','true');i.setAttribute('data-form-type','other');if(!i.hasAttribute('autocomplete'))i.setAttribute('autocomplete','off')})}
quietPM();
/* Keep password boxes out of the page unless one is on screen, so password managers do not mistake the page for a login form. */
const clearBoxes=()=>['spui','numui','cryui','updui','authui','lockui'].forEach(id=>{$(id).innerHTML=''});
$('ddlg').addEventListener('close',clearBoxes);
/* server connection */
const SRCN={goldapicom:'gold-api.com',metalcharts:'MetalCharts',metalpriceapi:'MetalpriceAPI',goldapi:'GoldAPI',custom:'your custom source'};
let authInfo={mode:'none',username:''};
let mmData=null,mmSig='',mmLoading=false,mmPend=null,mmTimer=null,mmErr='';
let rev=0,ver='',settings={images_policy:'all',numista:{}},spotInfo=null,spotTs=null,canUpdate=false,spMsg='';
let snap=new Map(),gpSnap='{}',tiSnap='{}',inflight=0,pending=Promise.resolve(),retryT=null,polling=false;
async function api(method,path,body){
  const o={method,headers:{'X-SV':'1'},credentials:'same-origin'};
  if(body instanceof Blob){o.body=body;o.headers['Content-Type']=body.type||'image/jpeg'}
  else if(body!==undefined){o.body=JSON.stringify(body);o.headers['Content-Type']='application/json'}
  let r;try{r=await fetch(path,o)}catch(e){throw new Error('Cannot reach the server.')}
  let j=null;try{j=await r.json()}catch(e){}
  if(r.status===401){location.href='/signin.html';throw new Error('Sign in required.')}
  if(!r.ok)throw new Error((j&&j.error)||'The server answered '+r.status+'.');
  return j;
}
const snapOf=()=>new Map(items.map(i=>[i.id,JSON.stringify(i)]));
function dirty(){if(inflight)return true;const c=snapOf();if(c.size!==snap.size)return true;for(const[k,v]of c)if(snap.get(k)!==v)return true;return JSON.stringify(gp)!==gpSnap||JSON.stringify(typeImg)!==tiSnap}
function showSaveErr(m){let b=document.getElementById('saveerr');if(!m){if(b)b.remove();return}
  if(!b){b=document.createElement('div');b.id='saveerr';b.setAttribute('role','alert');document.body.appendChild(b)}
  b.textContent='Your last change was not saved ('+m+'). Trying again.'}
/* Sends only what changed since the last successful save, in order. */
function save(){
  const cur=snapOf(),g=JSON.stringify(gp),t=JSON.stringify(typeImg);
  const up=items.filter(i=>snap.get(i.id)!==cur.get(i.id)),del=[...snap.keys()].filter(id=>!cur.has(id));
  if(!up.length&&!del.length&&g===gpSnap&&t===tiSnap)return true;
  const body={upsert:up,delete:del};if(g!==gpSnap)body.gp=gp;if(t!==tiSnap)body.typeImg=typeImg;
  const prev=[snap,gpSnap,tiSnap];snap=cur;gpSnap=g;tiSnap=t;inflight++;
  pending=pending.then(()=>api('POST','/api/sync',body)).then(r=>{rev=r.rev;showSaveErr('')})
    .catch(e=>{[snap,gpSnap,tiSnap]=prev;showSaveErr(e.message);clearTimeout(retryT);retryT=setTimeout(save,5000)}).finally(()=>{inflight--});
  return true;
}
function setSpot(s){spotInfo=s;spot=Object.assign({},s.prices);spotTs=s.as_of}
function applyState(s){
  applyBrand(s.settings.owner_name);rev=s.rev;ver=s.version;items=s.items;gp=s.gp||{};typeImg=s.typeImg||{};setSpot(s.spot);settings=s.settings;canUpdate=!!s.update.enabled;authInfo=s.auth||{mode:'none',username:''};
  if(s.settings.look&&!lookBusy){const was=JSON.stringify(lookOf());setLook(s.settings.look);if(JSON.stringify(lookOf())!==was)applyFont()}
  mkSync();mmSync();
  if(Array.isArray(s.settings.fold)&&!foldBusy){folded=new Set(s.settings.fold);try{localStorage.setItem('vault-fold',JSON.stringify(s.settings.fold))}catch(e){}}
  snap=snapOf();gpSnap=JSON.stringify(gp);tiSnap=JSON.stringify(typeImg);
  items.forEach(i=>{if(i.kind==='coin'&&!i.year){const r=ymOf(i.series);if(r){i.year=r[0];i.mint=r[1]}}});
  if(dirty())save();
}
async function boot(){
  $('boot').hidden=false;$('bootretry').hidden=true;$('bootmsg').textContent='Opening the vault…';
  try{applyState(await api('GET','/api/state'));render();$('boot').hidden=true;startPolling();api('GET','/api/update/status').then(drawUpdBar).catch(()=>{})}
  catch(e){$('bootmsg').textContent='Cannot open the vault. '+e.message;$('bootretry').hidden=false}
}
/* Other devices: pick up their changes, and notice a new version of the app. */
async function poll(){
  if(document.hidden||dirty()||$('dlg').open||$('sdlg').open)return;
  try{
    const r=await api('GET','/api/rev');
    if(ver&&r.version!==ver)$('newver').hidden=false;
    if(r.update)drawUpdBar(r.update);
    if(r.rev!==rev){const s=await api('GET','/api/state');if(dirty())return;applyState(s);render();
      if($('idlg').open&&openId){if(items.some(x=>x.id==openId&&!x.sold))detail(openId,openMode);else $('idlg').close()}}
    else if(r.spot!==spotTs){setSpot(await api('GET','/api/spot'));render()}
  }catch(e){}
}
function startPolling(){if(polling)return;polling=true;setInterval(poll,15000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()})}
const ago=m=>m==null?'':m<2?'just now':m<90?m+' minutes ago':m<2880?Math.round(m/60)+' hours ago':Math.round(m/1440)+' days ago';
function renderSpotStatus(){
  const el=$('spstat'),s=spotInfo;if(!s){el.textContent='';return}
  const pv=s.provider||{},bits=[];
  if(s.source==='manual')bits.push(s.as_of?'Prices entered by hand '+ago(s.age_minutes)+'.':'Starting prices. Type your own, or choose a price source in Data and security.');
  else{const c=s.credit;bits.push((c?`<a href="${esc(c.url)}" target="_blank" rel="noopener">${esc(c.text)}</a>`:esc(SRCN[s.source]||'Price source'))+', updated '+ago(s.age_minutes)+'.')}
  if(s.stale)bits.push('<span class="warn">These prices are out of date.</span>');
  if(pv.id&&pv.id!=='manual'&&!s.provider_configured)bits.push('Add your '+esc(pv.name)+' details in Data and security to fetch live prices.');
  if(pv.id&&pv.id!=='manual'&&s.provider_configured)bits.push('<button type="button" id="spRefresh">Refresh now</button>');
  if(spMsg)bits.push('<span class="warn">'+esc(spMsg)+'</span>');
  el.innerHTML=bits.map(b=>'<span>'+b+'</span>').join('');
}
async function spRefreshNow(){spMsg='Fetching…';renderSpotStatus();
  try{const r=await api('POST','/api/spot/refresh');setSpot(r);spMsg=r.refreshed===false?r.reason:''}catch(e){spMsg=e.message}render()}
const nimgUrl=i=>{const n=i&&i.nimg;if(!n)return null;const p=settings.images_policy;if(p==='off'||(p==='licensed_only'&&!n.lic_name))return null;return n.file?'/media/'+n.file:farPic(n)};
/* Numista refused the server's download: this device asks Numista for the picture itself. The drawn placeholder
   stays until the picture has really loaded; the small version is tried second. Asked once per page load. */
const farSt=new Map();
function farPic(n){
  for(const u of [n.url,n.thumb]){if(!u||!/^https:\/\/([a-z0-9-]+\.)*numista\.com\/[A-Za-z0-9._~%\/?=&+-]+$/.test(u))continue;
    const s=farSt.get(u);if(s==='ok')return u;if(s==='bad')continue;
    if(!s){farSt.set(u,'busy');const im=new Image(),end=v=>{farSt.set(u,v);render();if($('idlg').open&&openId)detail(openId,openMode)};
      im.onload=()=>{dimsCache.set(u,[im.naturalWidth,im.naturalHeight]);end('ok');autoKeep(n,u)};im.onerror=()=>end('bad');im.src=u}
    return null}
  return null}
/* Once it has loaded, a copy is kept in the vault so it stays if Numista changes something. A page may only copy another
   site's picture when that site allows it; if Numista does not, this stops asking and the item view offers copy and paste. */
let keepNo=false,keepSay='';
async function autoKeep(n,u){
  if(keepNo)return;const x=items.find(i=>i.nid&&i.nimg&&!i.nimg.file&&(i.nimg.url===u||i.nimg.thumb===u));if(!x)return;
  let b;try{const r=await fetch(u,{mode:'cors',credentials:'omit',cache:'no-store',referrerPolicy:'no-referrer'});if(!r.ok)throw 0;b=await r.blob();if(!/^image\//.test(b.type))throw 0}catch(e){keepNo=true;return}
  try{await keepPic(x.nid,b)}catch(e){}
}
async function keepPic(nid,b){
  const r=await api('POST','/api/numista/picture?nid='+nid,b);
  for(const l of items){const n=r.items[l.id];if(!n||l.nid!==nid)continue;l.nimg=n;
    const o=JSON.parse(snap.get(l.id)||'null');if(o){o.nimg=n;snap.set(l.id,JSON.stringify(o))}}
  render();if($('idlg').open&&openId)detail(openId,openMode)}
async function keepOwn(nid,get){
  const say=m=>{keepSay=m;const e=document.querySelector('[data-keepsay]');if(e)e.textContent=m};say('Saving…');
  try{let b=await get();if(!b){say('There is no picture on the clipboard yet. Copy the picture above first.');return}
    if(!/^image\/(jpeg|png|webp)$/.test(b.type)||b.size>1500000)b=await shrink(b);
    await keepPic(nid,b);keepSay=''}
  catch(e){say(e&&e.name==='NotAllowedError'?'Pasting was not allowed. Try again, or save the picture and choose it.':(e&&e.message)||'Could not use that picture.')}}
const clipPic=async()=>{for(const c of await navigator.clipboard.read()){const t=c.types.find(x=>/^image\//.test(x));if(t)return c.getType(t)}return null};
const keepBox=(url,x)=>`<div class="keep"><img src="${esc(url)}" alt="Numista picture"><div><p class="ld">This picture still loads from Numista each time. To keep a copy in your vault, press and hold it (right-click on a computer), choose Copy, then press Paste. Or save it and choose the file.</p><div class="picbtns">${navigator.clipboard&&navigator.clipboard.read?`<button type="button" class="btn2" data-keeppaste="${x.nid}">Paste</button>`:''}<label class="lnkbtn">Choose saved picture<input class="sr" type="file" accept="image/*" data-keepfile="${x.nid}"></label></div><p class="ld" data-keepsay role="status">${esc(keepSay)}</p></div></div>`;
const farBad=i=>{const n=i&&i.nimg;return !!n&&!n.file&&!nimgUrl(i)&&[n.url,n.thumb].some(u=>farSt.get(u)==='bad')&&![n.url,n.thumb].some(u=>farSt.get(u)==='busy')};
const bucket=i=>i.kind==='bullion'?i.metal:i.kind==='stock'?'stock':i.kind==='crypto'?'crypto':'paper';
const held=()=>items.filter(i=>!i.sold&&i.kind!=='stock'&&i.kind!=='crypto');     // the vault: metals, coins and paper
const cryptos=()=>items.filter(i=>i.kind==='crypto');         // crypto is listed on its own, like private stock
const stocks=()=>items.filter(i=>i.kind==='stock');           // private stock is listed and totaled on its own
const sdesc=i=>i.kind==='coin'?((i.year?i.year+(i.mint?'-'+i.mint:''):i.series)||''):(i.series||'');
const fmtYmd=s=>{const p=String(s||'').split('-').map(Number);return p.length===3&&p[0]?new Date(p[0],p[1]-1,p[2]).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'}):''};
const today=()=>{const d=new Date();return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0')};
const prem=(ppo,ref)=>{if(priv)return MASK;const d=ppo-ref;return (d>=0?'+':'−')+usd2(Math.abs(d))+' per oz ('+(d>=0?'+':'−')+Math.abs(d/ref*100).toFixed(1)+'%)'};
const gk=g=>String(g||'').toUpperCase().replace(/^(PCGS|NGC|ANACS)/,'').replace(/[^A-Z0-9]/g,'');
const gradePrice=i=>(gp[i.ctype]||{})[gk(i.grade)];
const unit=i=>i.follow&&gradePrice(i)!=null?gradePrice(i):(i.value||0);
const NGR={unc:'Uncirculated',au:'About uncirculated',xf:'Extremely fine',vf:'Very fine',f:'Fine',vg:'Very good',g:'Good'};
const ngr=i=>NGR[i.ngrade]?i.ngrade:'unc';
const ncp=i=>{if(!i.nid)return null;if(+i.nman>0)return +i.nman;const n=i.nprice;if(!n)return null;const g=ngr(i),v=n.prices&&n.prices[g]!=null?n.prices[g]:(g==='unc'&&!n.prices?n.unc:null);return v!=null?v:null};
const nsrc=i=>+i.nman>0?'Your own price':ncp(i)!=null?'Numista '+NGR[ngr(i)].toLowerCase()+' price':'';
const val=i=>i.kind==='crypto'?(+(i.cbal&&i.cbal.amt)||0)*(+(i.cbal&&i.cbal.usd)||0):i.kind==='stock'?(+i.shares||0)*(+i.value||0):ncp(i)!=null?ncp(i)*(i.qty||1):i.kind==='bullion'?i.oz*i.purity*i.qty*spot[i.metal]:i.kind==='coin'?Math.max(unit(i),(i.asw||0)*spot.silver)*(i.qty||1):(i.value||0)*(i.qty||1);

function render(){
  renderSpotStatus();
  $('spot').innerHTML=Object.keys(spot).map(m=>`<label><span><i class="dot" style="background:${META[m][1]}"></i>${META[m][0]} per oz</span><input type="text" inputmode="decimal" value="${fmtSpot(spot[m])}" data-m="${m}" aria-label="${META[m][0]} spot price per ounce, in dollars"></label>`).join('');
  const H=held(),A=items.filter(i=>!i.sold),tot=A.reduce((a,i)=>a+val(i),0),cost=A.reduce((a,i)=>a+(+i.cost||0),0),g=tot-cost,SD=items.filter(i=>i.sold),real=SD.reduce((a,i)=>a+(i.sold.price-(+i.cost||0)),0);
  const gs=spot.gold>0&&spot.silver>0?spot.gold/spot.silver:0,gb=$('gsr');gb.hidden=!gs;
  if(gs){const pc=Math.max(0,Math.min(100,gs)),t=gs.toFixed(1);gb.innerHTML=`<div class="gh"><span class="gt">Gold to silver ratio <small>(ounces of silver that buy one ounce of gold)</small></span><span class="gv">${t} : 1</span></div><div class="gtrack" role="img" aria-label="Gold to silver ratio is ${t} to 1 on a scale of 0 to 100"><i class="gmark" style="left:${pc}%"></i></div><div class="gtick"><span>0</span><span>25</span><span>50</span><span>75</span><span>100</span></div>`}
  $('total').textContent=usd(tot);
  const pm=A.filter(i=>i.kind==='bullion').reduce((a,i)=>a+val(i),0),pn=A.filter(i=>i.kind==='coin'||i.kind==='note').reduce((a,i)=>a+val(i),0),pk=A.filter(i=>i.kind==='stock').reduce((a,i)=>a+val(i),0),pc=A.filter(i=>i.kind==='crypto').reduce((a,i)=>a+val(i),0);
  $('parts').innerHTML=[['Metals','Bullion',pm,'var(--gold)','pmet'],['Numismatic','Coins, paper',pn,'var(--paper)','pnum'],['Private stock','Shares',pk,'var(--stock)','pstk'],['Crypto',cryNames(),pc,'var(--crypto)','pcry']].map(x=>`<div style="--c:${x[3]}"><small>${x[0]}</small><b id="${x[4]}">${usd(x[2])}</b><small class="pp">${tot?Math.round(x[2]/tot*100):0}% · ${x[1]}</small></div>`).join('');
  $('sub').innerHTML=`<div><small>Total paid</small><b>${usd(cost)}</b></div><div><small>Gain or loss</small><b class="${g>=0?'up':'down'}">${g>=0?'+':'−'}${usd(Math.abs(g))}</b></div><div><small>Items</small><b>${H.reduce((a,i)=>a+(i.qty||1),0)}</b></div>`+(SD.length?`<div><small>Realized from sales</small><b class="${real>=0?'up':'down'}">${real>=0?'+':'−'}${usd(Math.abs(real))}</b></div>`:'');
  const by={};A.forEach(i=>by[bucket(i)]=(by[bucket(i)]||0)+val(i));
  const keys=Object.keys(META).filter(k=>by[k]);
  $('mix').innerHTML=keys.map(k=>`<span style="width:${tot?by[k]/tot*100:0}%;background:${META[k][1]}"></span>`).join('');
  $('legend').innerHTML=keys.map(k=>`<span><i class="dot" style="background:${META[k][1]}"></i> ${META[k][0]} ${usd(by[k])}</span>`).join('');
  const gl={};A.forEach(i=>{const k=bucket(i);const o=gl[k]||(gl[k]={v:0,c:0});o.v+=val(i);o.c+=(+i.cost||0)});
  const gk2=keys.map(k=>[k,gl[k].v-gl[k].c]);
  const gtot=gk2.reduce((a,x)=>a+x[1],0);
  const sc=H.filter(i=>i.kind==='coin'&&(i.asw||0)>0);
  const melt=sc.reduce((a,i)=>a+i.asw*(i.qty||1)*spot.silver,0),mcost=sc.reduce((a,i)=>a+(+i.cost||0),0),moz=sc.reduce((a,i)=>a+i.asw*(i.qty||1),0);
  const md=melt-mcost,showMelt=sc.length>0&&mcost>0&&gk2.some(x=>x[0]==='paper');
  const mx=Math.max(1,Math.abs(gtot),showMelt?Math.abs(md):0,...gk2.map(x=>Math.abs(x[1])));
  $('gch').hidden=!gk2.length;
  $('gch').innerHTML=!gk2.length?'':`<div class="glh"><h2><button type="button" class="fold" data-fold="gch" aria-expanded="true">Gain or loss by type</button></h2><small class="gd">Value now minus what you paid. Striped bar: silver coins at melt only</small></div>`
   +`<div class="fsum">${gk2.map(([k,d])=>fsItem(`<i class="dot" style="background:${META[k][1]}"></i>${META[k][0]}`,`<span class="${d>=0?'up':'down'}">${d>=0?'+':'−'}${usd(Math.abs(d))}</span>`)).join('')}${fsItem('Total vault',`<span class="${gtot>=0?'up':'down'}">${gtot>=0?'+':'−'}${usd(Math.abs(gtot))}</span>`,'tot')}</div>`+gk2.map(([k,d])=>{
    const w=Math.abs(d)/mx*50,s=d>=0?'g':'l';
    return `<div class="glr" role="img" aria-label="${META[k][0]}: ${d>=0?'gain':'loss'} of ${usd(Math.abs(d))}"><span class="nm"><i class="dot" style="background:${META[k][1]}"></i>${META[k][0]}</span><div class="glt">${Math.round(d)===0?'':`<i class="glb ${s}" style="width:${w}%"></i>`}</div><span class="amt ${d>=0?'up':'down'}">${d>=0?'+':'−'}${usd(Math.abs(d))}</span></div>`+(k==='paper'&&showMelt?`<div class="glr sb" role="img" aria-label="Silver coins valued at melt only: ${md>=0?'gain':'loss'} of ${usd(Math.abs(md))}"><span class="nm">Coins at melt</span><div class="glt">${Math.round(md)===0?'':`<i class="glb ${md>=0?'g':'l'}" style="width:${Math.abs(md)/mx*50}%"></i>`}</div><span class="amt">${md>=0?'+':'−'}${usd(Math.abs(md))}</span></div>`:'');
  }).join('')+(()=>{const d=gtot,s=d>=0?'g':'l';return `<div class="glr tot" role="img" aria-label="Total vault: ${d>=0?'gain':'loss'} of ${usd(Math.abs(d))}"><span class="nm">Total vault</span><div class="glt">${Math.round(d)===0?'':`<i class="glb ${s}" style="width:${Math.abs(d)/mx*50}%"></i>`}</div><span class="amt ${d>=0?'up':'down'}">${d>=0?'+':'−'}${usd(Math.abs(d))}</span></div>`})()+`<div class="glax" aria-hidden="true"><span></span><span><span>Loss</span><span>Gain</span></span><span></span></div>`;
  const opts=[['all','All'],['gold','Gold'],['silver','Silver'],['platinum','Platinum'],['paper','Numismatic'],['stock','Private stock'],['crypto','Crypto']];
  $('tabs').innerHTML=opts.map(o=>`<button type="button" aria-pressed="${tab===o[0]}" data-t="${o[0]}">${o[1]}</button>`).join('');
  drawSpotSum();
  renderStock();renderCrypto();renderGrid();renderSold();drawPriv();applyFold();
}
/* ---- folding: the spot, crypto market and gain-or-loss sections can each fold down to one condensed line of their
   main numbers. Which ones are folded is a server setting (settings.fold) so every device follows; localStorage only
   paints it before the vault has loaded. ---- */
const fsItem=(l,v,c)=>`<span class="fi${c?' '+c:''}"><span class="fl">${l}</span><b>${v}</b></span>`;
/* a tiny line of a price history (pairs of [time, price]) for the folded rows; empty when there is no line yet */
function spark(P){
  if(!P||P.length<2)return '';
  const ps=P.map(p=>p[1]),lo=Math.min(...ps),hi=Math.max(...ps),t0=P[0][0],t1=P[P.length-1][0];
  const step=Math.max(1,Math.floor(P.length/60)),Q=P.filter((p,i)=>i%step===0||i===P.length-1);
  const d=Q.map((p,i)=>(i?'L':'M')+((p[0]-t0)/(t1-t0||1)*100).toFixed(1)+' '+(hi>lo?(1-(p[1]-lo)/(hi-lo))*100:50).toFixed(1)).join(' ');
  return `<svg class="mksp" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="${d}" vector-effect="non-scaling-stroke"/></svg>`;
}
/* the folded Spot prices row: each metal's spot price with a tiny line over the metal chart span, then the ratio */
function drawSpotSum(){
  const el=$('spotSum');if(!el)return;
  const L=mmData?mmData.metals:[],gs=spot.gold>0&&spot.silver>0?spot.gold/spot.silver:0;
  el.innerHTML=Object.keys(spot).map(m=>{const c=L.find(x=>x.metal===m);
    return `<span class="fi spi" style="--cc:${META[m][1]}"><span class="fl"><i class="dot" style="background:${META[m][1]}"></i>${META[m][0]}</span><b>${fmtSpot(spot[m])}</b>${spark(c&&c.pts)}</span>`}).join('')
   +(gs?fsItem('Gold : silver',gs.toFixed(1)+' : 1','rat'):'')+(spotInfo&&spotInfo.stale?`<span class="fi warn">Out of date</span>`:'');
}
let folded=new Set(),foldBusy=0,foldT=null;try{folded=new Set(JSON.parse(localStorage.getItem('vault-fold')||'[]'))}catch(e){}
const FOLDSEC={spot:'mkt',cmk:'cmk',gch:'gch'};
function applyFold(){
  for(const k in FOLDSEC){const el=$(FOLDSEC[k]);if(!el)continue;const f=folded.has(k);el.classList.toggle('folded',f);
    el.querySelectorAll('[data-fold]').forEach(b=>{b.setAttribute('aria-expanded',String(!f));b.title=f?'Show the full section':'Fold to a summary'})}
}
function toggleFold(k){
  if(folded.has(k))folded.delete(k);else folded.add(k);applyFold();
  const L=Object.keys(FOLDSEC).filter(x=>folded.has(x));try{localStorage.setItem('vault-fold',JSON.stringify(L))}catch(e){}
  clearTimeout(foldT);foldBusy++;foldT=setTimeout(()=>{api('PUT','/api/settings',{fold:Object.keys(FOLDSEC).filter(x=>folded.has(x))}).then(r=>{settings=r}).catch(()=>{}).finally(()=>{foldBusy--})},300);
}
document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('[data-fold]');if(b)toggleFold(b.dataset.fold)});
const EYE='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 12S6 6 12 6s9.5 6 9.5 6-3.5 6-9.5 6S2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYEOFF='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 3l18 18"/><path d="M10.6 6.2A9.8 9.8 0 0 1 12 6c5 0 8.5 4 9.5 6a14 14 0 0 1-3 3.8M6.5 7.6A14 14 0 0 0 2.5 12c1 2 4.5 6 9.5 6 1.5 0 2.8-.4 4-.9"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>';
function drawPriv(){const b=$('privBtn');const l=priv?'Show dollar amounts':'Hide dollar amounts';b.setAttribute('aria-pressed',String(priv));b.setAttribute('aria-label',l);b.title=l;b.innerHTML=priv?EYEOFF:EYE}
const matches=i=>{if(!qstr)return true;const t=[i.name,i.ctype,i.series,i.year,i.mint,i.grade,i.dealer,i.cert,i.loc,i.notes,i.metal,sdesc(i)].filter(Boolean).join(' ').toLowerCase();return qstr.toLowerCase().split(/\s+/).filter(Boolean).every(w=>t.includes(w))};
function renderGrid(){
  if(tab==='stock'||tab==='crypto'){$('grid').innerHTML='';return}
  const base=held().filter(i=>tab==='all'||bucket(i)===tab);
  const keys=new Set(base.filter(matches).map(groupKey));
  const list=qstr?base.filter(i=>keys.has(groupKey(i))):base;
  if(!list.length&&qstr){$('grid').innerHTML=`<div class="empty">Nothing matches “${esc(qstr)}”.</div>`;return}
  $('grid').innerHTML=sectionsHtml(list);
}
function renderSold(){
  const S=items.filter(i=>i.sold).sort((a,b)=>String(b.sold.date).localeCompare(String(a.sold.date)));
  if(!S.length){$('sold').innerHTML='';return}
  const rec=S.reduce((a,i)=>a+i.sold.price,0),paid=S.reduce((a,i)=>a+(+i.cost||0),0),g=rec-paid;
  $('sold').innerHTML=`<details id="soldd"${soldOpen?' open':''}><summary>Sold<small>${S.length} ${S.length===1?'sale':'sales'}, received ${usd(rec)}, ${g>=0?'gain':'loss'} of ${usd(Math.abs(g))}</small></summary><p class="ld" style="margin-top:10px">Entries you have sold. They no longer count toward your vault value. Return one to the vault if you recorded it by mistake.</p>`+S.map(i=>{const q=i.qty||1,d=i.sold.price-(+i.cost||0);return `<div class="lrow st"><span><b>${esc([i.name,sdesc(i),i.grade].filter(Boolean).join(', '))}</b><small>Sold ${esc(fmtYmd(i.sold.date))} · Quantity ${q} · Paid ${usd2(+i.cost||0)} · Received ${usd2(i.sold.price)}</small></span><span class="lr">${pill(d)}<span class="stbtns"><button type="button" class="lnkbtn" data-unsell="${i.id}">Return to vault</button><button type="button" class="lnkbtn" style="color:var(--down)" data-del="${i.id}">Delete</button></span></span></div>`}).join('')+`</details>`;
}
let openId=null,openMode='group',rmId=null,qstr='',sortBy='value',soldOpen=false,editId=null,sellId=null,pendingRestore=null;
const groupKey=i=>i.kind==='coin'?'c|'+i.ctype+(/^Other/.test(i.ctype)?'|'+String(i.name||'').toLowerCase():''):i.kind+'|'+String(i.name||'').toLowerCase();
const pill=d=>`<span class="gain s ${d>=0?'g':'l'}">${d>=0?'+':'−'}${usd(Math.abs(d))}</span>`;
const trim3=n=>n.toFixed(3).replace(/\.?0+$/,'');
const fmtDate=t=>new Date(t).toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'});
const yearsOf=g=>{const s=new Set();g.forEach(x=>{const m=String(x.year||x.series||'').match(/\b(1[6-9]\d\d|20\d\d)\b/);if(m)s.add(+m[1])});return [...s].sort((a,b)=>a-b)};
const yearsText=ys=>!ys.length?'':ys.length<=3?ys.join(', '):ys[0]+'–'+ys[ys.length-1];
const gradesOf=g=>[...new Set(g.map(x=>x.grade).filter(Boolean))];
const groupOf=i=>held().filter(x=>groupKey(x)===groupKey(i));
const groupName=i=>i.kind==='coin'&&!/^Other/.test(i.ctype)?i.ctype:i.name;
/* Shape as Numista states it on the item's page: round pieces and bars are named plainly, anything else is shown as written. */
const shapeWord=i=>{const n=String(i.nshape||'').trim();if(!n)return '';const l=n.toLowerCase();return /round|circular/.test(l)?'Round':/rect|square|bar|ingot/.test(l)?'Bar':n.charAt(0).toUpperCase()+n.slice(1).toLowerCase()};
const kindLabel=i=>(i.kind==='bullion'?META[i.metal][0]+' bullion':i.kind==='coin'?'Classic US coin':'Paper currency')+(shapeWord(i)?' · '+shapeWord(i):'');
const gainTxt=(d,paid)=>priv?'••••':paid>0?(d>=0?'+':'−')+Math.abs(d/paid*100).toFixed(1)+'%':'Not available';
const sumVal=g=>g.reduce((a,x)=>a+val(x),0);
function groupsOf(list){
  const m=new Map();
  list.forEach(i=>{const k=groupKey(i);if(!m.has(k))m.set(k,[]);m.get(k).push(i)});
  const gn=g=>sumVal(g)-g.reduce((a,x)=>a+(+x.cost||0),0),newest=g=>Math.max(...g.map(x=>x.added||0));
  const cmp={value:(a,b)=>sumVal(b)-sumVal(a),gain:(a,b)=>gn(b)-gn(a),loss:(a,b)=>gn(a)-gn(b),name:(a,b)=>groupName(a[0]).localeCompare(groupName(b[0])),recent:(a,b)=>newest(b)-newest(a)}[sortBy]||((a,b)=>sumVal(b)-sumVal(a));
  return [...m.values()].sort(cmp);
}
/* label, noun, which items, kind the add button starts with, its words, text while empty */
const SECS=[['Bullion','products',i=>i.kind==='bullion','bullion','Add bullion','Coins, bars and rounds valued by their metal. Use the Add bullion button.'],
  ['Coins','types',i=>i.kind==='coin','coin','Add coin','Classic US coins, worth your own grade price or their silver, whichever is higher. Use the Add coin button.'],
  ['Paper currency','types',i=>i.kind==='note','note','Add currency','Notes and certificates, worth the value you enter. Use the Add currency button.']];
/* Every section the current tab covers is shown even while empty, so its add button is always there; a search hides the ones without a match. */
function sectionsHtml(list){
  return SECS.map(([label,noun,fn,kind,add,none])=>{
    const part=list.filter(fn);
    if(!part.length&&(qstr||(tab!=='all'&&(tab==='paper')===(kind==='bullion'))))return '';
    const gs=groupsOf(part),pcs=part.reduce((a,x)=>a+(x.qty||1),0);
    return `<section class="stk"><div class="sech"><h2>${label}<small>${part.length?`${gs.length} ${gs.length===1?noun.replace(/s$/,''):noun}, ${pcs} ${pcs===1?'piece':'pieces'}`:'none yet'}</small></h2><div class="r">${kind==='coin'?'<button type="button" id="gpBtn">Grade prices</button>':''}<button type="button" data-add="${kind}">${add}</button>${part.length?`<b>${usd(sumVal(part))}</b>`:''}</div></div>${part.length?`<div class="grid">${gs.map(groupCard).join('')}</div>`:`<p class="none">${none}</p>`}</section>`;
  }).join('');
}
function groupCard(g){
  const rep=g[0],b=bucket(rep),v=sumVal(g),paid=g.reduce((a,x)=>a+(+x.cost||0),0),d=v-paid,pcs=g.reduce((a,x)=>a+(x.qty||1),0);
  let l1,l2='';
  if(rep.kind==='bullion'){
    const pure=g.reduce((a,x)=>a+x.oz*x.purity*(x.qty||1),0);
    l1=`${pcs} ${pcs===1?'piece':'pieces'}, ${trim3(pure)} oz pure ${META[rep.metal][0].toLowerCase()}${shapeWord(rep)?' · '+shapeWord(rep):''}`;
  }else{
    l1=`${pcs} ${pcs===1?'piece':'pieces'} in ${g.length} ${g.length===1?'entry':'entries'}`;
    l2=[yearsText(yearsOf(g)),gradesOf(g).join(', ')].filter(Boolean).map(esc).join(' · ');
  }
  return `<article class="card" data-id="${rep.id}" style="--c:${META[b][1]}"><div class="art${arCls(g,gph(g))}${noteCls(g,gph(g))}" style="--img:url('${gph(g)}')${arSt(g,gph(g))}"></div><h3><button type="button" class="open" data-group="${rep.id}">${esc(groupName(rep))}</button></h3><p>${l1}</p>${l2?`<p>${l2}</p>`:''}<div class="row"><b>${usd2(v)}</b></div><div class="foot"><span class="gain ${d>=0?'g':'l'}" aria-label="${d>=0?'Gain':'Loss'} since purchase">${d>=0?'+':'−'}${usd(Math.abs(d))}</span></div></article>`;
}
function entryRows(grp){
  const yr=x=>{const m=String(x.year||x.nyear||x.series||'').match(/\b(1[6-9]\d\d|20\d\d)\b/);return m?+m[1]:9999};
  const sorted=[...grp].sort((a,b)=>yr(a)-yr(b)||String(a.date||'').localeCompare(String(b.date||''))||(a.added||0)-(b.added||0));
  return sorted.map(x=>{
    const q=x.qty||1,xv=val(x),xd=xv-(+x.cost||0);
    const lab=x.kind==='bullion'?`${(x.year||x.nyear)?(x.year||x.nyear)+', ':''}${x.oz} oz, ${(x.purity*100).toFixed(1).replace(/\.0$/,'')}%`:([sdesc(x),x.grade].filter(Boolean).map(esc).join(' · ')||'No date or grade');
    return `<button type="button" class="lrow" data-entry="${x.id}"><span><b>${lab}</b><small>Quantity ${q} · Paid ${usd2((+x.cost||0)/q)} each · Worth ${usd2(xv/q)} each${x.nid&&x.nprice?(x.nprice.unc!=null?' ('+nsrc(x)+')':' · No Numista price: '+esc(x.nprice.msg||'')):''}${x.date?' · Bought '+fmtYmd(x.date):(x.added?' · Added '+fmtDate(x.added):'')}</small></span><span class="lr">${usd2(xv)}${pill(xd)}</span></button>`;
  }).join('');
}
function detail(id,mode){
  const i=items.find(x=>x.id==id);if(!i){$('idlg').close();return}
  openId=i.id;openMode=mode==='entry'?'entry':'group';
  const grp=groupOf(i),name=groupName(i),b=bucket(i);
  const hp=openMode==='entry'?ph(i):gph(grp);
  const lad=i.kind==='coin'?GRADES.filter(g=>(gp[i.ctype]||{})[g]!=null):[];
  const ladder=cur=>lad.length?`<section class="sec"><h3 class="lh">Your grade prices</h3><p class="ld">What you've set for one ${esc(i.ctype)} at each grade.</p><div class="ladder">${lad.map(g=>`<span class="gl${cur&&gk(cur)===g?' on':''}"><small>${g}</small>${usd2(gp[i.ctype][g])}</span>`).join('')}</div></section>`:'';
  const F=[];let v,d,paid;
  if(openMode==='group'){
    v=sumVal(grp);paid=grp.reduce((a,x)=>a+(+x.cost||0),0);d=v-paid;
    const pcs=grp.reduce((a,x)=>a+(x.qty||1),0);
    if(i.kind==='bullion'){
      const pure=grp.reduce((a,x)=>a+x.oz*x.purity*(x.qty||1),0);
      F.push(['Metal',META[i.metal][0]],['Pieces',pcs],['Entries',grp.length],['Pure metal',trim3(pure)+' oz'],['Spot price',usd2(spot[i.metal])+' per oz'],['Numista priced',grp.some(x=>x.nid)?grp.filter(x=>ncp(x)!=null).length+' of '+grp.filter(x=>x.nid).length+' entries (the rest use spot)':'Not linked'],['Worth in total',usd2(v)],['Paid in total',usd2(paid)],['Paid per pure oz',pure>0?usd2(paid/pure):'None'],["Paid over today's spot",pure>0&&paid>0?prem(paid/pure,spot[i.metal]):'None'],['Gain or loss',gainTxt(d,paid)]);
    }else if(i.kind==='coin'){
      const silver=grp.reduce((a,x)=>a+(x.asw||0)*(x.qty||1),0);
      F.push(['Coin',esc(i.ctype)],['Pieces',pcs],['Entries',grp.length],['Years',esc(yearsText(yearsOf(grp))||'Not set')],['Grades',esc(gradesOf(grp).join(', ')||'Not set')],['Worth in total',usd2(v)],['Paid in total',usd2(paid)],['Average paid each',usd2(paid/pcs)],['Silver in total',silver?trim3(silver)+' oz':'None'],['Melt value in total',silver?usd2(silver*spot.silver):'None'],['Gain or loss',gainTxt(d,paid)]);
    }else{
      F.push(['Pieces',pcs],['Entries',grp.length],['Series',esc([...new Set(grp.map(x=>x.series).filter(Boolean))].join(', ')||'Not set')],['Grades',esc(gradesOf(grp).join(', ')||'Not set')],['Worth in total',usd2(v)],['Paid in total',usd2(paid)],['Gain or loss',gainTxt(d,paid)]);
    }
  }else{
    const q=i.qty||1;v=val(i);paid=+i.cost||0;d=v-paid;
    if(i.kind==='bullion'){
      F.push(['Metal',META[i.metal][0]],['Purity',(i.purity*100).toFixed(2).replace(/\.?0+$/,'')+'%'],['Weight each',i.oz+' oz'],['Quantity',q],['Pure metal',trim3(i.oz*i.purity*q)+' oz'],['Spot price',usd2(spot[i.metal])+' per oz'],['Value each',usd2(v/q)],['Paid each',usd2(paid/q)]);
    }else if(i.kind==='coin'){
      const g=gradePrice(i),u=unit(i),melt=(i.asw||0)*spot.silver;
      const how=nsrc(i)?nsrc(i):melt>u&&i.asw?'Silver melt (above your price)':(i.follow&&g!=null?'Your grade prices':'Entered by you');
      F.push(['Coin',esc(i.ctype)],['Year and mint',esc(sdesc(i)||'Not set')],['Grade',esc(i.grade||'Not set')],['Quantity',q],['Value each',usd2(v/q)],['Valued by',how],['Silver in each',i.asw?i.asw+' oz':'None'],['Melt value each',i.asw?usd2(melt):'None'],['Paid each',usd2(paid/q)]);
    }else{
      F.push(['Series',esc(i.series||'Not set')],['Grade',esc(i.grade||'Not set')],['Quantity',q],['Value each',usd2(v/q)],['Paid each',usd2(paid/q)]);
    }
    if(i.kind==='bullion'){const pz=i.oz*i.purity*q;if(pz>0&&paid>0){const ref=i.sbuy>0?i.sbuy:spot[i.metal];F.push([i.sbuy>0?'Premium over spot when bought':"Paid over today's spot",prem(paid/pz,ref)])}}
    if(i.date)F.push(['Bought',esc(fmtYmd(i.date))]);if(i.dealer)F.push(['Bought from',esc(i.dealer)]);if(i.cert)F.push(['Cert number',esc(i.cert)]);if(i.loc)F.push(['Stored',esc(i.loc)]);if(i.notes)F.push(['Notes',esc(i.notes)]);
    if(i.added)F.push(['Added',fmtDate(i.added)]);
    if(ncp(i)!=null&&i.kind!=='coin')F.push(['Valued by',nsrc(i)]);
    if(i.nid&&(i.nprice||+i.nman>0)){const n=i.nprice||{},g=ngr(i),got=n.prices&&n.prices[g]!=null?n.prices[g]:(g==='unc'&&!n.prices?n.unc:null);
      F.push(['Numista '+NGR[g].toLowerCase()+(n.year?' ('+esc(n.year)+')':''),got!=null?usd2(got)+(n.msg?' <small>'+esc(n.msg)+'</small>':'')+(n.ts?' <small>checked '+fmtDate(n.ts*1000)+'</small>':''):'<small>'+esc(n.msg||(n.prices&&Object.keys(n.prices).length?'Numista has no '+NGR[g].toLowerCase()+' price for '+(n.year||'that year')+'.':'No price yet.'))+'</small>']);
      if(+i.nman>0)F.push(['Your own price',usd2(i.nman)])}
    if(i.nid)F.push(['Numista',`<a href="https://en.numista.com/catalogue/pieces${i.nid}.html" target="_blank" rel="noopener">N#${i.nid}</a>`]);
    F.push(['Paid in total',usd2(paid)],['Gain or loss',gainTxt(d,paid)]);
  }
  const credit=(url,list)=>{const x=list.find(y=>nimgUrl(y)===url);if(!x)return /^data:/.test(url)&&list.some(farBad)?'<p class="credit">Numista would not hand over its picture. You can upload your own.</p>':'';const n=x.nimg,lk=(u,t)=>u?`<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>`:esc(t);
    return `<p class="credit">Picture from ${lk('https://en.numista.com/catalogue/pieces'+x.nid+'.html','Numista N#'+x.nid)}${n.credit?', © '+lk(n.credit_url,n.credit):''}. ${n.lic_name?'License: '+lk(n.lic_url,n.lic_name):'Numista did not state a license'}.</p>`+(n.file?'':keepBox(url,x))};
  const picSection=kind=>{
    const isT=kind==='type',has=isT?!!typeImg[groupKey(i)]:!!i.img;
    return `<section class="sec"><h3 class="lh">Picture</h3><p class="ld">${isT?'Used for the '+esc(name)+' card and this view. Your own picture always takes priority over a Numista image.':'Used for this entry. The card shows the type picture, or the first entry that has its own.'}</p><div class="picrow"><div class="thumb${arCls([i],isT?hp:ph(i))}" style="--img:url('${isT?hp:ph(i)}');--c:${META[b][1]}${arSt([i],isT?hp:ph(i))}"></div><div class="picbtns"><label class="btn2">${has?'Replace picture':'Upload a picture'}<input class="sr" type="file" accept="image/*" id="${isT?'picType':'picEntry'}"></label>${has?`<button type="button" class="lnkbtn" data-picclear="${kind}">Remove picture</button>`:''}</div></div>${credit(hp,isT?grp:[i])}</section>`;
  };
  const head=`<div class="ihead"><div class="iimg${arCls([i],hp)}" style="--img:url('${hp}');--c:${META[b][1]}${arSt([i],hp)}"></div><div><p>${kindLabel(i)}</p><div class="ival">${usd2(v)}</div>${pill(d)}</div></div>`;
  const facts=`<dl class="facts">${F.map(f=>`<div><dt>${f[0]}</dt><dd>${f[1]}</dd></div>`).join('')}</dl>`;
  const ebay=q=>`<a class="lk" style="margin:0" href="${eb(i.ctype,q)}" target="_blank" rel="noopener">Check eBay sold</a>`;
  if(openMode==='group'){
    $('itit').textContent=name;
    $('ibody').innerHTML=head+facts+ladder(null)+picSection('type')+
      `<section class="sec"><div class="lhd"><h3 class="lh">Entries</h3><button type="button" class="addmore" data-addlike="${i.id}">Add another</button></div><p class="ld">Each addition to your ${esc(name)} is listed on its own, with its ${i.kind==='bullion'?'size and cost':'date, grade, and cost'}. Select one to see its details, edit it, or record a sale.</p>${entryRows(grp)}</section>`+
      (i.kind==='coin'?`<div class="dact">${ebay('')}<span></span></div>`:'');
  }else{
    $('itit').textContent=[i.name,sdesc(i),i.grade].filter(Boolean).join(', ');
    $('ibody').innerHTML=`<button type="button" class="back" data-group="${i.id}">Back to ${esc(name)}</button>`+head+facts+ladder(i.grade)+picSection('entry')+
      `<div class="dact">${i.kind==='coin'?ebay([sdesc(i),i.grade].filter(Boolean).join(' ')):'<span></span>'}<span class="stbtns"><button type="button" class="nb" data-edit="${i.id}">Edit entry</button><button type="button" class="nb" data-sell="${i.id}">Mark as sold</button><button type="button" data-idel="${i.id}">Remove from vault</button></span></div>`;
  }
  $('ibody').scrollTop=0;
}
function setPicture(kind,file){
  const it=items.find(x=>x.id==openId);if(!it)return Promise.resolve();
  return shrink(file).then(upload).then(u=>{
    if(kind==='type')typeImg[groupKey(it)]=u;else it.img=u;
    save();render();detail(openId,openMode);
  }).catch(e=>alert(e&&e.message?e.message:'That file could not be read as a picture.'));
}
function clearPicture(kind){
  const it=items.find(x=>x.id==openId);if(!it)return;
  if(kind==='type')delete typeImg[groupKey(it)];else delete it.img;
  save();render();detail(openId,openMode);
}
function askRemove(id){
  const it=items.find(x=>x.id==id);if(!it)return;
  rmId=it.id;
  if(it.kind==='crypto'){$('rwhat').textContent=it.name+', '+camt(it)+', worth '+usd2(val(it))+'. Only the entry here is removed; the coins on your wallet are not touched.';$('rtype').value='';$('rgo').disabled=true;$('rdlg').showModal();$('rtype').focus();return}
  if(it.kind==='stock'){$('rwhat').textContent=it.name+', '+shr(it.shares)+' shares, worth '+usd2(val(it))+'.';$('rtype').value='';$('rgo').disabled=true;$('rdlg').showModal();$('rtype').focus();return}
  $('rwhat').textContent=[it.name,sdesc(it),it.grade].filter(Boolean).join(', ')+', quantity '+(it.qty||1)+(it.sold?', sold for '+usd2(it.sold.price):', worth '+usd2(val(it)))+'.';
  $('rtype').value='';$('rgo').disabled=true;$('rdlg').showModal();$('rtype').focus();
}
function doRemove(){
  if($('rtype').value.trim().toLowerCase()!=='remove')return;
  const it=items.find(x=>x.id==rmId);if(!it)return;
  const sib=held().find(x=>x.id!=rmId&&groupKey(x)===groupKey(it));
  if(!sib)delete typeImg[groupKey(it)];
  items=items.filter(x=>x.id!=rmId);save();render();$('rdlg').close();
  if($('idlg').open){if(sib)detail(sib.id,'group');else $('idlg').close()}
}
function addLike(id){
  const i=items.find(x=>x.id==id);if(!i)return;
  newForm();$('kind').value=i.kind;toggle();
  $('name').value=i.name||'';$('cost').value=0;
  if(i.kind==='bullion'){$('metal').value=i.metal;$('purity').value=i.purity;$('oz').value=i.oz;$('qty').value=1;$('sbuy').value=''}
  else if(i.kind==='coin'){$('ctype').value=i.ctype;$('aswx').value=i.ctype==='Other silver coin'?(i.asw||''):'';$('cqty').value=1;$('year').value='';$('mint').value=i.mint||'';$('grade').value=i.grade||'';$('value').value=i.value||0;$('follow').checked=!!i.follow}
  else{$('series').value=i.series||'';$('grade').value=i.grade||'';$('value').value=i.value||0}
  $('ngrade').value=ngr(i);$('nman').value='';$('pdate').value='';$('dealer').value='';$('cert').value='';$('loc').value='';$('fnotes').value='';
  $('more').open=false;
  if(i.nid){formNid=i.nid;formNtitle=i.name||'';drawNumistaForm();$('nlook').open=true;$('ngrade').value=ngr(i);$('nman').value=''}
  $('nyr').value=$('year').value;fill();$('dtitle').textContent='Add another';$('dlg').showModal();
  const first=$('year');first.focus();
}
document.addEventListener('click',e=>{
  const t=e.target;
  const al=t.closest('[data-addlike]');if(al)addLike(al.dataset.addlike);
  if(t.id==='rcancel')$('rdlg').close();
  if(t.id==='rgo')doRemove();
  const gb=t.closest('[data-group]');if(gb){detail(gb.dataset.group,'group');if(!$('idlg').open)$('idlg').showModal()}
  const en=t.closest('[data-entry]');if(en)detail(en.dataset.entry,'entry');
  const cd=t.closest('.card');if(cd&&!cd.dataset.k&&!cd.dataset.cy&&!t.closest('button,a')){detail(cd.dataset.id,'group');if(!$('idlg').open)$('idlg').showModal()}
  if(t.id==='iclose')$('idlg').close();
  if(t.dataset.idel)askRemove(t.dataset.idel);
  if(t.dataset.t){tab=t.dataset.t;render()}
  if(t.dataset.add){newForm();$('kind').value=t.dataset.add;if(t.dataset.add==='bullion'&&spot[tab])$('metal').value=tab;toggle();$('dlg').showModal()}
  const fb=t.closest('[data-f]');if(fb){fi=+fb.dataset.f;applyFont();saveLook()}
  const pb=t.closest('[data-p]');if(pb){pi=+pb.dataset.p;applyFont();saveLook()}
  const sb=t.closest('[data-s]');if(sb){si=+sb.dataset.s;fi=FS[si][3];applyFont();saveLook()}
  const rb=t.closest('[data-r]');if(rb){const r=PROF[+rb.dataset.r];pi=r[1];si=r[2];fi=FS[si][3];applyFont();saveLook()}
  const ab=t.closest('[data-a]');if(ab){ai=+ab.dataset.a;applyFont();saveLook()}
  const am=t.closest('[data-auto]');if(am)setAuto(am.dataset.auto==='1');
  const ap=t.closest('[data-autop]');if(ap){const[sl,k]=ap.dataset.autop.split(':');auto[sl]=PROF[+k][0];applyFont();saveLook()}
  if(t.closest('[data-geo]'))locate(true);
  if(t.dataset.edit)editEntry(t.dataset.edit);
  if(t.dataset.sell)askSell(t.dataset.sell);
  if(t.dataset.unsell)unsell(t.dataset.unsell);
  if(t.id==='scancel')$('sdlg').close();
  if(t.id==='sgo')doSell();
  if(t.closest('#privBtn')){priv=!priv;try{localStorage.setItem('vault-priv',priv?'1':'0')}catch(e){}render();if($('idlg').open&&openId)detail(openId,openMode)}
  if(t.id==='dataBtn'){closeMenu();drawData();$('ddlg').showModal()}
  if(t.id==='outBtn'){closeMenu();authOut()}
  if(t.closest('#menuBtn'))toggleMenu();else if(!t.closest('#menu'))closeMenu();
  if(t.id==='dclose')$('ddlg').close();
  const exb=t.closest('[data-export]');if(exb)exportData(exb.dataset.export);
  if(t.id==='rsgo')doRestore();
  if(t.id==='rsno'){pendingRestore=null;$('rbtns').hidden=true;$('rfile').value='';$('rmsg').textContent=''}
  const pn=t.closest('[data-pin]');if(pn)pinAction(pn.dataset.pin);
  if(t.id==='unlock')tryUnlock();
  const ssel=t.closest('[data-spsel]');if(ssel){spSel=ssel.dataset.spsel;drawSpot()}
  if(t.closest('[data-spsave]'))spSave();
  if(t.closest('[data-nkey]'))nSaveKey();
  const pol=t.closest('[data-pol]');if(pol)setPolicy(pol.dataset.pol);
  if(t.closest('[data-nrecheck]'))nRecheck();
  const nmo=t.closest('[data-nmode]');if(nmo)setMode(nmo.dataset.nmode);
  if(t.closest('[data-nprices]'))nPrices();
  if(t.closest('[data-updcheck]'))updCheck();
  if(t.closest('[data-updapply]')&&confirm('Update now? The database is backed up first and the app restarts for a few seconds.'))updApply();
  if(t.closest('[data-ownsave]'))saveName();
  if(t.closest('[data-auset]'))authSet();
  if(t.closest('[data-auoff]'))authOff();
  if(t.closest('[data-aulogout]'))authOut();
  if(t.id==='spRefresh')spRefreshNow();
  if(t.id==='nsearch')nSearch();
  if(t.id==='nunlink'){formNid=0;formNtitle='';drawNumistaForm()}
  const np=t.closest('[data-npick]');if(np)pickNumista(+np.dataset.npick,np.dataset.ntitle||'');
  if(t.id==='reloadBtn')reloadApp();
  if(t.closest('#refreshBtn'))refreshApp();
  if(t.id==='bootretry')boot();
  if(t.id==='lookBtn'){closeMenu();$('ldlg').showModal()}
  if(t.id==='lclose')$('ldlg').close();
  const kp=t.closest('[data-keeppaste]');if(kp)keepOwn(+kp.dataset.keeppaste,clipPic);
  const pc=t.closest('[data-picclear]');if(pc)clearPicture(pc.dataset.picclear);
  if(t.tagName==='DIALOG'&&(t.id==='ldlg'||t.id==='gdlg'||t.id==='idlg'||t.id==='ddlg'||t.id==='kdlg'||t.id==='udlg'||t.id==='cdlg')){const r=t.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)t.close()}
  if(t.id==='gpBtn'){gdraw();$('gdlg').showModal()}
  if(t.id==='gclose')$('gdlg').close();
  if(t.dataset.del)askRemove(t.dataset.del);
});
document.addEventListener('change',e=>{
  if(e.target.dataset&&e.target.dataset.keepfile&&e.target.files[0]){const f=e.target.files[0];keepOwn(+e.target.dataset.keepfile,()=>f)}
  if((e.target.id==='picType'||e.target.id==='picEntry')&&e.target.files[0]){setPicture(e.target.id==='picType'?'type':'entry',e.target.files[0]);e.target.value=''}
  if(e.target.dataset.m){const m=e.target.dataset.m,v=+String(e.target.value).replace(/[^0-9.]/g,'');
    if(v>0){spot[m]=v;render();api('PUT','/api/spot/manual',{[m]:v}).then(r=>{setSpot(r);spMsg='';render()}).catch(err=>{spMsg=err.message;render()})}else render()}
  if(e.target.id==='kind')toggle();
  if(['ctype','follow','grade'].includes(e.target.id))fill();
  if(e.target.id==='gtype')gdraw();
  if(e.target.id==='sort'){sortBy=e.target.value;renderGrid()}
  if(e.target.id==='rfile'&&e.target.files[0])readBackup(e.target.files[0]);
  if(e.target.dataset.g){const t=$('gtype').value,v=e.target.value;gp[t]=gp[t]||{};if(v==='')delete gp[t][e.target.dataset.g];else gp[t][e.target.dataset.g]=+v;save();render()}
});
function toggle(){const k=$('kind').value;$('metalRow').hidden=k!=='bullion';$('coinRow').hidden=k!=='coin';$('manualRow').hidden=k==='bullion';$('followWrap').hidden=k!=='coin';$('mintLab').hidden=k!=='coin';$('serLab').hidden=k==='coin';$('certLab').hidden=k==='bullion';$('sbuyLab').hidden=k!=='bullion';fill()}
function fill(){if($('kind').value!=='coin')return;$('aswLab').hidden=$('ctype').value!=='Other silver coin';const p=(gp[$('ctype').selectedOptions[0].text]||{})[gk($('grade').value)],on=$('follow').checked;
  $('hint').textContent=p!=null?(on?'Using your grade price of '+usd2(p)+' each.':'Your table has '+usd2(p)+' for this grade.'):'No saved price for this grade yet. Enter a value, or add one under Grade prices.';
  if(on&&p!=null)$('value').value=p}
const eb=(t,g)=>'https://www.ebay.com/sch/i.html?_nkw='+encodeURIComponent(t+' '+g)+'&LH_Sold=1&LH_Complete=1';
function gdraw(){const t=$('gtype').value;$('gtable').innerHTML=GRADES.map(g=>`<label>${g} <a class="eb" href="${eb(t,g)}" target="_blank" rel="noopener">eBay sold</a><input type="number" step="0.01" min="0" data-g="${g}" value="${(gp[t]||{})[g]??''}"></label>`).join('')}
/* Shows $4,000.00 normally and the plain number while you edit it. */
document.addEventListener('focusin',e=>{const m=e.target.dataset&&e.target.dataset.m;if(m){e.target.value=spot[m];e.target.select()}});
document.addEventListener('focusout',e=>{const m=e.target.dataset&&e.target.dataset.m;if(m&&spot[m])e.target.value=fmtSpot(spot[m])});
document.addEventListener('input',e=>{
  if(e.target.id==='pin')autoPin();
  if(e.target.id==='grade')fill();
  if(e.target.id==='q'){qstr=e.target.value.trim();renderGrid();renderStock();renderCrypto()}
  if(e.target.id==='sqty')repriceSell();
  if(e.target.id==='sqty'||e.target.id==='sprice')sellHint();
  if(e.target.id==='rtype')$('rgo').disabled=e.target.value.trim().toLowerCase()!=='remove';
});
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.id==='rtype'&&!$('rgo').disabled)doRemove();if(e.key==='Enter'&&e.target.id==='nq'){e.preventDefault();nSearch()}});
let formNid=0,formNtitle='';
const COINRULES=[[/morgan/,'Morgan dollar'],[/peace/,'Peace dollar'],[/trade dollar/,'Trade dollar'],[/eisenhower/,'Eisenhower dollar (1971-76, 40% silver)'],
 [/barber/,{dime:'Barber dime',quarter:'Barber quarter',half:'Barber half dollar'}],[/mercury|winged liberty/,'Mercury dime'],[/roosevelt/,'Roosevelt dime (1946-64)'],
 [/standing liberty/,'Standing Liberty quarter'],[/washington/,'Washington quarter (1932-64)'],[/walking liberty/,'Walking Liberty half'],[/franklin/,'Franklin half dollar'],
 [/kennedy/,'KENNEDY'],[/liberty head|v nickel|"v"/,'Liberty Head V nickel'],[/jefferson/,'Jefferson war nickel (1942-45, 35% silver)']];
async function guessCoin(nid,title){
  try{const g=await api('GET','/api/numista/type?id='+nid);if(nid!==formNid||$('kind').value!=='coin')return;
    const t=((title||'')+' '+(g.title||'')+' '+(g.face||'')).toLowerCase(),silver=/silver/.test(g.comp||'');
    const den=/dime|10 cents/.test(t)?'dime':/quarter|25 cents/.test(t)?'quarter':/half dollar|50 cents/.test(t)?'half':'';
    let pick='';
    for(const [re,c] of COINRULES)if(re.test(t)){pick=typeof c==='object'?(c[den]||''):c;if(pick==='KENNEDY'){const y=g.min_year||0;pick=y===1964?'Kennedy half dollar (1964)':y>=1965&&y<=1970?'Kennedy half dollar (1965-70, 40% silver)':''}if(pick)break}
    const row=COINS.find(c=>c[0]===pick);if(row&&row[1]>0&&g.comp&&!silver&&!/silver/.test(t))pick='Other (no silver)';
    if(pick&&CTYPES.includes(pick)){$('ctype').value=pick}
    else if(silver&&g.oz&&g.purity){$('ctype').value='Other silver coin';$('aswx').value=+(g.oz*g.purity).toFixed(5)}
    else if(!pick)return;
    if(g.min_year&&g.min_year===g.max_year&&!$('year').value){$('year').value=g.min_year;$('nyr').value=g.min_year}
    fill();
    $('nlinked').innerHTML+=' <span class="note">Coin type'+(g.min_year&&g.min_year===g.max_year?' and year':'')+' filled in from Numista. Check them.</span>'}catch(e){}
}
async function guessBullion(nid){
  try{const g=await api('GET','/api/numista/type?id='+nid);if(nid!==formNid||$('kind').value!=='bullion')return;
    if(g.metal)$('metal').value=g.metal;if(g.purity)$('purity').value=g.purity;if(g.oz)$('oz').value=g.oz;
    $('nlinked').innerHTML+=' <span class="note">Metal, purity and weight were filled in from Numista. Check them.</span>'}catch(e){}
}
function drawNumistaForm(){
  const n=settings.numista||{};$('nhint').textContent=n.configured?'':'Add your Numista key in Data and security to use this.';$('nsearch').disabled=!n.configured;
  $('nlinked').innerHTML=formNid?`Linked to Numista N#${formNid}${formNtitle?', '+esc(formNtitle):''}. <button type="button" class="lnkbtn" id="nunlink">Unlink</button>`:'';
}
function pickNumista(id,title){
  formNid=id;formNtitle=title;if(!$('name').value.trim()&&title)$('name').value=title;$('nres').innerHTML='';drawNumistaForm();
  if(searchYear&&!$('year').value)$('year').value=searchYear;$('nyr').value=$('year').value;$('year').focus();
  if($('kind').value==='bullion')guessBullion(formNid);else if($('kind').value==='coin')guessCoin(formNid,formNtitle)}
let searchYear='';
$('nyr').addEventListener('input',()=>{$('year').value=$('nyr').value});
$('year').addEventListener('input',()=>{$('nyr').value=$('year').value});
async function nSearch(){
  const raw=$('nq').value.trim(),ym=raw.match(/\b(1[6-9]\d\d|20\d\d)\b/);searchYear=ym?ym[1]:'';
  const nm=raw.match(/^(?:n\s*#?|#)\s*(\d{1,9})(?:\s+(\d{4}))?$/i);
  if(nm){$('nres').innerHTML='<p class="note">Looking up N#'+nm[1]+'…</p>';
    try{const g=await api('GET','/api/numista/type?id='+nm[1]);settings.numista.used=(settings.numista.used||0)+1;searchYear=nm[2]||'';
      pickNumista(+nm[1],g.title||'')}catch(e){$('nres').innerHTML='<p class="note errmsg">No item came back from Numista for N#'+esc(nm[1])+'. '+esc(e.message)+'</p>'}
    return}
  const q=(ym&&raw.replace(ym[0],'').replace(/\s+/g,' ').trim().length>=2?raw.replace(ym[0],'').replace(/\s+/g,' ').trim():raw);if(q.length<2)return;$('nres').innerHTML='<p class="note">Searching…</p>';
  try{const r=await api('GET','/api/numista/search?q='+encodeURIComponent(q)+'&category='+($('kind').value==='note'?'banknote':'coin'));
    settings.numista.used=(settings.numista.used||0)+1;
    $('nres').innerHTML=r.length?r.map(t=>`<button type="button" data-npick="${t.id}" data-ntitle="${esc(t.title||'')}">${t.thumbnail&&/^https:\/\/[a-z0-9.-]*numista\.com\//.test(t.thumbnail)?`<img src="${esc(t.thumbnail)}" alt="" loading="lazy">`:''}<span><b>${esc(t.title||'Untitled')}</b><small>N#${t.id} · ${esc(t.issuer||'')} · ${esc(t.years||'')}</small></span></button>`).join(''):'<p class="note">No matches.</p>';
  }catch(e){$('nres').innerHTML='<p class="note errmsg">'+esc(e.message)+'</p>'}
}
function attachNumista(id,nid){
  pending=pending.then(()=>api('POST','/api/numista/attach',{id,nid})).then(u=>{
    const l=items.find(x=>x.id===id);if(!l)return;
    if(u.nimg)l.nimg=u.nimg;else delete l.nimg;
    if(u.nprice)l.nprice=u.nprice;else delete l.nprice;
    const o=JSON.parse(snap.get(id)||'null');if(o){if(u.nimg)o.nimg=u.nimg;else delete o.nimg;if(u.nprice)o.nprice=u.nprice;else delete o.nprice;snap.set(id,JSON.stringify(o))}
    if((l.kind==='coin'||l.kind==='note')&&u.nprice&&u.nprice.unc!=null&&!l.value){l.value=u.nprice.unc;save()}
    render();if($('idlg').open&&openId)detail(openId,openMode);
  }).catch(e=>{spMsg='Numista: '+e.message;render()});
}
function newForm(){formNid=0;formNtitle='';$('nq').value='';$('nres').innerHTML='';drawNumistaForm();editId=null;$('kind').disabled=false;$('save').textContent='Save item';$('f').reset();$('more').open=false;toggle();$('dtitle').textContent='Add to vault'}
function editEntry(id){
  const i=items.find(x=>x.id==id);if(!i)return;
  newForm();editId=i.id;formNid=i.nid||0;drawNumistaForm();$('kind').value=i.kind;toggle();
  $('name').value=i.name||'';$('cost').value=i.cost||0;
  if(i.kind==='bullion'){$('metal').value=i.metal;$('purity').value=i.purity;$('oz').value=i.oz;$('qty').value=i.qty||1;$('sbuy').value=i.sbuy||''}
  else if(i.kind==='coin'){$('ctype').value=i.ctype;$('aswx').value=i.ctype==='Other silver coin'?(i.asw||''):'';$('cqty').value=i.qty||1;$('year').value=i.year||'';$('mint').value=i.mint||'';$('grade').value=i.grade||'';$('value').value=i.value||0;$('follow').checked=!!i.follow}
  else{$('series').value=i.series||'';$('grade').value=i.grade||'';$('value').value=i.value||0}
  if(i.kind!=='coin')$('year').value=i.year||i.nyear||'';
  $('pdate').value=i.date||'';$('dealer').value=i.dealer||'';$('cert').value=i.cert||'';$('loc').value=i.loc||'';$('fnotes').value=i.notes||'';
  $('more').open=!!(i.date||i.dealer||i.cert||i.loc||i.notes||i.sbuy);
  $('nyr').value=$('year').value;fill();$('dtitle').textContent='Edit entry';$('save').textContent='Save changes';$('dlg').showModal();
}
$('dlg').addEventListener('close',()=>{editId=null;$('kind').disabled=false;$('save').textContent='Save item'});
$('f').addEventListener('submit',e=>{
  if(e.submitter&&e.submitter.value!=='ok')return;
  const eid=editId,k=$('kind').value,it={id:Date.now(),added:Date.now(),kind:k,name:$('name').value.trim(),cost:+$('cost').value||0,
    date:$('pdate').value||'',dealer:$('dealer').value.trim(),cert:$('cert').value.trim(),loc:$('loc').value.trim(),notes:$('fnotes').value.trim()};
  if(k==='bullion')Object.assign(it,{metal:$('metal').value,purity:+$('purity').value||1,oz:+$('oz').value||0,qty:+$('qty').value||1,sbuy:+$('sbuy').value||0});
  else if(k==='coin'){const o=$('ctype').selectedOptions[0];Object.assign(it,{ctype:o.text,asw:o.text==='Other silver coin'?Math.max(0,+$('aswx').value||0):+o.dataset.asw,year:$('year').value.trim(),mint:$('mint').value.trim().toUpperCase(),series:'',grade:$('grade').value,value:+$('value').value||0,follow:$('follow').checked,qty:+$('cqty').value||1})}
  else Object.assign(it,{series:$('series').value,grade:$('grade').value,value:+$('value').value||0,qty:1});
  const pf=$('photo').files[0],nid=formNid;
  if(nid){it.nid=nid;it.ngrade=$('ngrade').value;const nm=+$('nman').value;if(nm>0)it.nman=nm}
  if(k!=='coin'){const y=$('year').value.trim();if(/^\d{4}$/.test(y))it.year=y}
  const done=()=>{
    let saved=it,prevNid=0,yrChanged=false;
    if(eid){const ex=items.find(x=>x.id==eid);if(ex){prevNid=ex.nid||0;yrChanged=(ex.year||ex.nyear||'')!==(it.year||'')||ex.mint!==it.mint||ex.kind!==it.kind;const keep={id:ex.id,added:ex.added,img:it.img||ex.img,sold:ex.sold,nimg:prevNid===nid?ex.nimg:undefined,nprice:prevNid===nid?ex.nprice:undefined};if(ex.kind!==it.kind)['metal','purity','oz','sbuy','ctype','asw','mint','follow','series','grade','value','shape'].forEach(f=>delete ex[f]);Object.assign(ex,it,keep);if(k!=='coin'&&!it.year)delete ex.year;
      if(!ex.img)delete ex.img;if(!ex.sold)delete ex.sold;if(!ex.nprice)delete ex.nprice;delete ex.nyear;if(!ex.year)delete ex.year;if(!it.nman)delete ex.nman;if(!nid){delete ex.nid;delete ex.nimg;delete ex.nprice;delete ex.ngrade;delete ex.nman}else if(!ex.nimg)delete ex.nimg;saved=ex}}
    else items.unshift(it);
    save();if(nid&&(nid!==prevNid||yrChanged))attachNumista(saved.id,nid);
    render();if($('idlg').open&&openId)detail(openId,eid?'entry':openMode);
  };
  if(pf)shrink(pf).then(upload).then(u=>{it.img=u;done()}).catch(()=>{alert('That picture could not be saved. The item was saved without it.');done()});else done();
});
const r2=n=>Math.round(n*100)/100;
function askSell(id){
  const i=items.find(x=>x.id==id);if(!i)return;sellId=i.id;const q=i.qty||1;
  $('swhat').textContent=[i.name,sdesc(i),i.grade].filter(Boolean).join(', ')+', quantity '+q+', worth '+usd2(val(i))+', paid '+usd2(+i.cost||0)+'.';
  $('sqty').max=q;$('sqty').value=q;$('sdate').value=today();$('sprice').value=r2(val(i));sellHint();$('sdlg').showModal();$('sprice').focus();
}
const sellQty=i=>{const q=i.qty||1;return Math.max(1,Math.min(q,Math.floor(+$('sqty').value||q)))};
function repriceSell(){const i=items.find(x=>x.id==sellId);if(i)$('sprice').value=r2(val(i)*sellQty(i)/(i.qty||1))}
function sellHint(){const i=items.find(x=>x.id==sellId);if(!i)return;const cost=(+i.cost||0)*sellQty(i)/(i.qty||1),d=(+$('sprice').value||0)-cost;$('shint').textContent='Paid for these: '+usd2(cost)+'. '+(d>=0?'Gain':'Loss')+' on this sale: '+usd2(Math.abs(d))+'.'}
function doSell(){
  const i=items.find(x=>x.id==sellId);if(!i)return;
  if($('sprice').value===''||+$('sprice').value<0){$('shint').textContent='Enter the total you received for this sale.';return}
  const q=i.qty||1,sq=sellQty(i),price=r2(+$('sprice').value),date=$('sdate').value||today();
  let keepId=null;
  if(sq<q){
    const cost=+i.cost||0,sc=r2(cost*sq/q);let nid=Date.now();while(items.some(x=>x.id===nid))nid++;
    const part=Object.assign({},i,{id:nid,qty:sq,cost:sc,sold:{date,price}});
    i.qty=q-sq;i.cost=r2(cost-sc);items.unshift(part);keepId=i.id;
  }else i.sold={date,price};
  const sib=held().find(x=>groupKey(x)===groupKey(i));
  save();render();$('sdlg').close();sellId=null;
  if($('idlg').open){if(keepId)detail(keepId,'entry');else if(sib)detail(sib.id,'group');else $('idlg').close()}
}
function unsell(id){const i=items.find(x=>x.id==id);if(!i)return;delete i.sold;save();render()}
document.addEventListener('toggle',e=>{if(e.target&&e.target.id==='soldd')soldOpen=e.target.open},true);

/* export, restore */
function csvCell(v){let s=v==null?'':String(v);if(typeof v==='string'&&/^[=+\-@\t\r]/.test(s))s="'"+s;return /[",\n\r]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s}
function buildCsv(){
  const head=['Status','Type','Name','Metal','Purity','Troy oz each','Quantity','Year','Mint','Series','Grade','Cert number','Date bought','Bought from','Stored','Notes','Paid total','Value now','Gain or loss','Sold date','Sold for'];
  const rows=items.map(i=>{const sold=!!i.sold,paid=+i.cost||0;
    return [sold?'Sold':'Held',i.kind==='crypto'?'Crypto ('+(CN[i.coin]||['',''])[1]+')':i.kind==='stock'?'Private stock':i.kind==='note'?'Paper currency':i.kind==='coin'?'Coin':'Bullion',i.name,i.metal||(i.kind==='coin'&&i.asw?'silver':''),i.purity||'',i.oz||'',i.kind==='crypto'?(+(i.cbal&&i.cbal.amt)||0):i.kind==='stock'?(+i.shares||0):(i.qty||1),i.year||'',i.mint||'',i.series||'',i.grade||'',i.cert||'',i.date||'',i.dealer||'',i.loc||'',i.notes||'',paid,sold?'':r2(val(i)),sold?r2(i.sold.price-paid):r2(val(i)-paid),sold?i.sold.date:'',sold?i.sold.price:''].map(csvCell).join(',')});
  return '﻿'+[head.join(','),...rows].join('\r\n');
}
async function exportData(kind){
  const msg=$('xmsg');
  try{
    const data=kind==='csv'?buildCsv():JSON.stringify(await api('GET','/api/export'),null,1);
    const fn='smith-vault-'+(kind==='csv'?'collection-':'backup-')+today()+(kind==='csv'?'.csv':'.json');
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([data],{type:kind==='csv'?'text/csv':'application/json'}));a.download=fn;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),4000);msg.textContent='Started download of '+fn+'.';
  }catch(err){msg.textContent='Could not export. '+err.message}
}
function sanitizeBackup(d){
  if(!d||typeof d!=='object'||!Array.isArray(d.items))throw new Error('This is not a Vault backup file.');
  const KINDS=['bullion','coin','note','stock','crypto'],METALS=['gold','silver','platinum','palladium'];
  const imgOk=s=>typeof s==='string'&&/^data:image\/(jpeg|png|webp|gif);base64,[A-Za-z0-9+\/=]+$/.test(s);
  const num=(v,f=0)=>Number.isFinite(+v)&&v!==null&&v!==''?+v:f,txt=v=>typeof v==='string'?v.slice(0,200):'',ymd=v=>/^\d{4}-\d{2}-\d{2}$/.test(v||'')?v:'';
  const out=[],seen=new Set();let skipped=0;
  d.items.forEach((r,n)=>{
    if(!r||typeof r!=='object'||!KINDS.includes(r.kind)||typeof r.name!=='string'||!r.name.trim()||(r.kind==='bullion'&&!METALS.includes(r.metal))||(r.kind==='crypto'&&!CN[r.coin])){skipped++;return}
    let id=Math.floor(num(r.id,0));if(!id||seen.has(id))id=Date.now()+n;while(seen.has(id))id++;seen.add(id);
    const it={id,added:num(r.added,Date.now()),kind:r.kind,name:txt(r.name).trim(),cost:Math.max(0,num(r.cost)),qty:Math.max(1,Math.floor(num(r.qty,1))),date:ymd(r.date),dealer:txt(r.dealer),cert:txt(r.cert),loc:txt(r.loc),notes:txt(r.notes)};
    if(r.kind==='crypto')Object.assign(it,{coin:r.coin,addrs:Array.isArray(r.addrs)?r.addrs.filter(a=>typeof a==='string').slice(0,20):[]});
    else if(r.kind==='bullion')Object.assign(it,{metal:r.metal,purity:Math.min(1,Math.max(0,num(r.purity,.999))),oz:Math.max(0,num(r.oz)),sbuy:Math.max(0,num(r.sbuy))});
    else{Object.assign(it,{series:txt(r.series),grade:txt(r.grade),value:Math.max(0,num(r.value))});
      if(r.kind==='coin')Object.assign(it,{ctype:txt(r.ctype),asw:Math.max(0,num(r.asw)),year:txt(r.year).slice(0,4),mint:txt(r.mint).slice(0,2),follow:!!r.follow})}
    if(imgOk(r.img))it.img=r.img;
    if(r.sold&&typeof r.sold==='object'&&Number.isFinite(+r.sold.price)&&r.sold.price!==null)it.sold={date:ymd(r.sold.date)||today(),price:Math.max(0,+r.sold.price)};
    out.push(it)});
  const sp={};METALS.forEach(m=>{const v=d.spot&&+d.spot[m];sp[m]=v>0?v:spot[m]});
  const g=Object.create(null);if(d.gp&&typeof d.gp==='object')Object.keys(d.gp).forEach(t=>{if(d.gp[t]&&typeof d.gp[t]==='object'){g[t]=Object.create(null);Object.keys(d.gp[t]).forEach(k=>{const v=d.gp[t][k];if(v!==null&&v!==''&&Number.isFinite(+v)&&+v>=0)g[t][k]=+v})}});
  const ti=Object.create(null);if(d.typeImg&&typeof d.typeImg==='object')Object.keys(d.typeImg).forEach(k=>{if(imgOk(d.typeImg[k]))ti[k]=d.typeImg[k]});
  return {items:out,spot:sp,gp:g,typeImg:ti,skipped};
}
function readBackup(f){
  const msg=$('rmsg');pendingRestore=null;$('rbtns').hidden=true;
  if(f.size>80e6){msg.textContent='That file is too large to be a Vault backup.';return}
  f.text().then(t=>{const raw=JSON.parse(t),r=sanitizeBackup(raw);pendingRestore={raw};
    msg.textContent='Found '+r.items.length+' entries'+(r.skipped?' ('+r.skipped+' skipped because they were incomplete)':'')+'. Restoring replaces everything now in your vault.';$('rbtns').hidden=false})
  .catch(e=>{msg.textContent=e instanceof SyntaxError||!e||!e.message?'That file could not be read as a Vault backup.':e.message});
}
async function doRestore(){
  if(!pendingRestore)return;const raw=pendingRestore.raw,m=$('rmsg');m.textContent='Restoring…';
  try{const r=await api('POST','/api/restore',raw);applyState(await api('GET','/api/state'));
    pendingRestore=null;$('rbtns').hidden=true;$('rfile').value='';m.textContent='Restored '+r.count+' entries'+(r.skipped?' ('+r.skipped+' skipped because they were incomplete)':'')+'.';gdraw();render()}
  catch(e){m.textContent=e.message}
}

/* app lock */
let pinHash='',pinLen=0;try{pinHash=localStorage.getItem('vault-pin')||'';pinLen=+localStorage.getItem('vault-pinlen')||0}catch(e){}
const hashPin=async s=>{try{const b=await crypto.subtle.digest('SHA-256',new TextEncoder().encode('vault:'+s));return [...new Uint8Array(b)].map(x=>x.toString(16).padStart(2,'0')).join('')}catch(e){let n=0;for(const c of 'vault:'+s)n=(n*31+c.charCodeAt(0))|0;return 'x'+n}};
/* Dots come from styling, so the page never holds a password box a password manager could latch onto. Browsers without it fall back to a real one only while the lock shows. */
const DISC=!!(window.CSS&&CSS.supports&&CSS.supports('-webkit-text-security','disc'));
function lockNow(){if(!pinHash)return;if(!DISC)$('pin').type='password';document.querySelectorAll('dialog[open]').forEach(d=>d.close());clearBoxes();document.documentElement.dataset.locked='1';$('lock').hidden=false;$('pin').value='';$('pinerr').textContent='';setTimeout(()=>$('pin').focus(),30)}
let pinFails=0;
async function tryUnlock(){
  const h=await hashPin($('pin').value);
  if(h===pinHash){pinFails=0;$('pin').value='';$('pin').blur();if(document.activeElement&&document.activeElement.blur)document.activeElement.blur();delete document.documentElement.dataset.locked;$('lock').hidden=true;$('pin').type='text';$('pinerr').textContent='';window.scrollTo(0,0)}
  else{pinFails++;$('pin').value='';$('pinerr').textContent='That PIN does not match.';await new Promise(r=>setTimeout(r,Math.min(pinFails,5)*400))}
}
/* Opens by itself on the last digit. The length is remembered when the PIN is set; for a PIN set before that,
   it opens as soon as the digits match and only complains at 8 digits or when you press Unlock. */
async function autoPin(){
  const v=$('pin').value;if(!/^\d{4,8}$/.test(v))return;
  if(pinLen){if(v.length===pinLen)tryUnlock();return}
  if(v.length===8)return tryUnlock();
  const h=await hashPin(v);if($('pin').value===v&&h===pinHash)tryUnlock();
}
async function pinAction(a){
  if(a==='now'){$('ddlg').close();lockNow();return}
  if(a==='off'){pinHash='';pinLen=0;try{localStorage.removeItem('vault-pin');localStorage.removeItem('vault-pinlen')}catch(e){}drawData();$('pinmsg').textContent='App lock is off.';return}
  if(a==='set'){
    const v=$('pinNew').value.trim();if(!/^\d{4,8}$/.test(v)){$('pinmsg').textContent='Use 4 to 8 digits.';return}
    const h=await hashPin(v);try{localStorage.setItem('vault-pin',h)}catch(e){$('pinmsg').textContent='This browser would not store the PIN.';return}
    pinHash=h;pinLen=v.length;try{localStorage.setItem('vault-pinlen',v.length)}catch(e){}drawData();$('pinmsg').textContent='App lock is on. Vault will ask for this PIN each time it opens.';
  }
}
let spSel=null,spData=null;
const customForm=c=>`<label>Web address (https). Use {key} where the key goes<input id="cuUrl" value="${esc(c.url)}" placeholder="https://example.com/prices?key={key}"></label><div class="two"><label>Header name (optional)<input id="cuHdr" value="${esc(c.header)}" placeholder="Authorization"></label><label>Header value<input id="cuHval" value="${esc(c.header_value)}" placeholder="Bearer {key}"></label></div><p class="ld">Where each price sits in the response, for example data.rates.XAU</p><div class="two">${['gold','silver','platinum','palladium'].map(m=>`<label>${META[m][0]}<input id="cuP_${m}" value="${esc(c.paths[m])}"></label>`).join('')}</div><div class="two"><label>Price is per<select id="cuUnit">${[['toz','troy ounce'],['gram','gram'],['kg','kilogram']].map(u=>`<option value="${u[0]}"${c.unit===u[0]?' selected':''}>${u[1]}</option>`).join('')}</select></label><label class="chk"><input id="cuInv" type="checkbox"${c.invert?' checked':''}> The feed gives metal per dollar</label></div>`;
async function drawSpot(){
  const box=$('spui');
  if(!spData){box.innerHTML='<p class="ld">Loading…</p>';try{spData=await api('GET','/api/spot/providers')}catch(e){box.innerHTML='<p class="ld errmsg">'+esc(e.message)+'</p>';return}}
  if(!spSel)spSel=spData.selected;
  const P=spData.providers,cur=P.find(p=>p.id===spSel)||P[0];
  const chips=P.map(p=>`<button type="button" data-spsel="${p.id}" aria-pressed="${p.id===cur.id}" style="background:var(--panel);color:var(--text)"><b>${esc(p.name)}</b><small>${p.selected?'In use':!p.needs_key&&p.id!=='manual'?'Free, no key':p.configured?'Ready':p.id==='manual'?'Type prices in by hand':'Needs setup'}</small></button>`).join('');
  let f=`<p class="ld" style="margin-top:12px">${esc(cur.note)}${cur.site?` <a class="lk" style="margin:0" href="${esc(cur.site)}" target="_blank" rel="noopener">${esc(cur.site.replace('https://',''))}</a>`:''}</p>`;
  if(cur.live){
    const L=[[30,'30 seconds'],[60,'1 minute'],[120,'2 minutes'],[300,'5 minutes'],[900,'15 minutes'],[1800,'30 minutes'],[3600,'1 hour']],now=spData.live_sec||30;
    f+=`<div class="spform"><label>Refresh prices every<select id="spLive">${L.map(x=>`<option value="${x[0]}"${x[0]===now?' selected':''}>${x[1]}</option>`).join('')}${L.some(x=>x[0]===now)?'':`<option value="${now}" selected>${Math.round(now/60)} minutes</option>`}</select></label><p class="use">30 seconds is the fastest. A slower pace is easier on the free service; your app checks for new prices every 15 seconds either way.</p></div>`;
  }else if(cur.id!=='manual'){
    const b=cur.budget;
    f+=`<div class="spform">`+(!cur.needs_key?'':cur.key_from_env?`<p class="ld">The key is set in the server's .env file.</p>`:`<label>${cur.id==='custom'?'Key (optional, used where the address or header has {key})':'API key'}<input id="spKey" type="password" autocomplete="off" placeholder="${cur.key_saved?'Saved. Paste a new key to replace it':'Paste your key'}"></label>`)
      +`<label>Monthly call budget<input id="spCap" type="number" min="0" max="100000" value="${b.cap}"></label><p class="use">Used ${b.used} of ${b.cap} this month. Each refresh uses ${b.calls_per_refresh} call${b.calls_per_refresh>1?'s':''}. Set the budget to your plan's real limit so the app stops before you pay for extra.</p>`
      +(cur.id==='custom'?customForm(spData.custom):'')+`</div>`;
  }
  f+=`<div class="picbtns" style="margin-top:12px"><button type="button" class="pbtn gold" data-spsave="1">${cur.selected?'Save changes':'Use '+esc(cur.name)}</button></div><p class="ld" id="spmsg" role="status" style="margin-top:8px"></p>`;
  box.innerHTML='<div class="chips">'+chips+'</div>'+f;quietPM(box);
}
async function spSave(){
  const msg=$('spmsg'),cur=spData.providers.find(p=>p.id===spSel),body={provider:spSel};
  const say=(t,bad)=>{const m=$('spmsg');if(m){m.className='ld '+(bad?'errmsg':'okmsg');m.textContent=t}};
  if(cur.live&&$('spLive'))body.live_sec=+$('spLive').value;
  else if(cur.id!=='manual'){const k=$('spKey');if(k&&k.value.trim())body.key=k.value.trim();const c=$('spCap');if(c&&c.value!=='')body.monthly_cap=+c.value}
  if(spSel==='custom')body.custom={url:$('cuUrl').value.trim(),header:$('cuHdr').value.trim(),header_value:$('cuHval').value.trim(),paths:Object.fromEntries(['gold','silver','platinum','palladium'].map(m=>[m,$('cuP_'+m).value.trim()])),unit:$('cuUnit').value,invert:$('cuInv').checked};
  let out='Saved.',bad=false;
  try{
    spData=await api('PUT','/api/spot/provider',body);spSel=spData.selected;
    const now=spData.providers.find(p=>p.id===spSel);
    if(now.configured&&now.id!=='manual'){
      try{const r=await api('POST','/api/spot/refresh');setSpot(r);out=r.refreshed===false?'Saved. '+r.reason:'Saved. Prices updated.'}
      catch(e){out='Saved, but the first fetch failed: '+e.message;bad=true}
    }else setSpot(await api('GET','/api/spot'));
    spMsg='';render();
  }catch(e){out=e.message;bad=true}
  await drawSpot();say(out,bad);
}
function drawNum(){
  const n=settings.numista||{},p=settings.images_policy;
  $('numui').innerHTML=(n.key_from_env?'<p class="ld">The key is set in the server\'s .env file.</p>':`<label>Numista API key<input id="nKey" type="password" autocomplete="off" placeholder="${n.configured?'Saved. Paste a new key to replace it':'Paste your key'}"></label><div class="picbtns" style="margin-top:10px"><button type="button" class="pbtn gold" data-nkey="1">Save key</button></div>`)
    +`<p class="use">Used ${n.used||0} of ${n.limit||2000} Numista requests this month.</p><h4 class="ls">Pictures</h4><div class="chips">${POL.map(x=>`<button type="button" data-pol="${x[0]}" aria-pressed="${x[0]===p}" style="background:var(--panel);color:var(--text)"><b>${x[1]}</b><small>${x[2]}</small></button>`).join('')}</div><div class="picbtns" style="margin-top:12px"><button type="button" class="pbtn" data-nrecheck="1"${n.configured?'':' disabled'}>Re-check pictures and licenses</button></div><h4 class="ls">Prices</h4><div class="chips">${[['auto','Update every 24 hours','Fetches Numista prices once a day'],['manual','Only when I ask','No automatic updates']].map(x=>`<button type="button" data-nmode="${x[0]}" aria-pressed="${x[0]===(n.prices_mode||'auto')}" style="background:var(--panel);color:var(--text)"><b>${x[1]}</b><small>${x[2]}</small></button>`).join('')}</div><div class="picbtns" style="margin-top:12px"><button type="button" class="pbtn gold" data-nprices="1"${n.configured?'':' disabled'}>Update Numista prices now</button></div><p class="ld" style="margin-top:8px">${n.prices_ts?'Last updated '+new Date(n.prices_ts*1000).toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})+'.':'Not updated yet.'} Items with your own price are skipped.</p><p class="ld" id="nmsg" role="status" style="margin-top:8px"></p>`;
}
const nsay=(t,bad)=>{const m=$('nmsg');if(m){m.className='ld '+(bad?'errmsg':'okmsg');m.textContent=t}};
async function nSaveKey(){const k=$('nKey');if(!k||!k.value.trim())return nsay('Paste your key first.',true);
  try{settings=await api('PUT','/api/settings',{numista_key:k.value.trim()});drawNum();nsay('Key saved.')}catch(e){nsay(e.message,true)}}
async function setPolicy(v){try{settings=await api('PUT','/api/settings',{images_policy:v});render();drawNum();applyFont()}catch(e){nsay(e.message,true)}}
async function setMode(v){try{settings=await api('PUT','/api/settings',{numista_prices_mode:v});drawNum()}catch(e){nsay(e.message,true)}}
async function nPrices(){nsay('Updating prices…');try{const r=await api('POST','/api/numista/prices');applyState(await api('GET','/api/state'));render();drawNum();
  nsay('Updated '+r.updated+' item'+(r.updated===1?'':'s')+(r.skipped?', skipped '+r.skipped+' with your own price':'')+(r.failed?', '+r.failed+' failed':'')+'.'+(r.msg?' '+r.msg:''),!!r.failed)}catch(e){nsay(e.message,true)}}
async function nRecheck(){nsay('Checking…');try{const r=await api('POST','/api/numista/recheck');applyState(await api('GET','/api/state'));render();drawNum();
  nsay('Checked '+r.checked+' coin'+(r.checked===1?'':'s')+'.'+(r.license_changed.length?' '+r.license_changed.length+' license'+(r.license_changed.length===1?' changed':'s changed')+'.':''))}catch(e){nsay(e.message,true)}}
function closeMenu(focus){const m=$('menu');if(m.hidden)return;m.hidden=true;$('menuBtn').setAttribute('aria-expanded','false');if(focus)$('menuBtn').focus()}
function toggleMenu(){const m=$('menu');if(!m.hidden)return closeMenu(true);$('outBtn').hidden=authInfo.mode!=='password';m.hidden=false;$('menuBtn').setAttribute('aria-expanded','true');m.querySelector('button:not([hidden])').focus()}
document.addEventListener('keydown',e=>{const m=$('menu');if(m.hidden)return;
  if(e.key==='Escape'){closeMenu(true);return}
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();const b=[...m.querySelectorAll('button:not([hidden])')],i=b.indexOf(document.activeElement);b[(i+(e.key==='ArrowDown'?1:-1)+b.length)%b.length].focus()}});
function drawAuth(msg,bad,form){
  const on=authInfo.mode==='password',f=form||'';
  $('authui').innerHTML=(on?`<p class="ld" style="color:var(--text)">A password is required${authInfo.username?'. User name: <b>'+esc(authInfo.username)+'</b>':''}.</p>`:'<p class="ld" style="color:var(--text)">No password is required. Anyone who can reach this address can open the vault.</p>')
    +`<div class="spform">${on?'<label>Current password<input id="auCur" type="password" autocomplete="current-password"></label>':''}<label>${on?'New user name':'User name'}<input id="auUser" autocomplete="username" value="${esc(authInfo.username||'')}"></label><label>${on?'New password':'Password'} (8 or more characters)<input id="auPw" type="password" autocomplete="new-password"></label><label>Type it again<input id="auPw2" type="password" autocomplete="new-password"></label></div>`
    +`<div class="picbtns" style="margin-top:10px"><button type="button" class="pbtn gold" data-auset="1">${on?'Change sign-in':'Require a password'}</button>${on?'<button type="button" class="pbtn" data-auoff="1">Turn password off</button><button type="button" class="pbtn" data-aulogout="1">Sign out</button>':''}</div>`
    +`<p class="ld ${bad?'errmsg':'okmsg'}" id="aumsg" role="status" style="margin-top:8px">${msg?esc(msg):''}</p>`;
}
async function authSet(){
  const pw=$('auPw').value;if(pw!==$('auPw2').value)return drawAuth('The two passwords do not match.',true);
  try{const r=await api('POST','/api/auth/change',{mode:'password',username:$('auUser').value,password:pw,current:$('auCur')?$('auCur').value:''});
    authInfo={mode:r.mode,username:r.username};drawAuth('Saved. Other devices will be asked to sign in again.')}catch(e){drawAuth(e.message,true)}
}
async function authOff(){
  if(!confirm('Turn the password off? Anyone who can reach this address will be able to open the vault.'))return;
  try{const r=await api('POST','/api/auth/change',{mode:'none',current:$('auCur')?$('auCur').value:''});authInfo={mode:r.mode,username:''};drawAuth('The password is off.')}catch(e){drawAuth(e.message,true)}
}
async function authOut(){try{await api('POST','/api/logout')}catch(e){}location.href='/signin.html'}
let updInfo=null;
function drawUpd(msg,bad){
  let h='<p class="ld">Version '+esc(ver)+'</p>';
  if(!canUpdate)h+='<p class="ld">To update from here, set a password (VAULT_PASSWORD) on the server. You can also run <b>smith-vault-update</b> on the server.</p>';
  else{
    h+='<div class="picbtns"><button type="button" class="pbtn" data-updcheck="1">Check for updates</button>'+(updInfo&&updInfo.behind?'<button type="button" class="pbtn gold" data-updapply="1">Update now</button>':'')+'</div>';
    if(updInfo)h+=updInfo.behind?`<p class="ld" style="margin-top:8px">${updInfo.behind} update${updInfo.behind>1?'s':''} available. The database is backed up first.</p><ul class="ld">${updInfo.changes.map(c=>'<li>'+esc(c)+'</li>').join('')}</ul>`:'<p class="ld" style="margin-top:8px">You have the latest version.</p>';
  }
  h+=`<p class="ld ${bad?'errmsg':''}" id="umsg" role="status" style="margin-top:8px">${msg?esc(msg):''}</p>`;
  $('updui').innerHTML=h;
}
async function updCheck(){drawUpd('Checking…');try{updInfo=await api('GET','/api/update/check');drawUpd()}catch(e){drawUpd(e.message,true)}}
async function updApply(){
  drawUpd('Updating…');
  try{
    const r=await api('POST','/api/update/apply');
    if(!r.updated){updInfo=r;return drawUpd('Already up to date.')}
    drawUpd('Updated. Restarting…');
    for(let n=0;n<40;n++){await new Promise(ok=>setTimeout(ok,1500));try{const v=await fetch('/healthz',{cache:'no-store'});if(v.ok){const x=await api('GET','/api/rev');if(x.version!==ver){location.reload();return}}}catch(e){}}
    drawUpd('Updated. Reload the page to use the new version.');
  }catch(e){drawUpd(e.message,true)}
}
async function saveName(){
  const m=$('ownmsg');
  try{settings=await api('PUT','/api/settings',{owner_name:$('ownName').value});applyBrand(settings.owner_name);$('ownName').value=settings.owner_name;m.className='ld okmsg';m.textContent='Saved. Your other devices will pick it up.'}
  catch(e){m.className='ld errmsg';m.textContent=e.message}
}
/* the top-bar refresh button: a Home Screen app on iPhone has no pull-to-refresh, so this does the same job.
   It waits for unsaved changes to reach the server first, then reloads (fresh data, newest app files, update check). */
function refreshApp(){const b=$('refreshBtn');if(b.disabled)return;b.disabled=true;b.classList.add('spin');
  let done=false;const go=()=>{if(!done){done=true;reloadApp()}};pending.then(go,go);setTimeout(go,8000)}
function reloadApp(){const go=()=>location.reload();if(navigator.serviceWorker)navigator.serviceWorker.getRegistration().then(r=>r?r.update():0).then(go,go);else go()}
function drawData(){
  $('ownName').value=settings.owner_name||'';$('ownmsg').textContent='';
  drawSpot();drawNum();drawCry();drawUpd();drawAuth();quietPM($('ddlg'));
  $('lockui').innerHTML=(pinHash
    ?`<p class="ld" style="color:var(--text)">App lock is on.</p><div class="picbtns"><button type="button" class="pbtn" data-pin="now">Lock now</button><button type="button" class="pbtn" data-pin="off">Turn off lock</button></div><label>Change PIN (4 to 8 digits)<input id="pinNew" type="password" inputmode="numeric" autocomplete="off"></label><div class="picbtns" style="margin-top:10px"><button type="button" class="pbtn" data-pin="set">Change PIN</button></div>`
    :`<label>New PIN (4 to 8 digits)<input id="pinNew" type="password" inputmode="numeric" autocomplete="off"></label><div class="picbtns" style="margin-top:10px"><button type="button" class="pbtn gold" data-pin="set">Turn on lock</button></div>`)+`<p class="ld" id="pinmsg" role="status" style="margin-top:8px"></p>`;
}
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.id==='pin')tryUnlock()});
$('ctype').innerHTML=COINS.map(c=>`<option data-asw="${c[1]}">${c[0]}</option>`).join('');
$('gtype').innerHTML=CTYPES.map(c=>`<option>${c}</option>`).join('');
$('grades').innerHTML=GRADES.map(g=>`<option value="${g}">`).join('');
gdraw();
const FONTS=[['Cormorant, old-style',"'Cormorant Garamond',Georgia,serif",'normal'],['Cormorant, lining',"'Cormorant Garamond',Georgia,serif",'lining-nums'],['Playfair Display',"'Playfair Display',Georgia,serif",'lining-nums'],['Bodoni Moda',"'Bodoni Moda',Georgia,serif",'lining-nums'],['Cinzel',"Cinzel,Georgia,serif",'lining-nums'],['Libre Caslon',"'Libre Caslon Text',Georgia,serif",'lining-nums'],['Manrope',"'Manrope',system-ui,sans-serif",'lining-nums']];
const KEYS=['bg','panel','line','text','mute','gold','gold2','silver','plat','pall','paper','up','down'];
const PAL=[['Vault charcoal',{bg:'#141318',panel:'#1c1b21',line:'#33313a',text:'#ece8df',mute:'#9a96a0'},'dark'],
['Midnight sapphire',{bg:'#0d1422',panel:'#141d30',line:'#27344f',text:'#e6ebf5',mute:'#8f9ab0'},'dark'],
['Emerald study',{bg:'#0e1a15',panel:'#15251e',line:'#2a3f35',text:'#e8efe6',mute:'#93a89b'},'dark'],
['Burgundy cellar',{bg:'#1c1014',panel:'#26161b',line:'#43262e',text:'#f1e6e3',mute:'#ad9498'},'dark'],
['Walnut and brass',{bg:'#1a130d',panel:'#241b13',line:'#41331f',text:'#efe5d3',mute:'#a8987f'},'dark'],
['Ivory parchment',{bg:'#f4f0e6',panel:'#fffdf7',line:'#ddd3bc',text:'#2a2619',mute:'#76705f',gold:'#926c1c',gold2:'#6b4f12',silver:'#6c727c',plat:'#2f6fb0',pall:'#7a4fc0',paper:'#b4532a',up:'#3f7d55',down:'#b0303f'},'light'],
['Pearl and silver',L({bg:'#eef0f3',panel:'#fbfcfd',line:'#d3d8e0',text:'#1f2430',mute:'#6a7280'}),'light'],
['Sage garden',L({bg:'#eef1e8',panel:'#fafcf6',line:'#d5dcc8',text:'#232a1f',mute:'#6d7762'}),'light'],
['Blush linen',L({bg:'#f6ece8',panel:'#fffaf8',line:'#e4d3cc',text:'#2c2020',mute:'#7d6b68'}),'light'],
['Sandstone',L({bg:'#ebe0cc',panel:'#f8f1e2',line:'#d4c4a3',text:'#2d2516',mute:'#78694d'}),'light'],
['Sky mist',L({bg:'#e9eff6',panel:'#f8fbfe',line:'#cbd7e5',text:'#1c2533',mute:'#66758a'}),'light']];
function L(o){return Object.assign({gold:'#926c1c',gold2:'#6b4f12',silver:'#6c727c',plat:'#2f6fb0',pall:'#7a4fc0',paper:'#b4532a',up:'#3f7d55',down:'#b0303f'},o)}
const CG="'Cormorant Garamond',Georgia,serif",MA="'Manrope',system-ui,sans-serif",LC="'Libre Caslon Text',Georgia,serif";
const FS=[['Heritage',CG,MA,0],['Heritage, lining numbers',CG,MA,1],['Playfair',"'Playfair Display',Georgia,serif",MA,2],['Bodoni',"'Bodoni Moda',Georgia,serif",MA,3],['Inscription',"Cinzel,Georgia,serif",MA,4],['Caslon',LC,LC,5],['Modern',MA,MA,6]];
const PROF=[['Heritage vault',0,0],['Midnight banker',1,2],['Emerald estate',2,3],['Roman treasury',3,4],['Counting house',4,5],['Daylight ledger',5,1],['Pearl exchange',6,2],['Garden ledger',7,5],['Blush atelier',8,3],['Sandstone archive',9,4],['Sky bank',10,6]];
const ART=[['Side watermark','side','Most of the coin, faint, coming in from the right edge'],['Soft watermark','mark','Large, faint, and monochrome'],['Quarter medallion','corner','A quarter of the coin in the lower corner'],['Gilded medal','medal','A small round medal with a metal ring'],['Edge fade','fade','The image fades in from the right edge'],['No images','off','Clean cards, text only']];
/* ---- automatic light and dark: the daytime profile while the sun is up where this device is, the night profile after sunset.
   On/off and the two profiles are shared with every device (settings.look.auto, profiles kept by name). The position stays on
   this device only (localStorage vault-geo, rounded to about 1 km) and is never sent to the server, so a phone on a trip follows
   its own sunset. Without a position the time zone gives a rough one. The sun's height is worked out here (low-precision solar
   formula, good to about a minute); sunrise/sunset = upper edge of the sun at the horizon (-0.833 degrees). */
let auto={on:false,day:'Daylight ledger',night:'Heritage vault'},geo=null,geoMsg='',effKey='';
const profIx=n=>PROF.findIndex(r=>r[0]===n);
const profTone=k=>PAL[PROF[k][1]][2];
function sunAlt(t,lat,lon){const d=t/864e5-10957.5,rad=Math.PI/180;
  const g=(357.529+0.98560028*d)*rad,q=280.459+0.98564736*d,Lm=(q+1.915*Math.sin(g)+0.020*Math.sin(2*g))*rad,e=(23.439-0.00000036*d)*rad;
  const ra=Math.atan2(Math.cos(e)*Math.sin(Lm),Math.cos(Lm)),dec=Math.asin(Math.sin(e)*Math.sin(Lm));
  const ha=((280.46061837+360.98564736629*d)%360+lon)*rad-ra;
  return Math.asin(Math.sin(lat*rad)*Math.sin(dec)+Math.cos(lat*rad)*Math.cos(dec)*Math.cos(ha))/rad}
const isDay=(t,lat,lon)=>sunAlt(t,lat,lon)>-0.833;
/* the next sunrise or sunset after t (5-minute steps up to two days, then halved down to a few seconds); null in polar day/night */
function nextFlip(t,lat,lon){const d0=isDay(t,lat,lon);let a=t;
  for(let b=t+3e5;b<=t+1728e5;a=b,b+=3e5)if(isDay(b,lat,lon)!==d0){while(b-a>5e3){const m=(a+b)/2;if(isDay(m,lat,lon)===d0)a=m;else b=m}return b}
  return null}
const ZONES={'America/New_York':[40.71,-74.01],'America/Detroit':[42.33,-83.05],'America/Indiana/Indianapolis':[39.77,-86.16],'America/Kentucky/Louisville':[38.25,-85.76],
  'America/Chicago':[41.88,-87.63],'America/Denver':[39.74,-104.99],'America/Boise':[43.62,-116.2],'America/Phoenix':[33.45,-112.07],'America/Los_Angeles':[34.05,-118.24],
  'America/Anchorage':[61.22,-149.9],'Pacific/Honolulu':[21.31,-157.86],'America/Puerto_Rico':[18.47,-66.11],'America/Toronto':[43.65,-79.38],'America/Vancouver':[49.28,-123.12],
  'Europe/London':[51.51,-0.13],'Europe/Paris':[48.86,2.35],'Europe/Berlin':[52.52,13.4],'Asia/Tokyo':[35.68,139.69],'Australia/Sydney':[-33.87,151.21]};
function zoneGeo(){let z='';try{z=Intl.DateTimeFormat().resolvedOptions().timeZone||''}catch(e){}
  const c=ZONES[z];return c?{lat:c[0],lon:c[1],how:'zone'}:{lat:38,lon:-new Date().getTimezoneOffset()/4,how:'zone'}}
try{const g=JSON.parse(localStorage.getItem('vault-geo')||'null');if(g&&Number.isFinite(g.lat)&&Number.isFinite(g.lon)&&Math.abs(g.lat)<=90&&Math.abs(g.lon)<=180)geo={lat:g.lat,lon:g.lon,how:'gps'}}catch(e){}
const here=()=>geo||zoneGeo();
/* ask=true: the person tapped (the browser may ask permission). Location needs the https address; on a plain http address it is refused. */
function locate(ask){
  if(!navigator.geolocation||!window.isSecureContext){if(ask){geoMsg='Location only works on the https address of the vault. Using your time zone for now.';drawAuto()}return}
  navigator.geolocation.getCurrentPosition(p=>{geo={lat:Math.round(p.coords.latitude*100)/100,lon:Math.round(p.coords.longitude*100)/100,how:'gps'};
      try{localStorage.setItem('vault-geo',JSON.stringify(geo))}catch(e){}geoMsg='';applyFont()},
    ()=>{if(ask){geoMsg='Location was not allowed. Using your time zone instead, so the switch may be some minutes off.';drawAuto()}},
    {maximumAge:36e5,timeout:15000,enableHighAccuracy:false})}
/* follow the device when it travels: refresh quietly on open, only if location was allowed before (never prompts) */
function locateQuiet(){if(!auto.on||!navigator.permissions||!navigator.geolocation)return;
  navigator.permissions.query({name:'geolocation'}).then(s=>{if(s.state==='granted')locate(false)}).catch(()=>{})}
/* the colors and font set in use: the manual choice, or the daytime/night profile when automatic is on */
function effPS(){if(!auto.on)return[pi,si];const h=here(),k=profIx(isDay(Date.now(),h.lat,h.lon)?auto.day:auto.night);return k<0?[pi,si]:[PROF[k][1],PROF[k][2]]}
function setAuto(on){
  if(on&&!auto.on){const k=PROF.findIndex(r=>r[1]===pi&&r[2]===si);if(k>=0)auto[profTone(k)==='light'?'day':'night']=PROF[k][0]}
  auto.on=on;applyFont();saveLook();if(on&&!geo)locate(true)}
function drawAuto(){
  $('automode').innerHTML=[[0,'Always the same','The profile and colors you pick below'],[1,'Automatic','Light from sunrise, dark from sunset']].map(x=>`<button type="button" data-auto="${x[0]}" aria-pressed="${!!x[0]===auto.on}" style="background:var(--panel);color:var(--text)"><b>${x[1]}</b><small>${x[2]}</small></button>`).join('');
  $('profsec').hidden=$('palsec').hidden=$('sets').hidden=auto.on;
  $('fontnote').textContent=auto.on?'Headings and text follow the daytime and night profiles. The numbers font is still your pick.':'The typeface for headings and text, with a separate choice for numbers.';
  if(!auto.on){$('autoui').innerHTML='';return}
  const ch=(tone,cur,slot)=>PROF.map((r,k)=>[r,k]).filter(x=>profTone(x[1])===tone).map(([r,k])=>{const A=PAL[r[1]][1],B=FS[r[2]];
    return `<button type="button" data-autop="${slot}:${k}" aria-pressed="${r[0]===cur}" style="background:${A.bg};color:${A.text};border-color:${A.line}"><b style="font-family:${B[1]}">${esc(r[0])}</b><small style="font-family:${B[2]}">${esc(PAL[r[1]][0])}, ${esc(B[0])}</small></button>`}).join('');
  const h=here(),now=Date.now(),day=isDay(now,h.lat,h.lon),f1=nextFlip(now,h.lat,h.lon),f2=f1&&nextFlip(f1+6e4,h.lat,h.lon);
  const tm=t=>new Date(t).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'}),A=day?'Sunset':'Sunrise',B=day?'sunrise':'sunset';
  const line=f1?`${A} ${tm(f1)}${f2?`, then ${B} ${tm(f2)}`:''}.`:(day?'The sun does not set here today.':'The sun does not rise here today.');
  $('autoui').innerHTML=`<h4 class="ls">Daytime profile</h4><div class="chips" id="autoday">${ch('light',auto.day,'day')}</div><h4 class="ls">Night profile</h4><div class="chips" id="autonight">${ch('dark',auto.night,'night')}</div>
    <p class="ld" id="autonow" style="margin-top:12px;color:var(--text)">Showing the ${day?'daytime':'night'} profile. ${line} Times are ${h.how==='gps'?'for where this device is':'estimated from your time zone'}.</p>
    <div class="picbtns" style="margin-top:8px"><button type="button" class="pbtn" data-geo="1">${h.how==='gps'?'Update my location':'Use my location'}</button></div>
    <p class="ld" id="geomsg" role="status" style="margin-top:8px">${esc(geoMsg||'Your location stays on this device and is never sent to the vault. Each phone or computer uses its own.')}</p>`}
/* Appearance choices are saved on the server (settings.look) so they match on every device and survive the
   phone clearing its storage. The copy in localStorage only paints the right look before the vault has loaded.
   The card style is kept by name (art), not position; older copies stored a position (a) in the old list order. */
let fi=0,pi=0,si=0,ai=0,lo='tone',lookT=null,lookBusy=0;
function setLook(L){if(!L||typeof L!=='object')return;const ix=(v,n)=>Number.isInteger(v)&&v>=0&&v<n?v:0;
  pi=ix(L.p,PAL.length);si=ix(L.s,FS.length);fi=ix(L.n,FONTS.length);
  let k=ART.findIndex(x=>x[1]===L.art);if(k<0&&Number.isInteger(L.a))k=ART.findIndex(x=>x[1]===['corner','mark','medal','fade','off'][L.a]);ai=k<0?0:k;
  lo=['tone','gray','orig'].includes(L.l)?L.l:'tone';
  const A=L.auto&&typeof L.auto==='object'?L.auto:{},ok=(n,t)=>{const k=profIx(n);return k>=0&&profTone(k)===t};
  auto={on:A.on===true,day:ok(A.day,'light')?A.day:'Daylight ledger',night:ok(A.night,'dark')?A.night:'Heritage vault'}}
const lookOf=()=>({p:pi,s:si,n:fi,art:ART[ai][1],l:lo,auto:{on:auto.on,day:auto.day,night:auto.night}});
try{setLook(JSON.parse(localStorage.getItem('vault-look')||'null'))}catch(e){}
/* a choice was made here: save it for every device (short pause so clicking through the options sends one request) */
function saveLook(){clearTimeout(lookT);lookBusy++;lookT=setTimeout(()=>{const L=lookOf();
  api('PUT','/api/settings',{look:L}).then(r=>{settings=r}).catch(()=>{}).finally(()=>{lookBusy--})},400)}
const MC={gold:['#f3d77a','#926c1c'],silver:['#f7f9fc','#8a919c'],platinum:['#a9d0f5','#3b6fa3'],palladium:['#d3c0f5','#6f4fb0'],paper:['#f2a782','#8f4426'],stock:['#9fe0d0','#2f7d6d'],crypto:['#f5c58a','#a8601a']};
const POL=[['all','Numista, then mine','Numista pictures fill in wherever you have not added your own'],['licensed_only','Openly licensed only','Only Numista pictures whose license is stated'],['off','Only my pictures','Never download or show Numista pictures']];
const gph=g=>typeImg[groupKey(g[0])]||(g.find(x=>x.img)||{}).img||g.map(nimgUrl).find(Boolean)||ph(g[0]);
const isBar=i=>!!i&&i.kind==='bullion'&&/\b(bars?|ingots?|bricks?)\b/i.test(i.name||'');
/* A picture gets a frame with its own proportions when it is clearly wider or taller than square (a bar, a note); coins stay round.
   The size comes from the server (Numista pictures) or is measured here once the picture loads. */
const dimsCache=new Map();
function probe(url){if(dimsCache.has(url))return;dimsCache.set(url,null);const im=new Image();
  im.onload=()=>{if(im.naturalWidth&&im.naturalHeight){dimsCache.set(url,[im.naturalWidth,im.naturalHeight]);render()}};im.src=url}
function arOf(g,url){
  if(!url)return 0;
  if(/^data:/.test(url))return isBar(g[0])?1.667:0;
  let w=0,h=0;const x=g.find(y=>y.nimg&&y.nimg.w&&y.nimg.h&&nimgUrl(y)===url);
  if(x){w=x.nimg.w;h=x.nimg.h}else{const d=dimsCache.get(url);if(d){w=d[0];h=d[1]}else probe(url)}
  const r=w&&h?w/h:0;return r>=1.12?Math.min(r,2.4):r>0&&r<=0.89?Math.max(r,0.5):0}
const barOf=(g,url)=>arOf(g,url)>0;
const arSt=(g,url)=>{const a=arOf(g,url);return a?';--ar:'+a.toFixed(3):''};
/* paper money on a card: a wide picture, or the drawn note (draw) when there is none */
const noteCls=(g,url)=>g[0].kind!=='note'?'':/^data:/.test(url)?' bill draw':arOf(g,url)>1?' bill':'';
const arCls=(g,url)=>{const a=arOf(g,url);return a>1?' bar':a>0?' tall':''};
const ph=i=>{if(i.img)return i.img;const t=typeImg[groupKey(i)];if(t)return t;const nu=nimgUrl(i);if(nu)return nu;const c=MC[bucket(i)],d=`<defs><radialGradient id='g' cx='.35' cy='.3' r='.9'><stop offset='0' stop-color='${c[0]}'/><stop offset='1' stop-color='${c[1]}'/></radialGradient></defs>`;
  if(!i.img&&isBar(i))return 'data:image/svg+xml,'+encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 120'>${d}<polygon points='34,12 166,12 192,44 8,44' fill='${c[0]}'/><rect x='8' y='44' width='184' height='64' rx='6' fill='url(#g)'/><rect x='24' y='56' width='152' height='40' rx='3' fill='none' stroke='${c[1]}' stroke-width='2.5' opacity='.65'/><rect x='46' y='68' width='108' height='5' rx='2' fill='${c[1]}' opacity='.5'/><rect x='64' y='80' width='72' height='5' rx='2' fill='${c[1]}' opacity='.5'/></svg>`).replace(/'/g,'%27');
  if(i.kind==='crypto')return 'data:image/svg+xml,'+encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 200'>${d}<circle cx='100' cy='100' r='96' fill='url(#g)'/><circle cx='100' cy='100' r='82' fill='none' stroke='${c[1]}' stroke-width='3' opacity='.6'/><text x='100' y='132' text-anchor='middle' font-family='Georgia,serif' font-size='96' font-weight='700' fill='${c[1]}' opacity='.75'>${(MKC[i.coin]||['','₿'])[1]}</text></svg>`).replace(/'/g,'%27');
  if(i.kind==='stock')return 'data:image/svg+xml,'+encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 200'>${d}<rect x='22' y='34' width='156' height='132' rx='8' fill='url(#g)'/><rect x='34' y='46' width='132' height='108' rx='4' fill='none' stroke='${c[1]}' stroke-width='2.5' opacity='.7'/><rect x='56' y='64' width='88' height='7' rx='3' fill='${c[1]}' opacity='.6'/><rect x='68' y='80' width='64' height='5' rx='2' fill='${c[1]}' opacity='.45'/><circle cx='100' cy='120' r='18' fill='none' stroke='${c[1]}' stroke-width='3' opacity='.7'/><path d='M92 120l6 6 11-13' fill='none' stroke='${c[1]}' stroke-width='3' opacity='.7'/></svg>`).replace(/'/g,'%27');
  const b=i.kind==='note'?`<rect x='14' y='50' width='172' height='100' rx='8' fill='url(#g)'/><rect x='26' y='62' width='148' height='76' rx='4' fill='none' stroke='${c[1]}' stroke-width='2' opacity='.7'/><circle cx='100' cy='100' r='24' fill='none' stroke='${c[1]}' stroke-width='3' opacity='.7'/>`:`<circle cx='100' cy='100' r='96' fill='url(#g)'/><circle cx='100' cy='100' r='84' fill='none' stroke='${c[1]}' stroke-width='3' opacity='.6'/><circle cx='100' cy='100' r='62' fill='none' stroke='${c[1]}' stroke-width='2' opacity='.45'/><path d='M100 60l9 26 27 1-21 17 8 27-23-15-23 15 8-27-21-17 27-1z' fill='${c[1]}' opacity='.6'/>`;
  return 'data:image/svg+xml,'+encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 200 200'>${d}${b}</svg>`).replace(/'/g,'%27')};
function shrink(f){return new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>{const im=new Image();im.onload=()=>{const k=Math.min(1,480/Math.max(im.width,im.height)),c=document.createElement('canvas');c.width=Math.max(1,im.width*k);c.height=Math.max(1,im.height*k);c.getContext('2d').drawImage(im,0,0,c.width,c.height);c.toBlob(b=>b?ok(b):no(),'image/jpeg',.82)};im.onerror=no;im.src=r.result};r.onerror=no;r.readAsDataURL(f)})}
const upload=b=>api('POST','/api/media',b).then(r=>r.url);
function applyFont(){const E=effPS(),f=FONTS[fi]||FONTS[0],P=PAL[E[0]]||PAL[0],F=FS[E[1]]||FS[0],s=document.documentElement.style;effKey=E.join();
  KEYS.forEach(k=>s.removeProperty('--'+k));Object.entries(P[1]).forEach(([k,v])=>s.setProperty('--'+k,v));document.documentElement.dataset.theme=P[2];s.setProperty('--ongold',P[2]==='light'?'#fff':'#1a1408');s.setProperty('--stock',P[2]==='light'?'#2f7d6d':'#4fae9b');s.setProperty('--crypto',P[2]==='light'?'#a8601a':'#e8a35a');s.colorScheme=P[2];
  s.setProperty('--serif',F[1]);s.setProperty('--sans',F[2]);s.setProperty('--num',f[1]);s.setProperty('--numv',f[2]);
  try{localStorage.setItem('vault-look',JSON.stringify(lookOf()))}catch(e){}
  document.documentElement.dataset.art=ART[ai][1];
  try{if(items.length){renderStock();renderCrypto()}}catch(e){}
  $('psrc').innerHTML=POL.map(x=>`<button type="button" data-pol="${x[0]}" aria-pressed="${x[0]===settings.images_policy}" style="background:var(--panel);color:var(--text)"><b>${x[1]}</b><small>${x[2]}</small></button>`).join('');
  $('psnote').textContent='Your own pictures always come first. This is the same setting as under Numista in Data and security.';
  $('logos').innerHTML=[['tone','One tone','Light, matches the theme'],['gray','Grayscale','Shades of gray'],['orig','Original colors','As on the website']].map(x=>`<button type="button" data-lo="${x[0]}" aria-pressed="${x[0]===lo}" style="background:var(--panel);color:var(--text)"><b>${x[1]}</b><small>${x[2]}</small></button>`).join('');
  $('arts').innerHTML=ART.map((x,k)=>`<button data-a="${k}" aria-pressed="${k===ai}" style="background:var(--panel);color:var(--text)"><b>${x[0]}</b><small>${x[2]}</small></button>`).join('');
  $('profs').innerHTML=PROF.map((r,k)=>{const A=PAL[r[1]][1],B=FS[r[2]];return `<button data-r="${k}" aria-pressed="${r[1]===pi&&r[2]===si}" style="background:${A.bg};color:${A.text};border-color:${A.line}"><b style="font-family:${B[1]}">${r[0]}</b><small style="font-family:${B[2]}">${PAL[r[1]][0]}, ${B[0]}</small></button>`}).join('');
  $('pals').innerHTML=PAL.map((x,k)=>`<button data-p="${k}" aria-pressed="${k===pi}" style="background:${x[1].bg};color:${x[1].text};border-color:${x[1].line}"><b>${x[0]}</b><span style="display:flex;gap:4px;margin-top:6px"><i style="width:18px;height:8px;background:${x[1].panel};border:1px solid ${x[1].line}"></i><i style="width:18px;height:8px;background:${x[1].gold||'#e0b341'}"></i></span></button>`).join('');
  $('sets').innerHTML=FS.map((x,k)=>`<button data-s="${k}" aria-pressed="${k===si}" style="background:var(--panel);color:var(--text)"><b style="font-family:${x[1]}">${x[0]}</b><small style="font-family:${x[2]}">Body text 1,234</small></button>`).join('');
  $('fonts').innerHTML=FONTS.map((x,k)=>`<button aria-pressed="${k===fi}" data-f="${k}"><b style="font-family:${x[1]};font-variant-numeric:${x[2]}">$12,480.67</b><small>${x[0]}</small></button>`).join('');
  drawAuto()}
applyFont();
/* automatic light and dark: check once a minute and whenever the app comes back to the screen */
setInterval(()=>{if(auto.on&&effPS().join()!==effKey)applyFont()},6e4);
document.addEventListener('visibilitychange',()=>{if(document.hidden||!auto.on)return;locateQuiet();if(effPS().join()!==effKey)applyFont();else if($('ldlg').open)drawAuto()});
locateQuiet();
if(pinHash)lockNow();
if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js').catch(()=>{});
boot();

/* ---- private stock: shares x a price the owner enters. Kept out of the vault total; shown with its own total and an overall total. ---- */
const KSRC={sale:'last known sale',dividend:'quarterly dividend statement',book:'book value per share',appraisal:'formal appraisal',own:'my own estimate'};
const shr=n=>(+n||0).toLocaleString('en-US',{maximumFractionDigits:4});
const kOld=i=>!i.vdate||(Date.now()-new Date(i.vdate+'T12:00:00').getTime())>365*864e5;
let kid=0;
function stockCard(i){
  const v=val(i),d=v-(+i.cost||0),dv=divTot(i),url=i.img?logoUrl(i.img):ph(i);
  return `<article class="card stkcard" data-k="${i.id}" style="--c:var(--stock)"><div class="art${arCls([i],url)}${i.img&&lo!=='orig'?' logo':''}" style="--img:url('${url}')${arSt([i],url)}"></div><h3><button type="button" class="open" data-k="${i.id}">${esc(i.name)}</button></h3><p>${shr(i.shares)} shares at ${usd2(+i.value||0)}</p><p>${i.vdate?'Price as of '+fmtDate(i.vdate+'T12:00:00'):'No price date'} · ${KSRC[i.vsrc]||KSRC.own}${kOld(i)?' · <span class="old">over a year old</span>':''}</p>${dv?`<p>Dividends received ${usd2(dv)}</p>`:''}<div class="row"><b>${usd2(v)}</b></div><div class="foot"><button type="button" class="lk kup" data-ku="${i.id}">Update price</button><span class="gain ${d>=0?'g':'l'}" aria-label="${d>=0?'Gain':'Loss'} since purchase">${d>=0?'+':'−'}${usd(Math.abs(d))}</span></div></article>`;
}
function renderStock(){
  if(tab!=='all'&&tab!=='stock'){$('stk').innerHTML='';return}
  const all=stocks(),S=all.filter(i=>!qstr||i.name.toLowerCase().includes(qstr.toLowerCase())).sort((a,b)=>val(b)-val(a));
  if(qstr&&!S.length){$('stk').innerHTML='';return}
  const st=all.reduce((a,i)=>a+val(i),0);
  $('stk').innerHTML=`<div class="sech"><h2>Private stock<small>${all.length?all.length+(all.length===1?' holding':' holdings'):'none yet'}</small></h2><div class="r"><button type="button" id="kadd">Add stock</button>${all.length?`<b id="stktot">${usd(st)}</b>`:''}</div></div>`
   +(all.length?`<div class="grid">${S.map(stockCard).join('')}</div>`
     :`<p class="none">Shares that are not traded publicly, such as stock in a local bank. Use the Add stock button. They count toward your vault total under Private stock.</p>`);
}
function openStock(id){
  const i=id?items.find(x=>x.id==id&&x.kind==='stock'):null;kid=i?i.id:0;
  $('ktitle').textContent=i?'Edit private stock':'Add private stock';$('kmsg').textContent='';$('kdel').hidden=!i;
  $('kname').value=i?i.name:'';$('ksite').value=i&&i.site?i.site.replace(/^https:\/\//,'').replace(/\/$/,''):'';kImg=i&&i.img||'';$('kphoto').value='';showLogo(kImg?'':'');$('kshares').value=i?i.shares:'';$('kprice').value=i?i.value:'';$('kvdate').value=i?(i.vdate||''):today();
  $('kvsrc').value=i&&KSRC[i.vsrc]?i.vsrc:'sale';$('kcost').value=i?(i.cost||0):0;$('kdate').value=i?(i.date||''):'';$('knotes').value=i?(i.notes||''):'';
  const h=i&&i.vhist&&i.vhist.length?[...i.vhist].reverse():[];
  const dl=i&&i.divs&&i.divs.length?[...i.divs].reverse():[];
  $('khist').innerHTML=(h.length?'Earlier prices<table>'+h.map(x=>`<tr><td>${fmtDate(x.d+'T12:00:00')}${x.src?' · '+KSRC[x.src]:''}</td><td>${usd2(x.p)}</td></tr>`).join('')+'</table>':'')+(dl.length?'<div style="margin-top:10px">Dividends<table>'+dl.map(x=>`<tr><td>${fmtDate(x.d+'T12:00:00')} · ${usd2(x.ps)} per share on ${shr(x.sh)}</td><td>${usd2(x.ps*x.sh)}</td></tr>`).join('')+'</table></div>':'');
  $('kdlg').showModal();$(i?'kprice':'kname').focus();
}
function saveStock(){
  const name=$('kname').value.trim(),shares=+$('kshares').value,price=+$('kprice').value;
  if(!name){$('kmsg').textContent='Enter the company name.';return}
  if(!(shares>0)){$('kmsg').textContent='Enter how many shares you hold.';return}
  if(!(price>=0)||$('kprice').value===''){$('kmsg').textContent='Enter a price per share.';return}
  const f={site:kSite(),img:kImg||undefined,name,shares,value:price,vdate:$('kvdate').value||today(),vsrc:$('kvsrc').value,cost:Math.max(0,+$('kcost').value||0),date:$('kdate').value||'',notes:$('knotes').value.trim()};
  const ex=kid?items.find(x=>x.id==kid):null;
  if(!f.img)delete f.img;
  if(ex){if(!kImg)delete ex.img;if(+ex.value!==price&&ex.value!=null){ex.vhist=(ex.vhist||[]).concat({d:ex.vdate||today(),p:+ex.value,src:ex.vsrc||'own'}).slice(-60)}Object.assign(ex,f)}
  else{let id=Date.now();while(items.some(x=>x.id===id))id++;items.push(Object.assign({id,added:Date.now(),kind:'stock',qty:1,dealer:'',cert:'',loc:'',vhist:[]},f))}
  save();render();$('kdlg').close();
}
document.addEventListener('click',e=>{const t=e.target;
  if(t.id==='kadd')openStock(0);
  const r=t.closest&&!t.closest('[data-ku]')&&t.closest('[data-k]');if(r)openStock(r.dataset.k);
  if(t.id==='kcancel')$('kdlg').close();
  if(t.id==='kgo')saveStock();
  if(t.id==='kdel'&&kid){$('kdlg').close();askRemove(kid)}
});

/* quick price update after a new sale or a dividend statement; the previous price goes into the history */
const divTot=i=>(i.divs||[]).reduce((a,x)=>a+x.ps*x.sh,0);
let uid=0;
function openUpdate(id){
  const i=items.find(x=>x.id==id&&x.kind==='stock');if(!i)return;uid=i.id;
  $('uwhat').textContent=i.name+': now '+usd2(+i.value||0)+' per share'+(i.vdate?', as of '+fmtDate(i.vdate+'T12:00:00'):'')+'.';
  $('uprice').value='';$('udate').value=today();$('usrc').value='sale';$('udiv').value='';$('uhint').textContent='';updHint();
  $('udlg').showModal();$('uprice').focus();
}
function updHint(){
  const i=items.find(x=>x.id==uid);if(!i)return;$('udivLab').hidden=$('usrc').value!=='dividend';
  const p=+$('uprice').value,dv=+$('udiv').value;
  $('uhint').textContent=($('uprice').value!==''&&p>=0?'Your '+shr(i.shares)+' shares would be worth '+usd2(p*(+i.shares||0))+' ('+((p-(+i.value||0))>=0?'up ':'down ')+usd2(Math.abs((p-(+i.value||0))*(+i.shares||0)))+').':'')+(dv>0&&$('usrc').value==='dividend'?' Dividend: '+usd2(dv*(+i.shares||0))+'.':'');
}
function saveUpdate(){
  const i=items.find(x=>x.id==uid);if(!i)return;
  const p=+$('uprice').value,d=$('udate').value||today(),src=$('usrc').value,dv=+$('udiv').value;
  if($('uprice').value===''||!(p>=0)){$('uhint').textContent='Enter the new price per share.';return}
  if(i.value!=null)i.vhist=(i.vhist||[]).concat({d:i.vdate||today(),p:+i.value,src:i.vsrc||'own'}).slice(-60);
  i.value=p;i.vdate=d;i.vsrc=src;
  if(src==='dividend'&&dv>0)i.divs=(i.divs||[]).concat({d,ps:dv,sh:+i.shares||0}).slice(-200);
  save();render();$('udlg').close();
}
document.addEventListener('click',e=>{const t=e.target;
  const u=t.closest&&t.closest('[data-ku]');if(u){openUpdate(u.dataset.ku);return}
  if(t.id==='ucancel')$('udlg').close();
  if(t.id==='ugo')saveUpdate();
});
document.addEventListener('input',e=>{if(['uprice','udiv'].includes(e.target.id))updHint()});
document.addEventListener('change',e=>{if(e.target.id==='usrc')updHint()});

/* company logo: found on the company's own website by the server, or the owner's own picture */
let kImg='';
const kSite=()=>{const v=$('ksite').value.trim();return v?(/^https?:\/\//i.test(v)?v.replace(/^http:/i,'https:'):'https://'+v):''};
function showLogo(msg){$('kpic').hidden=!kImg&&!msg;$('kthumb').style.setProperty('--img',kImg?`url('${kImg}')`:'none');$('kthumb').hidden=!kImg;$('klmsg').textContent=msg||'';$('krmlogo').hidden=!kImg}
async function findLogo(){
  const v=$('ksite').value.trim();if(!v){showLogo('Enter the company website first, like fcbank.com.');return}
  $('klogo').disabled=true;showLogo('Looking for a logo…');
  try{const r=await api('POST','/api/logo',{site:v});kImg=r.img;showLogo('Found on '+v.replace(/^https?:\/\//,'').replace(/\/.*$/,'')+'. It is saved when you press Save.')}
  catch(e){showLogo(e.message)}finally{$('klogo').disabled=false}
}
document.addEventListener('click',e=>{const t=e.target;
  if(t.id==='klogo')findLogo();
  if(t.id==='krmlogo'){kImg='';showLogo('')}
});
document.addEventListener('change',async e=>{if(e.target.id!=='kphoto')return;const f=e.target.files[0];if(!f)return;
  showLogo('Adding your picture…');try{kImg=await upload(await shrink(f));showLogo('Your picture. It is saved when you press Save.')}catch(err){showLogo('Could not use that picture.')}});

/* the update notice: the server looks for a new version every 30 minutes, and again whenever the page is opened or refreshed (at most once a minute); it is reported with /api/rev */
let updBusy=false;
function drawUpdBar(u){
  const b=$('updbar');if(updBusy)return;
  if(!u||!u.behind){b.hidden=true;b.innerHTML='';return}
  const what=u.changes&&u.changes.length?u.changes.slice(0,3).map(esc).join(' · '):'';
  b.innerHTML=`<div><b>An update is ready</b>${what?`<small>${what}</small>`:''}<small class="updnote">Checked every 30 minutes and whenever this page is opened or refreshed.</small>${u.can?'':'<small>To update from here, the app needs a password. You can also run smith-vault-update on the server.</small>'}</div>`+(u.can?'<button type="button" id="updgo">Update now</button>':'');
  b.hidden=false;
}
document.addEventListener('click',async e=>{if(e.target.id!=='updgo')return;
  const btn=e.target;updBusy=true;btn.disabled=true;btn.textContent='Updating…';
  try{
    const r=await api('POST','/api/update/apply');
    if(!r.updated){updBusy=false;drawUpdBar(null);return}
    btn.textContent='Restarting…';
    for(let n=0;n<40;n++){await new Promise(ok=>setTimeout(ok,1500));try{const v=await fetch('/healthz',{cache:'no-store'});if(v.ok){const x=await api('GET','/api/rev');if(x.version!==ver){location.reload();return}}}catch(err){}}
    btn.textContent='Reload';btn.disabled=false;btn.id='';btn.onclick=()=>location.reload();
  }catch(err){updBusy=false;$('updbar').innerHTML=`<div><b>The update did not finish</b><small>${esc(err.message)}</small></div>`}
});

/* Company logos are evened out before the card style is applied: the plain background around
   the logo is removed and the logo is redrawn in one tone (light on dark themes, dark on light
   themes) or in gray, so a dark logo is not lost on a dark card. Done in the browser, kept in memory. */
const toned=new Map();
function logoUrl(url){
  if(lo==='orig'||!/^\/media\//.test(url))return url;
  const k=url+'|'+lo+'|'+(document.documentElement.dataset.theme||'dark'),got=toned.get(k);
  if(got)return got==='busy'?url:got;
  toned.set(k,'busy');
  const im=new Image();
  im.onload=()=>{try{toned.set(k,toneLogo(im,lo,document.documentElement.dataset.theme==='light'));renderStock()}catch(e){toned.set(k,url)}};
  im.onerror=()=>toned.set(k,url);im.src=url;
  return url;
}
function toneLogo(im,mode,light){
  const sc=Math.min(1,256/Math.max(im.naturalWidth,im.naturalHeight)),w=Math.max(1,Math.round(im.naturalWidth*sc)),h=Math.max(1,Math.round(im.naturalHeight*sc));
  const c=document.createElement('canvas');c.width=w;c.height=h;const x=c.getContext('2d');x.drawImage(im,0,0,w,h);
  const D=x.getImageData(0,0,w,h),p=D.data,N=w*h;
  // the background: transparent edges, or else the usual colour along the edges
  let ed=0,clear=0,br=0,bg=0,bb=0,bn=0;
  for(let y=0;y<h;y++)for(let q=0;q<w;q++){if(y&&y<h-1&&q&&q<w-1)continue;const o=(y*w+q)*4;ed++;if(p[o+3]<40){clear++;continue}br+=p[o];bg+=p[o+1];bb+=p[o+2];bn++}
  const solid=clear/ed<.5&&bn>0;br/=bn||1;bg/=bn||1;bb/=bn||1;
  const A=new Float32Array(N),L=new Float32Array(N);let lo2=1,hi=0,kept=0;
  for(let n=0;n<N;n++){const o=n*4;let a=p[o+3]/255;
    if(solid){const dd=Math.hypot(p[o]-br,p[o+1]-bg,p[o+2]-bb);a*=Math.min(1,Math.max(0,(dd-28)/60))}
    A[n]=a;L[n]=(.2126*p[o]+.7152*p[o+1]+.0722*p[o+2])/255;if(a>.5){kept++;if(L[n]<lo2)lo2=L[n];if(L[n]>hi)hi=L[n]}}
  if(kept<N*.01){for(let n=0;n<N;n++)A[n]=p[n*4+3]/255;lo2=0;hi=1}   // nothing stood out: keep the whole picture
  const span=Math.max(.08,hi-lo2);
  for(let n=0;n<N;n++){const o=n*4,t=Math.min(1,Math.max(0,(L[n]-lo2)/span));
    const v=mode==='gray'?(light?.12+.55*t:.35+.65*t):(light?.10+.22*t:.80+.20*t);
    p[o]=p[o+1]=p[o+2]=Math.round(255*v);p[o+3]=Math.round(255*A[n])}
  x.putImageData(D,0,0);return c.toDataURL('image/png');
}
document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('[data-lo]');if(!b)return;lo=b.dataset.lo;applyFont();renderStock();saveLook()});


/* ---- crypto on a hardware wallet (such as a Ledger). Only public addresses or the account's xpub are entered; the server looks up
   the balance on the blockchain and the price from the source picked in the menu (settings.crypto_src: CoinGecko, Coinbase, Kraken or Bitstamp) every 30 minutes,
   or at the pace picked when adding the first wallet or later in the menu (settings.crypto_sec). Counted in the vault total under Crypto, like private stock. ---- */
const EVM=/^0x[0-9a-fA-F]{40}$/;
const CN={btc:['Bitcoin','BTC',/^(bc1[02-9ac-hj-np-z]{11,71}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$/],ltc:['Litecoin','LTC',/^(ltc1[02-9ac-hj-np-z]{11,71}|[LM3][1-9A-HJ-NP-Za-km-z]{25,34})$/],
  eth:['Ethereum','ETH',EVM],sol:['Solana','SOL',/^[1-9A-HJ-NP-Za-km-z]{32,44}$/],xrp:['XRP','XRP',/^r[1-9A-HJ-NP-Za-km-z]{24,34}$/],
  doge:['Dogecoin','DOGE',/^[DA9][1-9A-HJ-NP-Za-km-z]{25,34}$/],bch:['Bitcoin Cash','BCH',/^([qp][02-9ac-hj-np-z]{41}|[13][1-9A-HJ-NP-Za-km-z]{25,34})$/],
  ada:['Cardano','ADA',/^(addr1|stake1)[02-9ac-hj-np-z]{50,110}$/],avax:['Avalanche','AVAX',EVM],link:['Chainlink','LINK',EVM],
  dot:['Polkadot','DOT',/^[1-9A-HJ-NP-Za-km-z]{46,48}$/],xlm:['Stellar','XLM',/^G[A-Z2-7]{55}$/],usdt:['Tether','USDT',EVM],usdc:['USD Coin','USDC',EVM]};
const XKEY=/^(xpub|ypub|zpub|Ltub|Mtub|dgub)[1-9A-HJ-NP-Za-km-z]{100,112}$/;
/* things that can spend coins: extended private keys, Stellar and XRP secrets, raw hex keys, Solana and WIF keys */
const PRIVK=/^([xyzt]prv|Ltpv|Mtpv|dgpv|S[A-Z2-7]{55}$|s[1-9A-HJ-NP-Za-km-z]{28,30}$|(0x)?[0-9a-fA-F]{64}$|[1-9A-HJ-NP-Za-km-z]{85,90}$|[5KLTQ6][1-9A-HJ-NP-Za-km-z]{50,51}$)/;
const cryNames=()=>{const n=[...new Set(cryptos().map(i=>(CN[i.coin]||[''])[0]))];return !n.length?'Wallets':n.length<3?n.join(', '):n.length+' coins'};
/* which account keys a coin takes; the others have one address per account */
const CXK={btc:/^(xpub|ypub|zpub|Ltub|Mtub)/,ltc:/^(xpub|ypub|zpub|Ltub|Mtub)/,doge:/^(dgub|xpub)/,bch:/^xpub/};
const isXk=(c,x)=>XKEY.test(x)&&!!CXK[c]&&CXK[c].test(x);
const BESTX='Best: the account key. In Ledger Live open the account, choose Edit account, then Advanced, and copy the xpub. It covers every address the account uses, including change after you send. A single receive address can miss coins.';
const ONEA='In Ledger Live open the account, choose Receive, and copy the address. ',ETHN='Counts coins on the main Ethereum network only, not on Base, Arbitrum, Tron or other networks.';
const CHINT={btc:['xpub… or bc1q…',BESTX],ltc:['xpub… or ltc1q…',BESTX],doge:['dgub… or D…',BESTX.replace('the xpub','the key (it starts with dgub or xpub)')+' Dogecoin is looked up at most every 5 minutes, since its free services are strict.'],bch:['xpub… or bitcoincash:q…',BESTX],
  eth:['0x…',ONEA+ETHN+' Staked Ether is not counted.'],link:['0x…',ONEA+ETHN],usdt:['0x…',ONEA+ETHN],usdc:['0x…',ONEA+ETHN],
  avax:['0x…',ONEA+'Use the C-Chain address, which starts with 0x. Staked AVAX is not counted.'],sol:['Solana address',ONEA+'Check it with care: a Solana address has no built-in typo check. Staked SOL is not counted.'],xrp:['r…',ONEA],
  ada:['addr1… or stake1…',ONEA+'One address is enough: the whole wallet is found from it, staking rewards included.'],dot:['1…',ONEA+'DOT in a nomination pool is not counted.'],xlm:['G…',ONEA]};
function coinHint(){const c=$('ccoin').value,h=CHINT[c];$('caddrsT').textContent=CXK[c]?'Account key (xpub) or addresses, one per line':'Address (one per line if you have several)';$('caddrs').placeholder=h[0];$('caddrsN').textContent=h[1];$('cname').placeholder='Ledger '+CN[c][0]}
$('ccoin').innerHTML=Object.entries(CN).map(([k,v])=>`<option value="${k}">${v[0]}${v[0]===v[1]?'':' ('+v[1]+')'}</option>`).join('');
$('ccoin').addEventListener('change',()=>{coinHint();$('cmsg').textContent=''});
const camt=i=>{const c=i.cbal||{};return c.amt!=null?(+c.amt).toLocaleString('en-US',{maximumFractionDigits:8})+' '+(CN[i.coin]||['',''])[1]:'balance not checked yet'};
const cbusy=new Set();let cid=0;
const CSRCN={coingecko:'CoinGecko',coinbase:'Coinbase',kraken:'Kraken',bitstamp:'Bitstamp'};
function cryptoCard(i){
  const c=i.cbal||{},v=val(i),d=v-(+i.cost||0),url=i.img||ph(i),n=(i.addrs||[]).length,xk=(i.addrs||[]).some(a=>XKEY.test(a));
  const when=cbusy.has(i.id)?'Checking now…':c.ts?'Checked '+ago(Math.max(0,Math.round((Date.now()/1000-c.ts)/60))):'Waiting for the first check';
  return `<article class="card stkcard crycard" data-cy="${i.id}" style="--c:var(--crypto)"><div class="art${arCls([i],url)}" style="--img:url('${url}')${arSt([i],url)}"></div><h3><button type="button" class="open" data-cy="${i.id}">${esc(i.name)}</button></h3><p>${esc(camt(i))}${c.usd?' at '+usd2(+c.usd)+(c.psrc&&CSRCN[c.psrc]?' ('+CSRCN[c.psrc]+')':''):''}</p><p>${when} · ${xk?'whole account':n+(n===1?' address':' addresses')}</p>${c.msg?`<p class="old">${esc(c.msg)}</p>`:''}<div class="row"><b>${usd2(v)}</b></div><div class="foot"><button type="button" class="lk kup" data-cr="${i.id}">Check now</button><span class="gain ${d>=0?'g':'l'}" aria-label="${d>=0?'Gain':'Loss'} since purchase">${d>=0?'+':'−'}${usd(Math.abs(d))}</span></div></article>`;
}
function renderCrypto(){
  if(tab!=='all'&&tab!=='crypto'){$('cry').innerHTML='';return}
  const all=cryptos(),S=all.filter(i=>!qstr||(i.name+' '+(CN[i.coin]||[''])[0]).toLowerCase().includes(qstr.toLowerCase())).sort((a,b)=>val(b)-val(a));
  if(qstr&&!S.length){$('cry').innerHTML='';return}
  const st=all.reduce((a,i)=>a+val(i),0);
  $('cry').innerHTML=`<div class="sech"><h2>Crypto<small>${all.length?all.length+(all.length===1?' wallet':' wallets'):'none yet'}</small></h2><div class="r"><button type="button" id="cadd">Add crypto</button>${all.length?`<b id="crytot">${usd(st)}</b>`:''}</div></div>`
   +(all.length?`<div class="grid">${S.map(cryptoCard).join('')}</div>`
     :`<p class="none">Bitcoin, Ethereum, Solana and other coins on a hardware wallet such as a Ledger. Use the Add crypto button. The balance is looked up for you, and it counts toward your vault total under Crypto.</p>`);
}
async function checkCrypto(id){
  cbusy.add(+id);renderCrypto();
  try{await pending;await api('POST','/api/crypto/refresh',{id:+id})}catch(e){}
  cbusy.delete(+id);await poll();renderCrypto();
}
function openCrypto(id){
  const i=id?items.find(x=>x.id==id&&x.kind==='crypto'):null;cid=i?i.id:0;
  $('ctitle').textContent=i?'Edit crypto':'Add crypto';$('cmsg').textContent='';$('cdel').hidden=!i;
  $('cname').value=i?i.name:'';$('ccoin').value=i?i.coin:'btc';$('caddrs').value=i?(i.addrs||[]).join('\n'):'';
  $('ccost').value=i?(i.cost||0):0;$('cdate').value=i?(i.date||''):'';$('cnotes').value=i?(i.notes||''):'';
  $('cevery').value=String(settings.crypto_sec||1800);$('ceveryLab').hidden=$('ceveryNote').hidden=!!i;   // pace is picked when adding; later in the menu
  const per=i&&i.cbal&&i.cbal.per||[];
  $('cper').innerHTML=per.length?'Last check<table>'+per.map(x=>`<tr><td>${esc(x.e.length>24?x.e.slice(0,10)+'…'+x.e.slice(-8):x.e)}${x.n!=null?' · '+x.n+' used address'+(x.n===1?'':'es'):''}</td><td>${(+x.b).toLocaleString('en-US',{maximumFractionDigits:8})}</td></tr>`).join('')+'</table>':'';
  coinHint();$('cdlg').showModal();$(i?'caddrs':'cname').focus();
}
function saveCrypto(){
  const name=$('cname').value.trim(),coin=$('ccoin').value,C=CN[coin];
  if(!name){$('cmsg').textContent='Enter a name, such as Ledger Bitcoin.';return}
  const lines=$('caddrs').value.split(/[\s,]+/).map(x=>x.trim()).filter(Boolean).map(x=>/^(bc1|ltc1|addr1|stake1|bitcoincash:)/i.test(x)?x.toLowerCase():x).map(x=>coin==='bch'?x.replace(/^bitcoincash:/,''):x);
  if(!lines.length){$('cmsg').textContent=CXK[coin]?'Paste at least one address or the account key (xpub).':'Paste the address.';return}
  if(lines.some(x=>PRIVK.test(x))){$('cmsg').textContent='That is a private key, which can spend your coins. Do not enter it anywhere. Use '+(CXK[coin]?'the xpub':'the receive address')+' instead.';return}
  const bad=lines.find(x=>!C[2].test(x)&&!isXk(coin,x));
  if(bad){$('cmsg').textContent='This does not look like a '+C[0]+(CXK[coin]?' address or account key: ':' address: ')+(bad.length>30?bad.slice(0,30)+'…':bad);return}
  if(lines.length>20){$('cmsg').textContent='Up to 20 addresses. '+(CXK[coin]?'For more, use the account key (xpub).':'Add another wallet for the rest.');return}
  const f={name,coin,addrs:[...new Set(lines)],cost:Math.max(0,+$('ccost').value||0),date:$('cdate').value||'',notes:$('cnotes').value.trim()};
  const ex=cid?items.find(x=>x.id==cid):null;let id=cid;
  if(ex){if(ex.coin!==f.coin||JSON.stringify(ex.addrs)!==JSON.stringify(f.addrs))delete ex.cbal;Object.assign(ex,f)}
  else{id=Date.now();while(items.some(x=>x.id===id))id++;items.push(Object.assign({id,added:Date.now(),kind:'crypto',qty:1,dealer:'',cert:'',loc:''},f))}
  save();render();$('cdlg').close();
  const ev=+$('cevery').value;
  if(!ex&&ev!==(settings.crypto_sec||1800))api('PUT','/api/settings',{crypto_sec:ev}).then(r=>{settings=r}).catch(()=>{});
  if(!ex||!ex.cbal)checkCrypto(id);
}
/* menu section: price source and how often every wallet is checked (settings crypto_src, crypto_sec), saved on the server at once */
const CSRC=[['kraken','Kraken','Recommended: every coin, 5 years of history'],['coingecko','CoinGecko','Average across many exchanges, tight free limits'],['coinbase','Coinbase','Coinbase spot price'],['bitstamp','Bitstamp','Last trade on Bitstamp']];
const CEV=[[30,'30 seconds'],[60,'1 minute'],[120,'2 minutes'],[300,'5 minutes'],[900,'15 minutes'],[1800,'30 minutes'],[3600,'1 hour']];
function drawCry(msg,bad){
  const src=settings.crypto_src||'kraken',sec=settings.crypto_sec||1800,ts=settings.crypto_ts,has=cryptos().length;
  $('cryui').innerHTML=`<h4 class="ls">Price source</h4><div class="chips">${CSRC.map(x=>`<button type="button" data-csrc="${x[0]}" aria-pressed="${x[0]===src}" style="background:var(--panel);color:var(--text)"><b>${x[1]}</b><small>${x[2]}</small></button>`).join('')}</div>`
    +mkPicker()
    +`<h4 class="ls">How often</h4><div class="spform"><label>Check all crypto wallets every<select id="cryEvery">${CEV.map(x=>`<option value="${x[0]}"${x[0]===sec?' selected':''}>${x[1]}</option>`).join('')}</select></label><p class="use">30 seconds is the fastest. A slower pace is easier on the free lookup services, especially for a wallet entered with its account key (xpub).</p></div>`
    +`<div class="picbtns" style="margin-top:12px"><button type="button" class="pbtn gold" data-crynow="1"${has?'':' disabled'}>Check all wallets now</button></div>`
    +`<p class="ld" style="margin-top:8px">${has?(ts?'Last checked '+new Date(ts*1000).toLocaleString('en-US',{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})+'.':'Not checked yet.'):'No crypto wallets yet. Use Add crypto on the main page.'}</p><p class="ld ${bad?'errmsg':'okmsg'}" id="crymsg" role="status" style="margin-top:8px">${msg?esc(msg):''}</p>`;
}
async function crySet(body,said){
  try{settings=await api('PUT','/api/settings',body);drawCry(said);mkSync()}catch(e){drawCry(e.message,true)}
}
async function cryNow(){
  drawCry('Checking…');cryptos().forEach(i=>cbusy.add(i.id));renderCrypto();
  let r=null,err='';try{await pending;r=await api('POST','/api/crypto/refresh',{})}catch(e){err=e.message}
  cryptos().forEach(i=>cbusy.delete(i.id));
  try{applyState(await api('GET','/api/state'))}catch(e){}
  render();
  drawCry(err||('Checked '+r.updated+' wallet'+(r.updated===1?'':'s')+(r.failed?', '+r.failed+' failed':'')+'.'+(r.msg?' '+r.msg:'')),!!(err||r.failed||r.msg));
}
document.addEventListener('change',e=>{if(e.target.id==='cryEvery')crySet({crypto_sec:+e.target.value},'Saved. The next check follows the new pace.')});
document.addEventListener('click',e=>{const t=e.target;
  const s=t.closest&&t.closest('[data-csrc]');if(s&&s.dataset.csrc!==(settings.crypto_src||'kraken'))crySet({crypto_src:s.dataset.csrc},'Saved. Prices come from '+CSRC.find(x=>x[0]===s.dataset.csrc)[1]+' from the next check, and the market lines switch now. Use Check all wallets now to update the wallets right away.');
  if(t.closest&&t.closest('[data-crynow]'))cryNow();
});
document.addEventListener('click',e=>{const t=e.target;
  if(t.id==='cadd')openCrypto(0);
  const u=t.closest&&t.closest('[data-cr]');if(u){checkCrypto(u.dataset.cr);return}
  const r=t.closest&&t.closest('[data-cy]');if(r)openCrypto(r.dataset.cy);
  if(t.id==='ccancel')$('cdlg').close();
  if(t.id==='cgo')saveCrypto();
  if(t.id==='cdel'&&cid){$('cdlg').close();askRemove(cid)}
});

/* ---- crypto markets: price over time for up to three coins (settings.crypto_watch) over a span picked on the page
   (settings.crypto_range), from the same source as the wallets (settings.crypto_src). The server fetches and caches the
   lines (GET /api/crypto/market); the page asks again every minute while open. Touching a line reads the price at that time. ---- */
const MKR=[['1d','Day','past day','1D'],['7d','Week','past week','1W'],['30d','Month','past month','1M'],['90d','3 Months','past three months','3M'],['1y','Year','past year','1Y'],['5y','5 Years','past five years','5Y']];
const MKC={btc:['#f2a33a','₿'],eth:['#9aa6f7','Ξ'],ltc:['#a9bcd6','Ł'],sol:['#b993f2','◎'],xrp:['#7fc0de','X'],doge:['#d9b85c','Ð'],ada:['#6c97e6','₳'],avax:['#e87474','A'],link:['#6f8ff0','⬡'],dot:['#e86aa4','●'],bch:['#86c98f','₿'],xlm:['#cfd2dc','✦'],usdt:['#6fc3a4','₮'],usdc:['#7ea9e0','$']};
const MKX=95;     // the line stops a little short of the right edge so the live dot is not cut off
let mkData=null,mkSig='',mkLoading=false,mkPend=null,mkTimer=null,mkErr='';
const mkWant=()=>[settings.crypto_src||'kraken',(settings.crypto_watch||[]).join(','),mkPend||settings.crypto_range||'7d'].join('|');
function mkSync(){if(mkPend||mkLoading)return;if(mkWant()!==mkSig)loadMarket()}
async function loadMarket(){
  if(!(settings.crypto_watch||[]).length){mkData=null;mkSig=mkWant();renderMarket();return}
  mkLoading=true;const want=mkWant();renderMarket();
  try{mkData=await api('GET','/api/crypto/market');mkErr='';mkSig=[mkData.src,mkData.coins.map(c=>c.coin).join(','),mkData.range].join('|')}
  catch(e){mkErr=e.message;mkSig=want}
  mkLoading=false;renderMarket();
  if(!mkTimer)mkTimer=setInterval(()=>{if(!document.hidden&&!mkPend&&!mkLoading&&!document.querySelector('.mt.scrub'))loadMarket()},60000);
}
const fmtc=v=>v>=1?'$'+v.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}):'$'+(+v.toPrecision(4)).toString();
const mkWhen=(t,r)=>new Date(t*1000).toLocaleString('en-US',r==='1d'||r==='7d'?{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'}:{month:'short',day:'numeric',year:'numeric'});
function mkTile(c,r,ds='mk'){
  const P=c.pts||[],col=c.col||MKC[c.coin]||['#cfd2dc',c.sym[0]];
  const head=`<div class="mth"><span class="mtg" aria-hidden="true">${col[1]}</span><span class="mtn"><b>${esc(c.name)}</b><small>${esc(c.sym)}</small></span>`;
  if(P.length<2)return `<article class="mt" style="--cc:${col[0]}">${head}</div><p class="mtx">${esc(c.msg||'No prices yet.')}</p></article>`;
  const ps=P.map(p=>p[1]),lo=Math.min(...ps),hi=Math.max(...ps),t0=P[0][0],t1=P[P.length-1][0],first=ps[0],last=ps[ps.length-1];
  const pad=(hi-lo)*.12||hi*.01,y0=lo-pad,y1=hi+pad,X=t=>(t-t0)/(t1-t0||1)*MKX,Y=v=>(1-(v-y0)/(y1-y0))*100;
  const line=P.map((p,i)=>(i?'L':'M')+X(p[0]).toFixed(2)+' '+Y(p[1]).toFixed(2)).join(' ');
  const ch=(last/first-1)*100,up=ch>=0,base=Y(first).toFixed(2);
  return `<article class="mt" style="--cc:${col[0]}" data-${ds}="${c.coin}">${head}<span class="mtc ${up?'up':'down'}" aria-label="${up?'Up':'Down'} ${Math.abs(ch).toFixed(2)} percent over the ${MKR.find(x=>x[0]===r)[2]}">${up?'▲':'▼'} ${Math.abs(ch).toFixed(2)}%</span></div>`
   +`<div class="mtp" data-p>${fmtc(last)}</div><div class="mtd" data-d>${c.msg?`<span class="warn">${esc(c.msg)}</span>`:esc(c.now||'Now')}</div>`
   +`<div class="mtw" role="img" aria-label="${esc(c.name)} price over the ${MKR.find(x=>x[0]===r)[2]}, from ${fmtc(first)} to ${fmtc(last)}, low ${fmtc(lo)}, high ${fmtc(hi)}"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><defs><linearGradient id="mg-${c.coin}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" style="stop-color:var(--cs);stop-opacity:.34"/><stop offset=".7" style="stop-color:var(--cs);stop-opacity:.06"/><stop offset="1" style="stop-color:var(--cs);stop-opacity:0"/></linearGradient></defs>`
   +`<line x1="0" x2="100" y1="${base}" y2="${base}" class="mtb" vector-effect="non-scaling-stroke"/><path d="${line} L${MKX} 100 L0 100 Z" fill="url(#mg-${c.coin})"/><path d="${line}" class="mtl" vector-effect="non-scaling-stroke"/></svg>`
   +`<i class="mtv" hidden></i><i class="mtdot" style="left:${X(t1).toFixed(2)}%;top:${Y(last).toFixed(2)}%"></i></div>`
   +`<div class="mtf"><span>Low <b>${fmtc(lo)}</b></span><span>High <b>${fmtc(hi)}</b></span></div></article>`;
}
function renderMarket(){
  const el=$('cmk'),w=settings.crypto_watch||[];el.hidden=!w.length;if(!w.length){el.innerHTML='';return}
  const r=mkPend||(mkData&&mkData.range)||settings.crypto_range||'7d',src=mkData?mkData.src_name:(CSRC.find(x=>x[0]===(settings.crypto_src||'kraken'))||[])[1];
  const coins=mkData?mkData.coins:w.map(k=>({coin:k,name:((settings.market_coins||[]).find(x=>x[0]===k)||[k,k.toUpperCase()])[1],sym:k.toUpperCase(),pts:[],msg:mkErr||'Loading…'}));
  const newest=mkData?Math.max(0,...mkData.coins.map(c=>c.ts||0)):0;
  el.innerHTML=`<div class="glh cmh"><div><h2><button type="button" class="fold" data-fold="cmk" aria-expanded="true">Crypto markets</button></h2><small>${esc(src||'')} · ${MKR.find(x=>x[0]===r)[2]}${newest?' · updated '+ago(Math.round((Date.now()/1000-newest)/60)):''}</small></div><button type="button" class="lk mkpick" id="mkPick">Choose coins</button></div>`
   +`<div class="fsum mksum">${coins.map(c=>mkMini(c)).join('')}</div>`
   +`<div class="mkr" role="group" aria-label="Time span">${MKR.map(x=>`<button type="button" data-mkr="${x[0]}" aria-pressed="${x[0]===r}" aria-label="${x[1]}"><span class="mkl">${x[1]}</span><span class="mks" aria-hidden="true">${x[3]}</span></button>`).join('')}</div>`
   +`<div class="mts${mkPend?' busy':''}">${coins.map(c=>mkTile(c,r)).join('')}</div>`+(mkData&&mkData.note?`<p class="ld mknote">${esc(mkData.note)}</p>`:'')+(mkErr&&mkData?`<p class="ld errmsg" style="margin-top:8px">${esc(mkErr)}</p>`:'');
  applyFold();
}
/* the folded view of one coin: glyph, price, change over the span and a small line */
function mkMini(c){
  const P=c.pts||[],col=MKC[c.coin]||['#cfd2dc',c.sym[0]];
  const g=`<span class="mtg" aria-hidden="true">${col[1]}</span><span class="fl">${esc(c.sym)}</span>`;
  if(P.length<2)return `<span class="fi mki" style="--cc:${col[0]}">${g}<b class="mute">${esc(c.msg||'…')}</b></span>`;
  const ps=P.map(p=>p[1]),ch=(ps[ps.length-1]/ps[0]-1)*100,up=ch>=0;
  return `<span class="fi mki" style="--cc:${col[0]}">${g}<b>${fmtc(ps[ps.length-1])}</b><span class="mkc ${up?'up':'down'}">${up?'▲':'▼'} ${Math.abs(ch).toFixed(2)}%</span>${spark(P)}</span>`;
}
async function mkRange(r){
  if(r===(mkPend||(mkData&&mkData.range)||settings.crypto_range))return;
  mkPend=r;renderMarket();
  try{settings=await api('PUT','/api/settings',{crypto_range:r});mkPend=null;await loadMarket()}
  catch(e){mkPend=null;mkErr=e.message;renderMarket()}
}
/* the market watch picker in the menu's Crypto section */
function mkPicker(){
  const w=settings.crypto_watch||[],L=settings.market_coins||[];
  return `<h4 class="ls">Market watch</h4><p class="ld">Up to three coins to follow on the main page, priced by the source above. ${w.length} of 3 picked${w.length?'':', so the section is hidden'}.</p><div class="chips mkchips">${L.map(x=>`<button type="button" data-mkc="${x[0]}" aria-pressed="${w.includes(x[0])}" style="background:var(--panel);color:var(--text)"><b><span style="color:${(MKC[x[0]]||['var(--gold)'])[0]}">${(MKC[x[0]]||['',''])[1]}</span> ${esc(x[1])}</b><small>${esc(x[2])}</small></button>`).join('')}</div>`;
}
function mkToggle(k){
  const w=(settings.crypto_watch||[]).slice(),i=w.indexOf(k);
  if(i>=0)w.splice(i,1);else{if(w.length>=3){drawCry('Three coins are already picked. Tap one of them to take it off first.',true);return}w.push(k)}
  crySet({crypto_watch:w},w.length?'Saved. The market watch now follows '+w.map(x=>((settings.market_coins||[]).find(y=>y[0]===x)||[x,x])[1]).join(', ')+'.':'Saved. The market watch is hidden until you pick a coin.');
}
document.addEventListener('click',e=>{const t=e.target;
  const r=t.closest&&t.closest('[data-mkr]');if(r){mkRange(r.dataset.mkr);return}
  const c=t.closest&&t.closest('[data-mkc]');if(c){mkToggle(c.dataset.mkc);return}
  if(t.id==='mkPick'){drawData();$('ddlg').showModal();const s=$('cryui');if(s&&s.scrollIntoView)s.scrollIntoView({block:'start'})}
});
/* ---- metal charts inside Spot prices: a price line for each metal over a span picked here (settings.metal_range).
   Day and Week come from the spot prices this vault saved; longer spans (or a vault too new to cover the span) are
   COMEX futures from Yahoo Finance, fetched and cached by the server (GET /api/metals/market), and say so. ---- */
/* mmData etc. are declared near the top (the folded Spot row reads mmData from render) */
const mmWant=()=>mmPend||settings.metal_range||'7d';
const MMG={gold:'Au',silver:'Ag',platinum:'Pt',palladium:'Pd'};
const mmCoins=()=>(mmData?mmData.metals:Object.keys(MMG).map(m=>({metal:m,name:META[m][0],pts:[],msg:mmErr||'Loading…'})))
  .map(m=>({...m,coin:m.metal,sym:m.src==='yahoo'?'Futures':'Spot',col:[META[m.metal][1],MMG[m.metal]],now:m.src==='yahoo'?'Latest futures price':'Now'}));
function mmSync(){if(mmPend||mmLoading)return;if(mmWant()!==mmSig)loadMetals()}
async function loadMetals(){
  mmLoading=true;const want=mmWant();renderMetals();
  try{mmData=await api('GET','/api/metals/market');mmErr='';mmSig=mmData.range}
  catch(e){mmErr=e.message;mmSig=want}
  mmLoading=false;renderMetals();
  if(!mmTimer)mmTimer=setInterval(()=>{if(!document.hidden&&!mmPend&&!mmLoading&&!document.querySelector('#mmk .mt.scrub'))loadMetals()},60000);
}
function renderMetals(){
  const el=$('mmk');if(!el)return;
  const r=mmPend||(mmData&&mmData.range)||settings.metal_range||'7d',L=mmCoins();
  const newest=mmData?Math.max(0,...mmData.metals.map(m=>m.ts||0)):0;
  el.innerHTML=`<div class="mmh"><h3>Price over time</h3><small>${MKR.find(x=>x[0]===r)[2]}${newest?' · updated '+ago(Math.max(0,Math.round((Date.now()/1000-newest)/60))):''}</small></div>`
   +`<div class="mkr" role="group" aria-label="Metal chart time span">${MKR.map(x=>`<button type="button" data-mmr="${x[0]}" aria-pressed="${x[0]===r}" aria-label="${x[1]}"><span class="mkl">${x[1]}</span><span class="mks" aria-hidden="true">${x[3]}</span></button>`).join('')}</div>`
   +`<div class="mts${mmPend?' busy':''}">${L.map(c=>mkTile(c,r,'mm')).join('')}</div>`
   +(mmData&&mmData.note?`<p class="ld mknote">${esc(mmData.note)}</p>`:'')+(mmErr&&mmData?`<p class="ld errmsg" style="margin-top:8px">${esc(mmErr)}</p>`:'');
  drawSpotSum();
}
async function mmRange(r){
  if(r===(mmPend||(mmData&&mmData.range)||settings.metal_range))return;
  mmPend=r;renderMetals();
  try{settings=await api('PUT','/api/settings',{metal_range:r});mmPend=null;await loadMetals()}
  catch(e){mmPend=null;mmErr=e.message;renderMetals()}
}
document.addEventListener('click',e=>{const b=e.target.closest&&e.target.closest('[data-mmr]');if(b)mmRange(b.dataset.mmr)});
/* touch or hover a line to read the price at that moment */
function mkScrub(e,end){
  const w=e.target.closest&&e.target.closest('.mtw');if(!w)return;
  const tile=w.closest('.mt'),D=tile.dataset.mm?mmCoins():mkData?mkData.coins:[],rg=tile.dataset.mm?mmData&&mmData.range:mkData&&mkData.range;
  const c=D.find(x=>x.coin===(tile.dataset.mm||tile.dataset.mk));if(!c||(c.pts||[]).length<2)return;
  const P=c.pts,v=tile.querySelector('.mtv'),dot=tile.querySelector('.mtdot'),ps=P.map(p=>p[1]),lo=Math.min(...ps),hi=Math.max(...ps),pad=(hi-lo)*.12||hi*.01;
  const pick=p=>{const t0=P[0][0],t1=P[P.length-1][0];return [(p[0]-t0)/(t1-t0||1)*MKX,(1-(p[1]-(lo-pad))/((hi+pad)-(lo-pad)))*100]};
  if(end){tile.classList.remove('scrub');v.hidden=true;const [x,y]=pick(P[P.length-1]);dot.style.left=x+'%';dot.style.top=y+'%';tile.querySelector('[data-p]').textContent=fmtc(P[P.length-1][1]);tile.querySelector('[data-d]').innerHTML=c.msg?`<span class="warn">${esc(c.msg)}</span>`:esc(c.now||'Now');return}
  const b=w.getBoundingClientRect(),f=Math.max(0,Math.min(1,(e.clientX-b.left)/(b.width*MKX/100))),t=P[0][0]+f*(P[P.length-1][0]-P[0][0]);
  let p=P[0];for(const q of P){if(Math.abs(q[0]-t)<Math.abs(p[0]-t))p=q}
  const [x,y]=pick(p);tile.classList.add('scrub');v.hidden=false;v.style.left=x+'%';dot.style.left=x+'%';dot.style.top=y+'%';
  const ch=(p[1]/P[0][1]-1)*100;
  tile.querySelector('[data-p]').textContent=fmtc(p[1]);tile.querySelector('[data-d]').innerHTML=esc(mkWhen(p[0],rg))+` · <span class="${ch>=0?'up':'down'}">${ch>=0?'+':'−'}${Math.abs(ch).toFixed(2)}%</span>`;
}
document.addEventListener('pointermove',e=>mkScrub(e,false));
document.addEventListener('pointerdown',e=>mkScrub(e,false));
document.addEventListener('pointerout',e=>{if(e.target.closest&&e.target.closest('.mtw')&&!(e.relatedTarget&&e.relatedTarget.closest&&e.relatedTarget.closest('.mtw')===e.target.closest('.mtw')))mkScrub(e,true)});
document.addEventListener('pointerup',e=>{if(e.pointerType!=='mouse')mkScrub(e,true)});
document.addEventListener('pointercancel',e=>mkScrub(e,true));
