var _live=false,_wOn=false,_canTr=false,_abOn=false;

function G(id){return document.getElementById(id);}
function usd(v){return(v==null||isNaN(v))?'-':'$'+(Math.abs(v)<1?Number(v).toFixed(6):Number(v).toFixed(2));}
function usdP(v){return(v==null||isNaN(v))?'-':'$'+(Math.abs(v)<1?Number(v).toFixed(8):Number(v).toFixed(4));}
function fm(v,d){d=d||2;return(v==null||isNaN(v))?'-':Number(v).toFixed(d);}
function sh(m){return(m||'').slice(0,6)+'...';}
function dx(m){return'https://dexscreener.com/solana/'+encodeURIComponent(m||'');}
function ta(iso){if(!iso)return'';var s=(Date.now()-new Date(iso).getTime())/1000;if(s<60)return Math.floor(s)+'s';if(s<3600)return Math.floor(s/60)+'m';return Math.floor(s/3600)+'h';}
function toast(m,t){t=t||'ok';var w=G('tW'),e=document.createElement('div');e.className='tst '+t;e.textContent=m;w.appendChild(e);setTimeout(function(){e.style.opacity='0';setTimeout(function(){e.remove();},300);},2500);}
// Toast with a clickable link — stays longer so user can click it
function toastLink(m,linkText,url,t){
  t=t||'ok';var w=G('tW'),e=document.createElement('div');e.className='tst '+t;
  e.innerHTML=m+' <a href="'+url+'" target="_blank" style="color:#9fb4ff;text-decoration:underline;font-weight:600">'+linkText+'</a>';
  w.appendChild(e);
  setTimeout(function(){e.style.opacity='0';setTimeout(function(){e.remove();},300);},6000); // 6s so user can click
}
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
    if(_live){
      bg.textContent='🔴 LIVE';bg.className='mb live';
      bt.textContent='Switch to PAPER';bt.className='paper-btn';
      bb.textContent='LIVE Buy';bb.className='live-btn';
    } else {
      bg.textContent='📝 PAPER';bg.className='mb paper';
      bt.textContent='Switch to LIVE';bt.className='live-btn';
      // If a wallet is connected in paper mode, label the buy button clearly
      bb.textContent=d.wallet_connected?'Paper Buy':'Paper Buy';
      bb.className='ok';
    }
  }).catch(function(){});
}

/* AUTOBOT */
var _slOn=false;
function tAB(){pJ('/autobot/toggle',{enabled:!_abOn}).then(function(r){return r.json();}).then(function(d){if(d.ok)toast(d.enabled?'Bot ON':'Bot OFF',d.enabled?'ok':'warn');lAB();});}
function fPr(n){if(!confirm('Force: '+n+'?'))return;pJ('/autobot/force_preset',{preset:n}).then(function(r){return r.json();}).then(function(d){if(d.ok)toast('Set: '+n,'ok');lAB();});}
function rAB(){if(!confirm('Reset?'))return;pJ('/autobot/reset').then(function(){toast('Reset','ok');lAB();});}
function tSL(){pJ('/cfg/auto',{stop_loss_on:!_slOn}).then(function(r){return r.json();}).then(function(d){if(d.ok){_slOn=d.exits.stop_loss_on;toast(_slOn?'SL ON':'SL OFF',_slOn?'ok':'warn');lAB();}else{toast('SL toggle failed','warn');}}).catch(function(){toast('SL toggle failed','warn');});}
function setUSL(){var btn=G('btnUSL');if(btn.textContent==='Clear'){pJ('/cfg/auto',{user_sl_pct:null}).then(function(r){return r.json();}).then(function(d){if(d.ok){G('uSL').value='';toast('SL user override cleared','ok');lAB();}}).catch(function(){toast('SL clear failed','warn');});return;}var v=G('uSL').value;if(!v||isNaN(parseFloat(v))){toast('Enter a SL %','warn');return;}var pct=parseFloat(v);if(pct<0.1){toast('SL must be >= 0.1%','warn');return;}pJ('/cfg/auto',{user_sl_pct:pct}).then(function(r){return r.json();}).then(function(d){if(d.ok){toast('SL set to '+pct+'%','ok');lAB();}}).catch(function(){toast('SL set failed','warn');});}
function setURisk(){var v=parseFloat(G('uRisk').value);if(isNaN(v)||v<0.5){toast('Enter a risk % (min 0.5)','warn');return;}if(v>50){toast('Max risk is 50% — are you sure?','warn');}pJ('/cfg/auto',{risk_pct:v}).then(function(r){return r.json();}).then(function(d){if(d.ok){toast('Risk set to '+v+'%','ok');lAB();}}).catch(function(){toast('Risk update failed','warn');});}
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
    // Risk per trade pill: "5.00% = $3.97"
    if(d.risk_pct!=null){
      G('abRiskPct').textContent=fm(d.risk_pct,2)+'%';
      G('abRiskUsd').textContent=d.risk_usd>0?usd(d.risk_usd):'$0.00';
      G('abRisk').title='Each trade risks '+fm(d.risk_pct,2)+'% of wallet ≈ '+usd(d.risk_usd);
      // Populate input with current base risk (before multiplier) if not actively editing
      if(document.activeElement!==G('uRisk')){
        G('uRisk').value=fm(d.base_risk_pct!=null?d.base_risk_pct:d.risk_pct,1);
      }
    }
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
var _optTRDirty=false;  // true once user has manually edited the Target field
var _optMLDirty=false;  // true once user has manually edited the Max Loss field
function tOpt(){
  var sel=[];
  var cbs=document.querySelectorAll('.opt-cb');
  for(var i=0;i<cbs.length;i++){if(cbs[i].checked)sel.push(cbs[i].value);}
  if(sel.length===0){toast('Select at least one preset','warn');return;}

  var trVal=parseFloat(G('optTR').value);
  var mlVal=parseFloat(G('optML').value);
  // Validate — show error rather than silently snapping to defaults
  if(isNaN(trVal)){toast('Enter a valid Target Return %','warn');return;}
  if(isNaN(mlVal)){toast('Enter a valid Max Loss %','warn');return;}

  var b={
    enabled:!_optOn,
    presets:sel.join(','),
    target_return:trVal,
    max_loss:mlVal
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

    // Only update the input fields from the server if the user hasn't typed in them.
    // This prevents the poll loop from overwriting values the user is editing.
    if(!_optTRDirty) G('optTR').value=d.target_return;
    if(!_optMLDirty) G('optML').value=d.max_loss;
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
    if(d.slippage_bps!=null){G('aSLIP').value=d.slippage_bps;} 
    G('aMR').value=Math.round((a.min_buy_ratio||.55)*100);G('aMT').value=a.min_buy_count;
    G('aMRi').value=a.min_price_rise_pct;G('aMS').value=a.max_score;G('aML').value=a.min_liq;
    G('eTP').value=e.tp_pct;G('eSL').value=e.sl_pct;G('eSLA').value=e.sl_amount||0;G('eSLO').checked=!!e.stop_loss_on;
    G('eTr').value=e.trail_pct;G('eTrO').checked=!!e.trailing_on;G('eId').value=e.inactivity_sec;
    G('aSt').innerText=a.enabled?'ON':'OFF';
  }).catch(function(){});
}

function sCfg(){
  var b={enabled:!!G('aE').checked,max_open:Number(G('aMO').value)||3,cooldown_sec:Number(G('aCD').value)||15,
    risk_pct:Number(G('aRP').value)||10,slippage_bps:Number(G('aSLIP').value)||3000,min_buy_ratio:Number(G('aMR').value)||55,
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
function lPf(){return fetch('/broker/perf').then(function(r){return r.json();}).then(function(d){
  G('eq').innerText=usd(d.equity);
  G('ov').innerText=usd(d.open_value);
  var ret=d.return_percent;
  var retEl=G('rt');
  retEl.innerText=(ret>=0?'+':'')+fm(ret,2)+'%';
  retEl.className=ret>=0?'pos':'neg';
  G('cp').innerText=usd(d.capital);
  G('tr').innerText=d.trades||0;
  var wr=d.win_rate_percent;
  var wnEl=G('wn');
  wnEl.innerText=fm(wr,1)+'%';
  wnEl.className=wr>=50?'pos':'neg';
  var dd=d.max_dd_percent;
  var ddEl=G('dd');
  ddEl.innerText=fm(dd,1)+'%';
  ddEl.className=dd<-5?'neg':'muted';
  // SOL pill: always set from wallet data when sol_balance is present (even $0.00)
  // sol_balance===0 is valid (empty wallet); only skip if the field is missing entirely
  if(d.sol_balance!=null){
    G('sl').innerText=usd(d.wallet_usd);
    G('sl').title=fm(d.sol_balance,4)+' SOL';
    G('sl')._walletSet=true;
  }
}).catch(function(){});}
function lSt(){return fetch('/debug/status').then(function(r){return r.json();}).then(function(d){
  G('tk').innerText=d.tracked||0;
  var slEl=G('sl');
  if(slEl._walletSet) return;  // lPf already wrote the real wallet value — don't overwrite
  if(d.wallet_connected){
    slEl.innerText=usd(d.wallet_usd);
    slEl.title=fm(d.sol_balance,4)+' SOL';
  } else {
    slEl.innerText='$'+fm(d.sol_usd,2);
    slEl.title='SOL price';
    slEl._walletSet=false;
  }
  // RPC warning banner
  var rw=G('rpcWarn');
  if(d.is_public_rpc){
    rw.style.display='block';
    G('rpcWarnUrl').textContent=d.rpc_url||'';
  } else {
    rw.style.display='none';
  }
  // Jupiter DNS warning banner
  var jw=G('jupWarn');
  if(d.jup_dns_ok===false){
    jw.style.display='block';
    G('jupWarnUrl').textContent=d.jup_base||'';
  } else {
    jw.style.display='none';
  }
}).catch(function(){});}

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
    if(d.ok){
      if(_live&&d.tx_sig){
        toastLink('✅ LIVE Buy confirmed!','View on Solscan →','https://solscan.io/tx/'+d.tx_sig,'ok');
      } else {
        toast('Bought @ $'+Number(d.price||d.entry_price||0).toFixed(10),'ok');
      }
    } else {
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
    if(d.ok){
      if(_live&&d.tx_sig){
        toastLink('✅ LIVE Sell confirmed!','View on Solscan →','https://solscan.io/tx/'+d.tx_sig,'ok');
      } else {
        toast('Sold','ok');
      }
    } else {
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
G('btnScan').onclick=function(){
  var out=G('scanOut');
  fetch('/debug/scan').then(function(r){return r.json();}).then(function(d){
    if(!d.ok){out.textContent='Error';out.style.display='block';return;}
    var g=d.gate_counts||{};
    var f=d.active_filters||{};
    var lines=[
      '📊 Gate Breakdown  ('+d.tracked+' tracked tokens, '+d.open_positions+' open)',
      '────────────────────────────────────────────',
      '✅ Passed all gates: '+( g.passed||0),
      '',
      '❌ Filtered out:',
      '  no_price      '+( g.no_price||0)+'   (no price data yet)',
      '  in_position   '+(g.in_position||0)+'   (already holding)',
      '  min_txns      '+(g.min_txns||0)+'   (need '+f.min_buy_count+' txns)',
      '  buy_ratio     '+(g.buy_ratio||0)+'   (need '+Math.round(f.min_buy_ratio*100)+'% buys)',
      '  price_rise    '+(g.price_rise||0)+'   (need +'+f.min_price_rise_pct+'% from entry)',
      '  freeze_auth   '+(g.freeze_auth||0)+'   (freeze authority enabled)',
      '  mint_auth     '+(g.mint_auth||0)+'   (mint authority enabled)',
      '  creator_pct   '+(g.creator_pct||0)+'   (creator holds >'+f.max_creator_pct+'%)',
      '  top10_pct     '+(g.top10_pct||0)+'   (top 10 hold >'+f.max_top10_pct+'%)',
      '  dex_gates     '+(g.dex_gates||0)+'   (DexScreener filters)',
      '  re_entry_cd   '+(g.re_entry_cd||0)+'   ('+f.re_entry_cooldown+'s cooldown after sell)',
      '  only_creates  '+(g.only_creates||0)+'   (only_creates='+f.only_creates+')',
      '',
      '💡 If min_txns or buy_ratio are the big numbers, tokens are passing pre-gates',
      '   but not meeting transaction thresholds. Consider lowering min_buy_count.',
    ];
    out.textContent=lines.join('\n');
    out.style.display=out.style.display==='none'?'block':'none';
  }).catch(function(e){out.textContent='fetch error: '+e;out.style.display='block';});
};
G('btnSL').onclick=tSL;
G('btnUSL').onclick=setUSL;
G('btnURisk').onclick=setURisk;
G('btnOpt').onclick=tOpt;
G('btnB').onclick=doBuy;
G('btnS').onclick=doSell;
G('btnSC').onclick=sCfg;
G('btnRB').onclick=rBt;
G('inPub').onkeydown=function(e){if(e.key==='Enter')doROC();};
G('inPK').onkeydown=function(e){if(e.key==='Enter')doFC();};
G('wModal').onclick=function(e){if(e.target===G('wModal'))hM();};

/* ── TRADE HISTORY MODAL ─────────────────────────────────────────────── */
var _thPage=1;
var _thPerPage=50;
var _thAllTrades=[];   // full local cache for filtering + CSV
var _thFilter='ALL';
var _thSearch='';

function openTH(){
  G('thModal').classList.add('show');
  _thPage=1;
  fetchAllTrades();
}
function closeTH(){G('thModal').classList.remove('show');}
G('thModal').onclick=function(e){if(e.target===G('thModal'))closeTH();};
G('btnThCls').onclick=closeTH;
G('btnTH').onclick=openTH;

function fetchAllTrades(){
  // Fetch up to 2000 trades in one call for local filtering
  fetch('/broker/trades?page=1&per_page=2000')
    .then(function(r){return r.json();})
    .then(function(d){
      _thAllTrades=(d.trades||[]).slice().reverse(); // chronological order
      renderTH();
    }).catch(function(){G('thBody').innerHTML='<tr><td colspan="11" class="muted">Failed to load.</td></tr>';});
}

function filteredTrades(){
  var q=_thSearch.toLowerCase();
  return _thAllTrades.filter(function(t){
    if(_thFilter==='SELL'&&t.act!=='SELL') return false;
    if(_thFilter==='BUY'&&t.act!=='BUY') return false;
    if(_thFilter==='WIN'&&(t.act!=='SELL'||t.pnl<=0)) return false;
    if(_thFilter==='LOSS'&&(t.act!=='SELL'||t.pnl>=0)) return false;
    if(q&&t.mint.toLowerCase().indexOf(q)<0) return false;
    return true;
  });
}

function renderTH(){
  var trades=filteredTrades();
  var total=trades.length;
  var totalPages=Math.max(1,Math.ceil(total/_thPerPage));
  _thPage=Math.min(_thPage,totalPages);
  var start=(_thPage-1)*_thPerPage;
  var page=trades.slice(start,start+_thPerPage);

  G('thCount').textContent=total+' trade'+(total!==1?'s':'');
  G('thPage').textContent='Page '+_thPage+' / '+totalPages;
  G('thPrev').disabled=(_thPage<=1);
  G('thNext').disabled=(_thPage>=totalPages);

  // Summary stats from ALL sells in full set
  var allSells=_thAllTrades.filter(function(t){return t.act==='SELL';});
  var wins=allSells.filter(function(t){return t.pnl>0;});
  var totalPnl=allSells.reduce(function(s,t){return s+(t.pnl||0);},0);
  var avgPnlPct=allSells.length?allSells.reduce(function(s,t){return s+(t.pnl_pct||0);},0)/allSells.length:0;
  var best=allSells.length?Math.max.apply(null,allSells.map(function(t){return t.pnl_pct||0;})):0;
  var worst=allSells.length?Math.min.apply(null,allSells.map(function(t){return t.pnl_pct||0;})):0;
  var wr=allSells.length?(wins.length/allSells.length*100):0;

  var sc=G('thSum');
  sc.innerHTML=[
    ['Total PnL', (totalPnl>=0?'+':'')+usd(totalPnl), totalPnl>=0?'pos':'neg'],
    ['Win Rate', fm(wr,1)+'%', wr>=50?'pos':'neg'],
    ['Avg Return', (avgPnlPct>=0?'+':'')+fm(avgPnlPct,1)+'%', avgPnlPct>=0?'pos':'neg'],
    ['Best Trade', '+'+fm(best,1)+'%', 'pos'],
    ['Worst Trade', fm(worst,1)+'%', 'neg'],
    ['Total Sells', allSells.length, ''],
    ['Total Buys', _thAllTrades.filter(function(t){return t.act==='BUY';}).length, ''],
  ].map(function(s){
    return '<div class="sstat"><span class="muted">'+s[0]+'</span><b class="'+(s[2]||'')+'">'+s[1]+'</b></div>';
  }).join('');

  // Table rows
  var globalIdx=start;
  var rows=page.map(function(t){
    globalIdx++;
    var isSell=(t.act==='SELL');
    var isWin=isSell&&(t.pnl||0)>0;
    var rowCls=isSell?(isWin?'th-row-sell-win':'th-row-sell-loss'):'th-row-buy';
    var ts=t.ts?t.ts.replace('T',' ').slice(0,19):'—';
    var mintShort=t.mint?t.mint.slice(0,6)+'…'+t.mint.slice(-4):'—';
    var mintLink=t.mint?'<span class="th-mint" onclick="window.open(\'https://solscan.io/token/'+t.mint+'\',\'_blank\')" title="'+t.mint+'">'+mintShort+'</span>':'—';
    var pnlD=isSell?((t.pnl||0)>=0?'<span class="pos">+'+usd(t.pnl)+'</span>':'<span class="neg">'+usd(t.pnl)+'</span>'):'—';
    var pnlP=isSell?((t.pnl_pct||0)>=0?'<span class="pos">+'+ fm(t.pnl_pct,2)+'%</span>':'<span class="neg">'+fm(t.pnl_pct,2)+'%</span>'):'—';
    var entry=isSell&&t.entry?fmPrice(t.entry):'—';
    var actBadge=isSell
      ?'<span style="color:var(--warn);font-weight:700">SELL</span>'
      :'<span style="color:var(--ok);font-weight:700">BUY</span>';
    var reason=t.reason||'—';
    return '<tr class="'+rowCls+'">'
      +'<td class="muted">'+globalIdx+'</td>'
      +'<td style="font-size:10px;white-space:nowrap">'+ts+'</td>'
      +'<td>'+actBadge+'</td>'
      +'<td>'+mintLink+'</td>'
      +'<td>'+(t.units?fm(t.units,2):'—')+'</td>'
      +'<td>'+(t.price?fmPrice(t.price):'—')+'</td>'
      +'<td>'+entry+'</td>'
      +'<td>'+pnlD+'</td>'
      +'<td>'+pnlP+'</td>'
      +'<td style="font-size:10px;color:var(--muted)">'+reason+'</td>'
      +'<td style="font-size:10px">'+usd(t.capital||0)+'</td>'
      +'</tr>';
  }).join('');
  G('thBody').innerHTML=rows||'<tr><td colspan="11" class="muted">No trades match filter.</td></tr>';
}

function fmPrice(p){
  if(!p||p===0) return '—';
  if(p<0.000001) return '$'+p.toExponential(3);
  if(p<0.01) return '$'+p.toFixed(8);
  if(p<1) return '$'+p.toFixed(5);
  return '$'+p.toFixed(4);
}

// Pagination
G('thPrev').onclick=function(){if(_thPage>1){_thPage--;renderTH();}};
G('thNext').onclick=function(){_thPage++;renderTH();};

// Filter + search
G('thFilter').onchange=function(){_thFilter=this.value;_thPage=1;renderTH();};
G('thSearch').oninput=function(){_thSearch=this.value.trim();_thPage=1;renderTH();};

// CSV Download
G('btnThDl').onclick=function(){
  var trades=filteredTrades();
  var rows=[['#','Time','Type','Mint','Units','Price','Entry','PnL_USD','PnL_PCT','Reason','Capital']];
  trades.forEach(function(t,i){
    rows.push([
      i+1,
      t.ts||'',
      t.act||'',
      t.mint||'',
      t.units!=null?t.units:'',
      t.price!=null?t.price:'',
      t.entry!=null?t.entry:'',
      t.pnl!=null?t.pnl:'',
      t.pnl_pct!=null?t.pnl_pct:'',
      t.reason||'',
      t.capital!=null?t.capital:'',
    ]);
  });
  var csv=rows.map(function(r){
    return r.map(function(c){
      var s=String(c);
      if(s.indexOf(',')>=0||s.indexOf('"')>=0||s.indexOf('\n')>=0)
        s='"'+s.replace(/"/g,'""')+'"';
      return s;
    }).join(',');
  }).join('\n');
  var blob=new Blob([csv],{type:'text/csv'});
  var a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download='trade_history_'+new Date().toISOString().slice(0,10)+'.csv';
  document.body.appendChild(a);a.click();document.body.removeChild(a);
  toast('CSV downloaded ('+trades.length+' trades)','ok');
};

lCfg();
loop();