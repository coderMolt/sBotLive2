var _live=false,_wOn=false,_canTr=false,_abOn=false;

function G(id){return document.getElementById(id);}
function usd(v){return(v==null||isNaN(v))?'-':'$'+(Math.abs(v)<1?Number(v).toFixed(6):Number(v).toFixed(2));}
function usdP(v){return(v==null||isNaN(v))?'-':'$'+(Math.abs(v)<1?Number(v).toFixed(8):Number(v).toFixed(4));}
function fm(v,d){d=d||2;return(v==null||isNaN(v))?'-':Number(v).toFixed(d);}
function sh(m){return(m||'').slice(0,6)+'...';}
function dx(m){return'https://dexscreener.com/solana/'+encodeURIComponent(m||'');}
function ta(iso){if(!iso)return'';var s=(Date.now()-new Date(iso).getTime())/1000;if(s<60)return Math.floor(s)+'s';if(s<3600)return Math.floor(s/60)+'m';return Math.floor(s/3600)+'h';}
function toast(m,t){t=t||'ok';var w=G('tW'),e=document.createElement('div');e.className='tst '+t;e.textContent=m;w.appendChild(e);setTimeout(function(){e.style.opacity='0';setTimeout(function(){e.remove();},300);},2500);}
function cpM(m){navigator.clipboard.writeText(m).then(function(){toast('Copied','ok');}).catch(function(){});}
function mc(m){return'<td style="white-space:nowrap"><span class="cp" onclick="cpM(\''+m+'\')">📋</span> <a href="'+dx(m)+'" target="_blank" class="ml" title="'+m+'">'+sh(m)+'</a></td>';}
function pJ(u,b){return fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});}

/* WALLET MODAL */
function stab(t){
  G('tRO').className=(t==='ro')?'tb act':'tb';
  G('tFull').className=(t==='full')?'tb act':'tb';
  G('tGen').className=(t==='gen')?'tb act':'tb';
  G('pRO').className=(t==='ro')?'tp act':'tp';
  G('pFull').className=(t==='full')?'tp act':'tp';
  G('pGen').className=(t==='gen')?'tp act':'tp';
  G('wErr').style.display='none';
}
function sM(){G('wModal').className='ov show';stab('ro');G('genResult').style.display='none';}
function hM(){G('wModal').className='ov';}

function doROC(){
  var pk=(G('inPub').value||'').trim();
  if(!pk){G('wErr').textContent='Enter public key';G('wErr').style.display='block';return;}
  pJ('/wallet/connect',{mode:'readonly',pubkey:pk}).then(function(r){return r.json();}).then(function(d){
    if(d.ok){hM();toast('View-only: '+d.pubkey.slice(0,8)+'...','ok');lW();}
    else{G('wErr').textContent=d.error||'Failed';G('wErr').style.display='block';}
  }).catch(function(e){G('wErr').textContent=String(e);G('wErr').style.display='block';});
}

function doFC(){
  var pk=(G('inPK').value||'').trim();
  if(!pk){G('wErr').textContent='Enter private key';G('wErr').style.display='block';return;}
  pJ('/wallet/connect',{mode:'full',private_key:pk}).then(function(r){return r.json();}).then(function(d){
    if(d.ok){hM();toast('Full access: '+d.pubkey.slice(0,8)+'...','ok');lW();}
    else{G('wErr').textContent=d.error||'Failed';G('wErr').style.display='block';}
  }).catch(function(e){G('wErr').textContent=String(e);G('wErr').style.display='block';});
}

function doGenerate(){
  G('genResult').style.display='none';
  G('wErr').style.display='none';
  G('btnGen').disabled=true;
  G('btnGen').textContent='Generating...';
  pJ('/wallet/generate').then(function(r){return r.json();}).then(function(d){
    G('btnGen').disabled=false;
    G('btnGen').textContent='🎲 Generate New Wallet';
    if(d.ok){
      G('genPub').value=d.pubkey;
      G('genPK').value=d.private_key;
      G('genResult').style.display='block';
    } else {
      G('wErr').textContent=d.error||'Failed';G('wErr').style.display='block';
    }
  }).catch(function(e){
    G('btnGen').disabled=false;
    G('btnGen').textContent='🎲 Generate New Wallet';
    G('wErr').textContent=String(e);G('wErr').style.display='block';
  });
}

function doGenConnect(){
  var pk=(G('genPK').value||'').trim();
  if(!pk){toast('No key generated','warn');return;}
  pJ('/wallet/connect',{mode:'full',private_key:pk}).then(function(r){return r.json();}).then(function(d){
    if(d.ok){hM();toast('New wallet connected: '+d.pubkey.slice(0,8)+'...','ok');lW();}
    else{G('wErr').textContent=d.error||'Failed';G('wErr').style.display='block';}
  });
}

function cpGen(field){
  var v=G(field).value;
  navigator.clipboard.writeText(v).then(function(){toast('Copied!','ok');}).catch(function(){});
}

function doWD(){
  if(!confirm('Disconnect wallet?'))return;
  pJ('/wallet/disconnect').then(function(){toast('Disconnected','warn');lW();lM();});
}

function lW(){
  fetch('/wallet/status').then(function(r){return r.json();}).then(function(d){
    _wOn=d.connected;_canTr=d.can_trade;
    if(d.connected){
      G('wLbl').textContent=d.mode==='full'?'🟢 Full':'👁 View';
      G('wAddr').textContent=' '+d.pubkey.slice(0,6)+'...'+d.pubkey.slice(-4);
      G('wBal').textContent=' | '+fm(d.sol_balance,4)+' SOL (~'+usd(d.usd_balance)+')';
      G('btnWC').style.display='none';G('btnWD').style.display='';
    }else{
      G('wLbl').textContent='No wallet';G('wAddr').textContent='';G('wBal').textContent='';
      G('btnWC').style.display='';G('btnWD').style.display='none';
    }
  }).catch(function(){});
}

/* MODE */
function doMS(){
  var tgt=_live?'paper':'live';
  if(tgt==='live'){
    if(!_wOn){toast('Connect wallet first','warn');return;}
    if(!_canTr){toast('Full access wallet needed','warn');return;}
    if(!confirm('Switch to LIVE? Real SOL!'))return;
  }
  pJ('/mode/switch',{mode:tgt}).then(function(r){return r.json();}).then(function(d){
    if(d.ok){
      toast('Mode: '+d.mode.toUpperCase(),d.mode==='live'?'warn':'ok');
      if(d.warning)toast(d.warning,'warn');
      lM();
    }
    else toast(d.error||'Failed','warn');
  });
}

function lM(){
  fetch('/mode/status').then(function(r){return r.json();}).then(function(d){
    _live=(d.mode==='live');_canTr=d.can_trade;
    var bg=G('modeBadge'),bt=G('btnMode'),bb=G('btnB');
    if(_live){bg.textContent='🔴 LIVE';bg.className='mb live';bt.textContent='Switch to PAPER';bt.className='paper-btn';bb.textContent='LIVE Buy';bb.className='live-btn';}
    else{bg.textContent='📝 PAPER';bg.className='mb paper';bt.textContent='Switch to LIVE';bt.className='live-btn';bb.textContent='Paper Buy';bb.className='ok';}
  }).catch(function(){});
}

/* AUTOBOT */
var _slOn=false;
function tAB(){pJ('/autobot/toggle',{enabled:!_abOn}).then(function(r){return r.json();}).then(function(d){if(d.ok)toast(d.enabled?'Bot ON':'Bot OFF',d.enabled?'ok':'warn');lAB();});}
function fPr(n){if(!confirm('Force: '+n+'?'))return;pJ('/autobot/force_preset',{preset:n}).then(function(r){return r.json();}).then(function(d){if(d.ok)toast('Set: '+n,'ok');lAB();});}
function rAB(){if(!confirm('Reset?'))return;pJ('/autobot/reset').then(function(){toast('Reset','ok');lAB();});}
function tSL(){pJ('/cfg/auto',{stop_loss_on:!_slOn}).then(function(r){return r.json();}).then(function(d){if(d.ok){_slOn=d.exits.stop_loss_on;toast(_slOn?'SL ON':'SL OFF',_slOn?'ok':'warn');lAB();}else{toast('SL toggle failed','warn');}}).catch(function(){toast('SL toggle failed','warn');});}
function setUSL(){var btn=G('btnUSL');if(btn.textContent==='Clear'){pJ('/cfg/auto',{user_sl_pct:null}).then(function(r){return r.json();}).then(function(d){if(d.ok){G('uSL').value='';toast('SL user override cleared','ok');lAB();}}).catch(function(){toast('SL clear failed','warn');});return;}var v=G('uSL').value;if(!v||isNaN(parseFloat(v))){toast('Enter a SL %','warn');return;}var pct=parseFloat(v);if(pct<0.1){toast('SL must be >= 0.1%','warn');return;}pJ('/cfg/auto',{user_sl_pct:pct}).then(function(r){return r.json();}).then(function(d){if(d.ok){toast('SL set to '+pct+'%','ok');lAB();}}).catch(function(){toast('SL set failed','warn');});}
function lAB(){
  fetch('/autobot/status').then(function(r){return r.json();}).then(function(d){
    _abOn=d.enabled;
    G('btnAB').textContent=d.enabled?'Disable':'Enable';
    G('btnAB').className=d.enabled?'warn':'gold';
    G('abSt').textContent=d.enabled?'🤖 ON':'OFF';
    G('abSt').className='pill '+(d.enabled?'gold':'muted');
    G('abPr').textContent=d.active_preset?('▸ '+d.active_preset):'-';
    G('abRe').textContent=d.last_switch_reason||'-';
    G('abRk').textContent=fm(d.global_risk_mult,2);
    _slOn=!!d.stop_loss_on;
    G('btnSL').textContent=_slOn?'SL ON':'SL OFF';
    G('btnSL').className=_slOn?'ok':'warn';
    G('abSL').textContent='SL '+fm(d.sl_pct,1)+'%'+(d.user_sl_pct!=null?' (user)':'');
    G('abSL').className='pill '+(_slOn?'':'muted');
    if(d.user_sl_pct!=null){G('uSL').value=d.user_sl_pct;G('btnUSL').textContent='Clear';}else{G('btnUSL').textContent='Set';}
    var c=G('pCards'),h='',ps=d.presets||{};
    for(var n in ps){if(!ps.hasOwnProperty(n))continue;var s=ps[n],a=(n===d.active_preset),w=s.trades>0?(s.wins/s.trades*100):0,av=s.trades>0?s.avg_pnl_pct:0;
      h+='<div class="pc'+(a?' act':'')+'" onclick="fPr(\''+n+'\')">';
      h+='<div class="nm">'+n+(a?' ⭐':'')+'</div>';
      h+='<div class="st">Score:<b class="'+(s.score>0?'pos':'neg')+'">'+fm(s.score,1)+'</b></div>';
      h+='<div class="st">T:'+s.trades+' W:'+fm(w,0)+'%</div>';
      h+='<div class="st">Avg:<span class="'+(av>=0?'pos':'neg')+'">'+fm(av,1)+'%</span></div></div>';}
    c.innerHTML=h;
  }).catch(function(){});
}

/* OPTIMIZER */
var _optOn=false;
var _allPresets=[];
function tOpt(){
  var sel=[];
  var cbs=document.querySelectorAll('.opt-cb');
  for(var i=0;i<cbs.length;i++){if(cbs[i].checked)sel.push(cbs[i].value);}
  if(sel.length===0){toast('Select at least one preset','warn');return;}
  
  var b={
    enabled:!_optOn,
    presets:sel.join(','),
    target_return:Number(G('optTR').value)||10.0,
    max_loss:Number(G('optML').value)||-10.0
  };
  pJ('/optimizer/toggle',b).then(function(r){return r.json();}).then(function(d){
    if(d.ok){toast(d.state.enabled?'Optimizer ON':'Optimizer OFF',d.state.enabled?'ok':'warn');lOpt();}
  });
}
function lOpt(){
  fetch('/optimizer/status').then(function(r){return r.json();}).then(function(d){
    _optOn=d.enabled;
    G('btnOpt').textContent=d.enabled?'Stop':'Start';
    G('btnOpt').className=d.enabled?'warn':'gold';
    G('optSt').textContent=d.enabled?'🔄 ON':'OFF';
    G('optSt').className='pill '+(d.enabled?'gold':'muted');
    G('optMsg').textContent=d.status_msg||'Idle';
    
    if(_allPresets.length===0){
      fetch('/presets').then(function(r){return r.json();}).then(function(pd){
        _allPresets=Object.keys(pd);
        renderOptCbs(d.presets);
      });
    } else {
      renderOptCbs(d.presets);
    }
    
    if(!d.enabled){
      G('optTR').value=d.target_return;
      G('optML').value=d.max_loss;
    }
  }).catch(function(){});
}

function renderOptCbs(activePresets){
  var c=G('optPrCards'),h='';
  for(var i=0;i<_allPresets.length;i++){
    var p=_allPresets[i];
    // Only check the box if the optimizer is running and it's an active preset,
    // OR if the optimizer is stopped and it was previously selected.
    // We don't want to overwrite user selection while stopped.
    var isChecked = false;
    if (_optOn) {
      isChecked = activePresets.indexOf(p)>=0;
    } else {
      // If stopped, preserve the current DOM state if it exists, otherwise use activePresets
      var existingCb = document.querySelector('.opt-cb[value="'+p+'"]');
      if (existingCb) {
        isChecked = existingCb.checked;
      } else {
        isChecked = activePresets.indexOf(p)>=0;
      }
    }
    
    var chk=isChecked?'checked':'';
    var dis=_optOn?'disabled':'';
    h+='<label class="pill" style="cursor:pointer"><input type="checkbox" class="opt-cb" value="'+p+'" '+chk+' '+dis+'> '+p+'</label>';
  }
  c.innerHTML=h;
}

/* CONFIG */
function lCfg(){
  fetch('/cfg/auto').then(function(r){return r.json();}).then(function(d){
    if(!d.ok)return;var a=d.auto,e=d.exits;
    G('aE').checked=!!a.enabled;G('aMO').value=a.max_open;G('aCD').value=a.cooldown_sec;
    G('aRP').value=Math.round((a.risk_pct||.1)*100);G('aOC').checked=!!a.only_creates;
    G('aMR').value=Math.round((a.min_buy_ratio||.55)*100);G('aMT').value=a.min_buy_count;
    G('aMRi').value=a.min_price_rise_pct;G('aMS').value=a.max_score;G('aML').value=a.min_liq;
    G('eTP').value=e.tp_pct;G('eSL').value=e.sl_pct;G('eSLA').value=e.sl_amount||0;G('eSLO').checked=!!e.stop_loss_on;
    G('eTr').value=e.trail_pct;G('eTrO').checked=!!e.trailing_on;G('eId').value=e.inactivity_sec;
    G('aSt').innerText=a.enabled?'ON':'OFF';
  }).catch(function(){});
}

function sCfg(){
  var b={enabled:!!G('aE').checked,max_open:Number(G('aMO').value)||3,cooldown_sec:Number(G('aCD').value)||15,
    risk_pct:Number(G('aRP').value)||10,min_buy_ratio:Number(G('aMR').value)||55,
    min_buy_count:Number(G('aMT').value)||5,min_price_rise_pct:Number(G('aMRi').value)||0,
    max_score:Number(G('aMS').value)||100,min_liq:Number(G('aML').value)||0,
    only_creates:!!G('aOC').checked,tp_pct:Number(G('eTP').value)||20,
    sl_pct:Number(G('eSL').value)||10,sl_amount:Number(G('eSLA').value)||0,stop_loss_on:!!G('eSLO').checked,
    trail_pct:Number(G('eTr').value)||5,trailing_on:!!G('eTrO').checked,
    inactivity_sec:Number(G('eId').value)||300};
  pJ('/cfg/auto',b).then(function(r){return r.json();}).then(function(d){if(d.ok)toast('Saved','ok');}).catch(function(){toast('Failed','warn');});
}

function rBt(){if(!confirm('Clear?'))return;pJ('/cfg/auto/reset_bought').then(function(){toast('Cleared','ok');});}

/* DATA */
function lPf(){return fetch('/broker/perf').then(function(r){return r.json();}).then(function(d){G('eq').innerText=usd(d.equity);G('ov').innerText=usd(d.open_value);G('rt').innerText=fm(d.return_percent,2)+'%';G('cp').innerText=usd(d.capital);G('tr').innerText=d.trades||0;G('wn').innerText=fm(d.win_rate_percent,1)+'%';G('dd').innerText=fm(d.max_dd_percent,1)+'%';}).catch(function(){});}
function lSt(){return fetch('/debug/status').then(function(r){return r.json();}).then(function(d){G('tk').innerText=d.tracked||0;G('sl').innerText=usd(d.sol_usd);}).catch(function(){});}

function lPos(){
  return fetch('/broker/positions').then(function(r){return r.json();}).then(function(d){
    var tb=G('pR');
    if(!d.ok||!d.positions||!d.positions.length){tb.innerHTML='<tr><td colspan="8" class="muted">No positions.</td></tr>';G('pCt').innerText='0';return;}
    G('pCt').innerText=d.positions.length;var h='';
    for(var i=0;i<d.positions.length;i++){var p=d.positions[i],c=p.pnl>=0?'pos':'neg';
      h+='<tr>'+mc(p.mint)+'<td>'+fm(p.units,2)+'</td><td>'+usdP(p.entry_price)+'</td><td>'+usdP(p.price_usd)+'</td><td>'+usd(p.value)+'</td><td class="'+c+'">'+usd(p.pnl)+'</td><td class="'+c+'">'+fm(p.pnl_pct,2)+'%</td><td><button class="warn" style="padding:2px 6px;font-size:11px" onclick="sM2(\''+p.mint+'\',0.5)">50%</button> <button class="warn" style="padding:2px 6px;font-size:11px" onclick="sM2(\''+p.mint+'\',1)">Exit</button></td></tr>';}
    tb.innerHTML=h;
  }).catch(function(){});
}

function lSl(){
  return fetch('/sells/recent').then(function(r){return r.json();}).then(function(a){
    var tb=G('sR');if(!a||!a.length){tb.innerHTML='<tr><td colspan="6" class="muted">None.</td></tr>';return;}
    var h='';for(var i=0;i<Math.min(a.length,15);i++){var s=a[i],t=s.ts?(s.ts.split('T')[1]||'').split('.')[0]:'',c=(s.upnl_pct!=null&&s.upnl_pct>=0)?'pos':'neg';
      h+='<tr><td class="muted">'+t+'</td>'+mc(s.mint)+'<td>'+(s.reason||'')+'</td><td>'+fm(s.units,2)+'</td><td>'+usdP(s.price)+'</td><td class="'+c+'">'+(s.upnl_pct!=null?fm(s.upnl_pct,2)+'%':'-')+'</td></tr>';}
    tb.innerHTML=h;
  }).catch(function(){});
}

function lTk(){
  return fetch('/tokens').then(function(r){return r.json();}).then(function(arr){
    var tb=G('tR');if(!Array.isArray(arr)||!arr.length){tb.innerHTML='<tr><td colspan="17" class="muted">No tokens.</td></tr>';return;}
    var q=(G('sQ').value||'').toLowerCase();
    var f=arr;if(q)f=arr.filter(function(t){return((t.mint||'')+(t.name||'')+(t.symbol||'')).toLowerCase().indexOf(q)>=0;});
    f.sort(function(a,b){if(a.in_position!==b.in_position)return a.in_position?-1:1;return(b.updated_at?new Date(b.updated_at).getTime():0)-(a.updated_at?new Date(a.updated_at).getTime():0);});
    var h='';
    for(var i=0;i<Math.min(f.length,200);i++){
      var t=f[i],pc=(t.upnl_pct!=null&&t.upnl_pct>=0)?'pos':(t.upnl_pct!=null?'neg':''),
        rc=(t.rise_pct||0)>0?'pos':'muted',mk=(t.macd_hist||0)>0?'pos':'neg',
        nm=t.name&&t.name!=='Unknown'?t.name:'-',sy=t.symbol||'-',
        lq=t.total_liquidity>0?usd(t.total_liquidity):'-',sc=t.score_norm>0?fm(t.score_norm,0):'-';
      h+='<tr>'+mc(t.mint);
      h+='<td title="'+(t.name||'')+'">'+nm.slice(0,12)+'</td>';
      h+='<td>'+sy.slice(0,6)+'</td><td>'+sc+'</td><td>'+lq+'</td>';
      h+='<td>'+usdP(t.price_usd)+'</td><td class="'+rc+'">'+fm(t.rise_pct,1)+'%</td>';
      h+='<td>'+fm(t.rsi,0)+'</td><td class="'+mk+'">'+fm(t.macd_hist,4)+'</td><td>'+fm(t.roc,1)+'</td>';
      h+='<td class="pos">'+(t.buy_count||0)+'</td><td class="neg">'+(t.sell_count||0)+'</td>';
      h+='<td>'+fm((t.buy_ratio||0)*100,0)+'%</td>';
      h+='<td>'+(t.in_position?'✅':'')+'</td>';
      h+='<td class="'+pc+'">'+(t.upnl_pct!=null?fm(t.upnl_pct,1)+'%':'')+'</td>';
      h+='<td class="muted">'+(t.source||'-')+'</td>';
      h+='<td class="muted">'+ta(t.updated_at)+'</td></tr>';
    }
    tb.innerHTML=h;
  }).catch(function(){G('tR').innerHTML='<tr><td colspan="17" class="muted">Error.</td></tr>';});
}

/* ACTIONS */
function doBuy(){
  var mint=(G('mIn').value||'').trim();
  if(!mint){toast('Enter mint','warn');return;}
  var body={mint:mint};var amt=Number(G('bAmt').value);if(amt>0)body.notional=amt;
  var url=_live?'/action/live_buy':'/action/paper_buy';
  if(_live)body.usd_amount=body.notional||10;
  pJ(url,body).then(function(r){return r.json();}).then(function(d){
    if(d.ok){var m=_live?'LIVE Bought! sig:'+(d.tx_sig||'').slice(0,12):'Bought @ $'+Number(d.price||d.entry_price||0).toFixed(10);toast(m,'ok');}
    else{
      var err=d.error||'Failed';
      toast(err,'warn');
      if(_live)console.error('[live_buy] Error:',err);
    }
    loop();
  }).catch(function(e){toast('Network error: '+e,'warn');});
}
function doSell(){var mint=(G('mIn').value||'').trim();if(!mint){toast('Enter mint','warn');return;}sM2(mint,1);}
function sM2(mint,frac){
  if(!confirm('Sell '+Math.round(frac*100)+'% of '+sh(mint)+'?'))return;
  var url=_live?'/action/live_sell':'/action/paper_sell';
  pJ(url,{mint:mint,frac:frac,units:0}).then(function(r){return r.json();}).then(function(d){
    if(d.ok)toast('Sold','ok');
    else{
      var err=d.error||'Failed';
      toast(err,'warn');
      if(_live)console.error('[live_sell] Error:',err);
    }
    loop();
  }).catch(function(e){toast('Network error: '+e,'warn');});
}

/* MAIN */
function loop(){
  Promise.all([lPf(),lSt(),lPos(),lSl(),lTk(),lAB(),lOpt(),lW(),lM()])
  .catch(function(){}).then(function(){
    var s=Number(G('rSel').value)||5;setTimeout(loop,s*1000);
  });
}

/* WIRE */
G('btnWC').onclick=sM;
G('btnWD').onclick=doWD;
G('tRO').onclick=function(){stab('ro');};
G('tFull').onclick=function(){stab('full');};
G('tGen').onclick=function(){stab('gen');};
G('btnROSub').onclick=doROC;
G('btnROCan').onclick=hM;
G('btnFSub').onclick=doFC;
G('btnFCan').onclick=hM;
G('btnGen').onclick=doGenerate;
G('btnGenCan').onclick=hM;
G('btnGenConnect').onclick=doGenConnect;
G('btnCpPub').onclick=function(){cpGen('genPub');};
G('btnCpPK').onclick=function(){cpGen('genPK');};
G('btnMode').onclick=doMS;
G('btnAB').onclick=tAB;
G('btnAR').onclick=rAB;
G('btnSL').onclick=tSL;
G('btnUSL').onclick=setUSL;
G('btnOpt').onclick=tOpt;
G('btnB').onclick=doBuy;
G('btnS').onclick=doSell;
G('btnSC').onclick=sCfg;
G('btnRB').onclick=rBt;
G('inPub').onkeydown=function(e){if(e.key==='Enter')doROC();};
G('inPK').onkeydown=function(e){if(e.key==='Enter')doFC();};
G('wModal').onclick=function(e){if(e.target===G('wModal'))hM();};

lCfg();
loop();