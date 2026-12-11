/* ---------- v2 server (FastAPI on Render, config.js): sign-in, tickets, live chat and AI go through it ----------
   On page load the server is checked (GET /api/health). A free Render service sleeps when idle and needs up to a minute to wake up:
   meanwhile "Server is waking up…" is shown. If it does not answer within 60 s (or there is no server at all: no API_BASE, the page
   opened as a file, ?api=off, or localStorage hd-api=off) the site works only in this browser, exactly as in v1 (localStorage, nlu.js).
   The token (JWT) is kept in sessionStorage and sent as Authorization: Bearer. While signed in to the server, tickets and live chats
   come from the server; the browser's own copies stay in localStorage (srvKeep in app.js) for offline use.
   Bookings, ratings of answers, the knowledge base and Analytics still live in localStorage (next step). */
const HDAPI=(()=>{
  const C=window.HD_CONFIG||{},BASE=String(C.API_BASE||'').replace(/\/+$/,''),
    WSB=String(C.WS_BASE||BASE.replace(/^http/,'ws')).replace(/\/+$/,'');
  const WAIT=60000,REQ_T=15000,FAST=1500;
  let state='pending',readyP=null,shown=false,showT=null,hideT=null,attached=false,ws=null,wsTry=0,wsT=null,pingT=null,outbox=[];
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  const ss={get:k=>{try{return JSON.parse(sessionStorage.getItem(k)||'null')}catch(_){return null}},
    set:(k,v)=>{try{v==null?sessionStorage.removeItem(k):sessionStorage.setItem(k,JSON.stringify(v))}catch(_){}}};
  function off(){try{if(/[?&]api=off\b/.test(location.search)||localStorage.getItem('hd-api')==='off')return true}catch(_){}
    return !BASE||location.protocol==='file:'}
  const tok=()=>{const t=ss.get('hd-token');return t&&t.t&&t.exp>Date.now()?t:null};
  const keep=d=>ss.set('hd-token',{t:d.access_token,sub:d.login,role:d.role,name:d.name,exp:Date.now()+d.expires_in*1000-60000});

  /* the status line at the top: "Server is waking up…" while waiting, "Working offline…" for a few seconds after giving up */
  function banner(key){let b=document.getElementById('api-banner');
    if(!b){if(!key)return;b=document.createElement('div');b.id='api-banner';b.className='api-banner';b.setAttribute('role','status');b.setAttribute('aria-live','polite');document.body.appendChild(b)}
    clearTimeout(hideT);
    if(!key){b.hidden=true;delete b.dataset.i18n;b.textContent='';return}
    b.dataset.i18n=key;b.dataset.kind=key.slice(4);b.textContent=tr(key);b.hidden=false;
    if(key!=='api.waking')hideT=setTimeout(()=>banner(null),7000)}

  /* -> Promise<boolean>: is the server there? Waits up to 60 s for a sleeping service; three quick network errors in a row
     (no such server, blocked by CORS, no internet) end the wait early */
  function start(){if(readyP)return readyP;
    if(off()){state='offline';return readyP=Promise.resolve(false)}
    const t0=Date.now();let fast=0;
    showT=setTimeout(()=>{if(state==='pending'){shown=true;banner('api.waking')}},1200);
    readyP=(async()=>{
      while(Date.now()-t0<WAIT){const a=Date.now();
        try{const r=await fetch(BASE+'/api/health',{cache:'no-store',signal:AbortSignal.timeout(Math.max(1000,WAIT-(Date.now()-t0)))});
          if(r.ok){state='online';clearTimeout(showT);banner(null);return true}
          fast=0}                                  /* 502 / 503 while Render starts the service: keep waiting */
        catch(_){if(Date.now()-a<FAST){if(++fast>=3)break}else fast=0}
        await sleep(2000)}
      state='offline';clearTimeout(showT);if(shown)banner('api.offline');else banner(null);return false})();
    return readyP}

  /* one API call -> data; throws {net} (no answer), {auth} (token expired) or {status, error} */
  async function req(method,path,body){const t=tok(),ctl=new AbortController(),tm=setTimeout(()=>ctl.abort(),REQ_T);let r;
    try{r=await fetch(BASE+path,{method,cache:'no-store',signal:ctl.signal,body:body==null?undefined:JSON.stringify(body),
      headers:Object.assign({'Content-Type':'application/json'},t?{Authorization:'Bearer '+t.t}:{})})}
    catch(_){throw{net:true}}finally{clearTimeout(tm)}
    if(r.status===401&&t&&!path.startsWith('/api/auth/')){expired();throw{auth:true}}
    let d=null;try{d=await r.json()}catch(_){}
    if(!r.ok)throw{status:r.status,error:d&&d.error,data:d};
    return d}

  /* the server stopped answering in the middle of the work: continue in this browser */
  function fail(){state='offline';detach();banner('api.offline');if(typeof sync==='function')sync()}
  function expired(){ss.set('hd-token',null);detach();if(typeof toLogin==='function'&&U){toLogin();loginErr(tr('api.expired'))}}

  /* ---------- sign-in ---------- */
  async function login(id,pw){ss.set('hd-token',null);
    if(!await start())return{net:true};
    try{const d=await req('POST','/api/auth/login',{login:id,password:pw});keep(d);return{ok:true,login:d.login}}
    catch(e){return e.status===401||e.status===422?{bad:true}:e.status===429?{limited:true}:{net:true}}}
  async function guest(){ss.set('hd-token',null);
    if(!await start())return false;
    try{keep(await req('POST','/api/auth/guest'));return true}catch(_){return false}}
  function logout(){detach();ss.set('hd-token',null);ss.set('hd-seen',null)}
  /* demo students that exist only on the server (fictional IDs numbered 9xx): a plain profile without the demo records of app.js;
     the programme and the year of study come from the ID (idProfile in app.js, backend/programs.js) */
  const extra={};
  function account(k){const t=tok();if(!t||t.sub!==k||t.role!=='student')return null;
    const n=t.name||k,p=idProfile(k);return extra[k]||(extra[k]={role:'student',full:n,name:n,first:n,ini:n.charAt(0).toUpperCase(),color:'#5a6a80',prog:p.prog,year:p.year,
      advisor:'Ayaulym',tuition:0,paid:0,due:null,hold:null,sch:'none',courses:[],login:k,id:k,mail:n.toLowerCase()+'@university.demo',dorm:null})}

  /* ---------- server data in st (SRV_KEYS in app.js: tickets, live chats, knowledge base …) ---------- */
  function attach(){const t=tok();
    if(attached||!t||!U||state==='offline'||(U.role==='guest'?t.role!=='guest':t.sub!==U.login))return false;
    attached=true;srvKeep={};SRV_KEYS.forEach(k=>{srvKeep[k]=st[k]});
    /* until the server answers: no tickets, chats or log; the knowledge base keeps a copy of the local one so the bot can answer */
    st.tickets=[];st.live=[];st.events=[];st.convs={};summ=null;st.kb=JSON.parse(JSON.stringify(st.kb||[]));
    refresh();wsOpen();return true}
  function detach(){wsClose();outbox=[];if(!attached)return;attached=false;
    if(srvKeep){SRV_KEYS.forEach(k=>{st[k]=srvKeep[k]});srvKeep=null}}
  async function refresh(){
    if(!await start())return attached&&fail();
    try{const t=tok(),[tk,ls,kb,ev,cv,sm]=await Promise.all([t&&t.role!=='guest'?req('GET','/api/tickets'):null,req('GET','/api/chat/sessions'),req('GET','/api/kb'),t&&t.role==='staff'?req('GET','/api/events'):null,
        t&&t.role!=='guest'?req('GET','/api/convs'):null,t&&t.role!=='guest'?req('GET','/api/me/summary'):null]);
      if(!attached)return;
      if(tk)st.tickets=tk;
      st.kb=kbToday(kb);
      if(ev)st.events=ev;                   /* staff: the log without names or IDs, for Analytics and Review */
      if(cv){st.convs={[U.login]:cv};summ=sm;
        /* after a reload the current conversation is shown again once it has arrived (unless the user has started a new one) */
        if(curConv&&convGet(U.login,curConv)&&$('log').querySelectorAll('.row.me').length===0)loadChat()}
      const seen=ss.get('hd-seen')||{};
      st.live=ls.map(c=>liveMap(c,seen[c.id]!=null?seen[c.id]:c.msgs.length));
      if(liveMine()&&!mode)mode='live';      /* an open live chat continues after a reload */
      liveSync();save();sync()}
    catch(e){if(e.net)fail()}}
  const liveMap=(c,seen)=>({id:String(c.id),uid:c.uid,who:c.who,lang:c.lang,status:c.status,staff:c.staff||'',at:c.at,upd:c.upd,hist:c.hist||[],
    msgs:c.msgs.map(m=>m.t!=null?{by:m.by,t:m.t,at:m.at}:{by:m.by,at:m.at}),seen});
  function livePut(c){const old=st.live.find(x=>x.id===String(c.id)),m=liveMap(c,old?old.seen:0);
    if(old){Object.assign(old,m);return old}st.live.push(m);return m}
  function markSeen(c){const s=ss.get('hd-seen')||{};s[c.id]=c.seen;ss.set('hd-seen',s)}
  /* a ticket from the server; the student gets the bell notification for a staff reply or a new status */
  function tkPut(t){const i=st.tickets.findIndex(x=>x.n===t.n),old=i>=0?st.tickets[i]:null;
    if(old)st.tickets[i]=t;else st.tickets.unshift(t);
    if(old&&U&&U.role==='student'&&t.uid===U.login){const k=(t.replies||[]).length,has=f=>st.notes.some(x=>x.uid===t.uid&&x.n===t.n&&f(x));
      if(k>(old.replies||[]).length){if(!has(x=>x.type==='reply'&&x.k===k))note(t.uid,'reply',{n:t.n,k})}
      else if(old.status!==t.status&&!has(x=>x.type==='status'&&x.s===t.status&&Date.now()-x.at<6e4))note(t.uid,'status',{n:t.n,s:t.status})}
    return t}

  /* ---------- WebSocket /ws/chat: live chat messages and ticket changes in real time ---------- */
  function wsOpen(){const t=tok();if(!attached||!t||ws)return;
    try{ws=new WebSocket(WSB+'/ws/chat?token='+encodeURIComponent(t.t))}catch(_){ws=null;return wsLater()}
    ws.onopen=()=>{const again=wsTry>0;wsTry=0;clearInterval(pingT);pingT=setInterval(()=>wsSend({type:'ping'}),25000);
      const q=outbox;outbox=[];q.forEach(wsSend);if(again)refresh()};
    ws.onmessage=e=>{let m;try{m=JSON.parse(e.data)}catch(_){return}
      if(m.type==='session'&&m.session){livePut(m.session);if(U&&U.role!=='staff')liveSync();save();sync()}
      else if(m.type==='ticket'&&m.ticket){tkPut(m.ticket);save();sync()}};
    ws.onclose=e=>{ws=null;clearInterval(pingT);if(e.code===4401)return expired();wsLater()};
    ws.onerror=()=>{}}
  function wsLater(){if(!attached)return;clearTimeout(wsT);wsT=setTimeout(wsOpen,Math.min(30000,2000*2**wsTry++))}
  function wsClose(){clearTimeout(wsT);clearInterval(pingT);wsTry=0;if(ws){ws.onclose=null;try{ws.close()}catch(_){}ws=null}}
  /* chat actions wait in the outbox while the socket reconnects */
  function wsSend(o){if(ws&&ws.readyState===1){ws.send(JSON.stringify(o));return true}
    if(!attached)return false;if(o.type!=='ping')outbox.push(o);return true}

  /* an event from the server: staff keep the list for Analytics; for others it is not kept in the browser */
  function evPut(e){if(e&&U&&U.role==='staff'){const i=st.events.findIndex(x=>x.id===e.id);if(i>=0)st.events[i]=e;else st.events.push(e);save()}return e}
  /* a log entry or rating; without an answer the server is treated as gone and the entry is kept in this browser instead */
  function evAdd(local,body){return req('POST','/api/events',body).then(evPut).catch(e=>{
    if(e&&e.net){fail();if(local){st.events.push(Object.assign({uid:U&&U.role!=='guest'?U.login:null},local));save()}}return null})}
  /* conversations: rows are sent in order (one queue); the first row of a new conversation creates it */
  let convQ=Promise.resolve(),summ=null,summAt=0;
  function convAdd(cid,isNew,m){convQ=convQ.then(()=>req('POST',isNew?'/api/convs':'/api/convs/'+encodeURIComponent(cid)+'/messages',isNew?{cid,msgs:[m]}:{msgs:[m]}))
    .catch(e=>{if(e&&e.net)fail()});return convQ}
  /* the numbers of "My data", read again at most every 5 s while the page shows them */
  function summary(){if(Date.now()-summAt>5000){summAt=Date.now();req('GET','/api/me/summary').then(s=>{const ch=JSON.stringify(s)!==JSON.stringify(summ);summ=s;if(ch&&attached)sync()}).catch(()=>{})}
    return summ}
  /* a knowledge base entry from the server replaces the local one (or is added) */
  function kbPut(e){const i=st.kb.findIndex(x=>x.id===e.id);if(i>=0)st.kb[i]=e;else st.kb.push(e);save();return e}

  return{
    start,wanted:()=>!off(),on:()=>attached,state:()=>state,sub:()=>{const t=tok();return t?t.sub:null},
    login,guest,logout,account,attach,fail,markSeen,notice:banner,
    /* AI: only through the server, with a token */
    aiReady:()=>state==='online'&&!!tok(),url:p=>BASE+p,auth:()=>{const t=tok();return t?{Authorization:'Bearer '+t.t}:{}},
    createTicket:o=>req('POST','/api/tickets',o).then(t=>{tkPut(t);save();return t}),
    patchTicket:(n,o)=>req('PATCH','/api/tickets/'+n,o).then(t=>{tkPut(t);save();return t}),
    rateTicket:(n,o)=>req('POST','/api/tickets/'+n+'/rating',o).then(t=>{tkPut(t);save();return t}),
    /* knowledge base (staff): the server checks the three languages and the fields again and keeps every version */
    /* question log and feedback */
    evAdd,evEdit:(id,o)=>req('PATCH','/api/events/'+id,o).then(evPut).catch(()=>null),
    evReview:id=>req('POST','/api/events/'+id+'/review').then(evPut),
    /* conversation history and personal data */
    convAdd,summary,
    convDel:cid=>{convQ=convQ.then(()=>req('DELETE','/api/convs/'+encodeURIComponent(cid))).catch(e=>{if(e&&e.net)fail()});return convQ},
    deleteHistory:()=>{convQ=convQ.then(()=>req('DELETE','/api/me/history')).then(()=>{summ=Object.assign({},summ,{ratings:0,questions:0,convs:0,msgs:0});sync()}).catch(e=>{if(e&&e.net)fail();else HDAPI.notice('api.err')});return convQ},
    kbCreate:d=>req('POST','/api/kb',d).then(kbPut),
    /* staff: reset the server's demo data, then read everything again */
    resetDemo:()=>req('POST','/api/admin/reset-demo',{confirm:'RESET'}).then(r=>{if(attached)refresh();return r}),
    kbEdit:(id,d)=>req('PUT','/api/kb/'+encodeURIComponent(id),d).then(kbPut),
    kbAct:(id,act)=>req('POST','/api/kb/'+encodeURIComponent(id)+'/'+act).then(kbPut),
    liveStart:(lang,hist)=>req('POST','/api/chat/sessions',{lang,hist:hist.slice(-16).map(h=>({me:!!h.me,t:String(h.t).slice(0,400)}))}).then(c=>{const x=livePut(c);save();return x}),
    wsSend
  }})();
