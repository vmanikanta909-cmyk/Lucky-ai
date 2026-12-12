const $=id=>document.getElementById(id);
async function api(path,opts={}){const headers={'Content-Type':'application/json',...(opts.headers||{})};const r=await fetch('/api'+path,{...opts,headers});if(!r.ok){let msg;try{const j=await r.json();msg=j.detail||j.message||JSON.stringify(j)}catch{msg=await r.text()}throw new Error(msg||('HTTP '+r.status))}return r.json()}
function ownerHeaders(){const token=$('ownerTokenInput')?.value.trim()||'';return token?{'X-Admin-Token':token}:{} }
function addMsg(role,text){const el=document.createElement('div');el.className='msg '+role;const label=document.createElement('label');label.textContent=role==='user'?'YOU':'Lucky AI • AI';const p=document.createElement('p');p.textContent=text;el.append(label,p);$('chat').append(el);$('chat').scrollTop=$('chat').scrollHeight}
async function send(text){text=(text||$('prompt').value).trim();if(!text)return;$('prompt').value='';addMsg('user',text);$('send').disabled=true;try{const r=await api('/chat',{method:'POST',body:JSON.stringify({message:text})});addMsg('bot',r.answer);if(r.mode==='local-fallback')$('aiStatus').textContent='API key required';speak(r.answer)}catch(e){addMsg('bot','Connection error: '+e.message)}finally{$('send').disabled=false}}
function quick(t){send(t)}$('send').onclick=()=>send();$('prompt').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}});
function speak(text){if(!('speechSynthesis'in window))return;const u=new SpeechSynthesisUtterance(text);u.lang=/[ಕ-೯]/.test(text)?'kn-IN':'en-US';speechSynthesis.speak(u)}
$('mic').onclick=()=>{const SR=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SR){addMsg('bot','Speech recognition is not supported in this browser. Try a supported browser or type your message.');return}const rec=new SR();rec.lang='kn-IN';rec.onresult=e=>send(e.results[0][0].transcript);rec.onerror=e=>addMsg('bot','Voice input error: '+e.error);rec.start()};
document.querySelectorAll('.nav').forEach(b=>b.onclick=()=>{document.querySelectorAll('.nav').forEach(x=>x.classList.remove('active'));b.classList.add('active');document.querySelectorAll('.panel').forEach(x=>x.classList.add('hidden'));$(b.dataset.panel).classList.remove('hidden');$('heading').textContent=b.dataset.panel==='assistant'?'Good evening, Operator.':b.textContent.trim()});
async function loadMemory(){const rows=await api('/memory');$('memoryList').innerHTML='';rows.forEach(x=>{const d=document.createElement('div');d.className='item';d.textContent=x.content;const b=document.createElement('button');b.textContent='Delete';b.onclick=async()=>{await api('/memory/'+x.id,{method:'DELETE'});loadMemory()};d.append(b);$('memoryList').append(d)})}
$('saveMemory').onclick=async()=>{const v=$('memoryInput').value.trim();if(v){await api('/memory',{method:'POST',body:JSON.stringify({content:v})});$('memoryInput').value='';loadMemory()}};
async function loadTasks(){const rows=await api('/tasks');$('taskList').innerHTML='';rows.forEach(x=>{const d=document.createElement('div');d.className='item';const s=document.createElement('span');s.textContent=(x.done?'✓ ':'○ ')+x.title;const b=document.createElement('button');b.textContent=x.done?'Reopen':'Complete';b.onclick=async()=>{await api('/tasks/'+x.id,{method:'PATCH'});loadTasks()};d.append(s,b);$('taskList').append(d)})}
$('addTask').onclick=async()=>{const v=$('taskInput').value.trim();if(v){await api('/tasks',{method:'POST',body:JSON.stringify({title:v})});$('taskInput').value='';loadTasks()}};
(async()=>{try{const h=await api('/health');$('status').textContent=h.status.toUpperCase();$('healthText').textContent=h.ai_configured?'AI connected':'Local mode • API key needed';$('aiStatus').textContent=h.ai_configured?'Live AI configured':'API key required'}catch{$('status').textContent='OFFLINE';$('healthText').textContent='Backend unavailable'}loadMemory();loadTasks();const history=await api('/history');if(history.length){$('chat').innerHTML='';history.forEach(x=>addMsg(x.role==='user'?'user':'bot',x.content))}})();
$('runBot').onclick=async()=>{const request=$('botRequest').value.trim();if(!request)return;$('runBot').disabled=true;$('botOutput').textContent='AI analysis is being prepared…';try{const r=await api('/bots/plan',{method:'POST',body:JSON.stringify({request,platform:$('botPlatform').value,bot:$('botRole').value})});$('botOutput').textContent=r.answer+'\n\nStatus: '+r.mode+' | Published: No | Owner approval required: Yes';const hist=await api('/bots/history');$('botHistory').innerHTML='<h3>Recent Bot Reports</h3>';hist.forEach(x=>{const d=document.createElement('div');d.className='item';d.textContent=x.created+' · '+x.input;$('botHistory').append(d)})}catch(e){$('botOutput').textContent='Error: '+e.message}finally{$('runBot').disabled=false}};
async function loadBots(){try{const rows=await api('/bots');$('botHistory').innerHTML='<h3>Available Bot Modules</h3>';rows.forEach(x=>{const d=document.createElement('div');d.className='item';d.textContent=x.name+' — '+x.needs;$('botHistory').append(d)})}catch(e){$('botHistory').textContent='Bot catalog unavailable: '+e.message}}
loadBots();

async function loadFutureCapabilities(){try{const r=await api('/future/capabilities');$('futureCapabilities').innerHTML='';r.capabilities.forEach(c=>{const d=document.createElement('div');d.className='item';const b=document.createElement('b');b.textContent=c.name;const p=document.createElement('p');p.textContent=c.description;d.append(b,document.createTextNode(' — '+c.status),p);$('futureCapabilities').append(d)})}catch(e){$('futureCapabilities').textContent='Capability status unavailable: '+e.message}}
loadFutureCapabilities();

if($('backupNow')) $('backupNow').onclick=async()=>{try{const r=await api('/backup',{method:'POST'});$('backupStatus').innerHTML='Backup saved: ';const a=document.createElement('a');a.href=r.download_url;a.textContent=r.file;a.download=r.file;$('backupStatus').append(a)}catch(e){$('backupStatus').textContent='Backup failed: '+e.message}};
// Optional external integrations (OAuth is user-authorized; credentials stay on server).
if($('connectYouTube'))$('connectYouTube').onclick=async()=>{try{const r=await api('/youtube/auth-url');location.href=r.url}catch(e){$('ytStatus').textContent=e.message}};
if($('refreshYT'))$('refreshYT').onclick=async()=>{try{const r=await api('/youtube/status');$('ytStatus').textContent=r.authorized?'Connected ✓':'Not authorized / OAuth setup needed';if(r.authorized){const a=await api('/youtube/analytics?days=28');$('ytAnalytics').textContent='Analytics report received: '+JSON.stringify(a).slice(0,1500)}}catch(e){$('ytStatus').textContent=e.message}};
if($('trendSearch'))$('trendSearch').onclick=async()=>{try{$('trendOutput').textContent='Fetching trend feed…';const q=encodeURIComponent($('trendQuery').value),g=encodeURIComponent($('trendRegion').value);const r=await api('/trends?query='+q+'&region='+g);$('trendOutput').textContent=JSON.stringify(r,null,2)}catch(e){$('trendOutput').textContent=e.message}};
if($('renderVideo'))$('renderVideo').onclick=async()=>{try{$('videoOutput').textContent='Rendering draft…';const r=await api('/video/render',{method:'POST',body:JSON.stringify({title:$('videoTitle').value,script:$('videoScript').value,output_name:'luckyai-draft.mp4'})});$('videoOutput').innerHTML='';const a=document.createElement('a');a.href=r.download_url;a.textContent='Download '+r.file;$('videoOutput').append(a)}catch(e){$('videoOutput').textContent=e.message}};
if($('scheduleUpload'))$('scheduleUpload').onclick=async()=>{try{const r=await api('/youtube/schedule',{method:'POST',body:JSON.stringify({title:$('scheduleTitle').value,description:$('scheduleDesc').value,video_path:$('schedulePath').value,publish_at:$('scheduleTime').value})});$('scheduleOutput').textContent=JSON.stringify(r,null,2)}catch(e){$('scheduleOutput').textContent=e.message}};
if($('loadSchedules'))$('loadSchedules').onclick=async()=>{try{$('scheduleOutput').textContent=JSON.stringify(await api('/youtube/schedules'),null,2)}catch(e){$('scheduleOutput').textContent=e.message}};

// Integration setup UI: secrets are posted only to the Lucky AI backend.
async function showIntegrationStatus(){try{const r=await api('/integrations/status');$('integrationStatus').textContent='Gemini API: '+(r.gemini?'Configured ✓':'Missing')+'\nGoogle OAuth client: '+(r.google_oauth?'Configured ✓':'Missing')+'\nYouTube account: '+(r.youtube_authorized?'Connected ✓':'Not authorized')+'\nFFmpeg: '+(r.ffmpeg?'Installed ✓':'Not installed')+'\nAnalytics: '+r.analytics+'\nVideo: '+r.video_renderer}catch(e){$('integrationStatus').textContent='Status error: '+e.message}}
if($('saveIntegrationConfig'))$('saveIntegrationConfig').onclick=async()=>{try{$('integrationStatus').textContent='Saving secure settings…';let oauth='';const f=$('googleOAuthFile').files[0];if(f){if(f.size>1000000)throw new Error('OAuth JSON file must be under 1 MB');oauth=await f.text();JSON.parse(oauth)}const r=await api('/integrations/configure',{method:'POST',headers:ownerHeaders(),body:JSON.stringify({gemini_api_key:$('geminiKeyInput').value,google_oauth_json:oauth,youtube_redirect_uri:$('youtubeRedirectInput').value})});$('geminiKeyInput').value='';$('googleOAuthFile').value='';$('integrationStatus').textContent=r.message+'\nSaved fields: '+r.updated.join(', ')+'\nRestart required: '+r.restart_required;await showIntegrationStatus()}catch(e){$('integrationStatus').textContent='Setup error: '+e.message}};
if($('integrationStatusRefresh'))$('integrationStatusRefresh').onclick=showIntegrationStatus;
showIntegrationStatus();

// Gemini-assisted, approval-gated self repair
let pendingRepairId='';
$('repairAnalyze').onclick=async()=>{
 const errorLog=$('repairErrorLog').value.trim();
 if(!errorLog){$('repairStatus').textContent='Paste an error log first.';return}
 $('repairAnalyze').disabled=true;$('repairProposal').textContent='Gemini is analyzing the error and preparing a candidate diff…';
 $('repairApproval').classList.add('hidden');pendingRepairId='';
 try{
  const r=await api('/repair/propose',{method:'POST',headers:ownerHeaders(),body:JSON.stringify({error_log:errorLog})});
  $('repairProposal').textContent='Status: '+r.status+'\\nSummary: '+(r.summary||'')+'\\nCause: '+(r.cause||'')+'\\nSteps: '+JSON.stringify(r.steps||[])+'\\nFile: '+(r.file||'')+'\\n\\nDiff / details:\\n'+(r.diff||r.note||'No patch returned.');
  if(r.status==='patch-ready'&&r.repair_id){pendingRepairId=r.repair_id;$('repairApproval').classList.remove('hidden')}
  $('repairStatus').textContent=r.note||'Please review the proposal carefully.';
 }catch(e){$('repairProposal').textContent='Repair analysis failed: '+e.message}
 finally{$('repairAnalyze').disabled=false}
};
$('repairApply').onclick=async()=>{
 if(!pendingRepairId||!$('repairApprove').checked){$('repairStatus').textContent='Review the patch and tick the approval checkbox first.';return}
 $('repairApply').disabled=true;
 try{const r=await api('/repair/apply',{method:'POST',headers:ownerHeaders(),body:JSON.stringify({repair_id:pendingRepairId,owner_approved:true})});
 $('repairStatus').textContent='Repair applied to '+r.file+'\\nBackup: '+r.backup+'\\nSyntax check: '+r.syntax_check+'\\n'+r.note;
 pendingRepairId='';$('repairApproval').classList.add('hidden');
 }catch(e){$('repairStatus').textContent='Could not apply repair: '+e.message}
 finally{$('repairApply').disabled=false}
};

async function loadRepairEngineStatus(){if(!$('repairEngineStatus'))return;try{const r=await api('/repair/status');$('repairEngineStatus').textContent='Self-Repair: '+(r.enabled?'READY':'NOT READY')+'\nModel: '+r.gemini_model+'\nOwner token: '+(r.owner_token_configured?'Configured':'Missing')+'\nMode: '+r.mode+'\nFiles allowed: '+r.allowlisted_files.join(', ')+'\nAutomatic shell/deploy: No';}catch(e){$('repairEngineStatus').textContent='Self-Repair status unavailable: '+e.message}}
loadRepairEngineStatus();
