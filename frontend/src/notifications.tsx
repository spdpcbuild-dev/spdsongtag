import React,{useEffect,useState} from 'react';
import {Bell,Check,CheckCheck,Info,AlertCircle,AlertTriangle,Settings,RefreshCw} from 'lucide-react';
import {Api,Row,Pager,Toggle,formatTime,usePageSize,tr,errorText} from './ui';
import './notifications.css';

const changedEvent='spd-notifications-changed';
const categories=['scan','match','artwork','tags','organizer','automation','errors','review','provider','other'] as const;
const EN:Record<string,string>={scan:'Scanning',match:'Matching',artwork:'Artwork',tags:'Tags',organizer:'Organization',
 automation:'Automation',errors:'Errors',review:'Needs review',provider:'External provider',other:'Other jobs',
 auto_cover:'Artwork search',apply:'Tag writes',undo:'Undo tags',organize:'Rename',organize_undo:'Undo renames',
 started:'Started',completed:'Completed',completed_with_errors:'Completed with errors',completed_with_skips:'Completed with skips',failed:'Failed',cancelled:'Cancelled',
 provider_issue:'Provider issue',artwork_lookup:'Artwork lookup',info:'Information',warning:'Warning',error:'Error'};
const PL:Record<string,string>={scan:'Skanowanie',match:'Dopasowywanie',artwork:'Okładki',tags:'Tagi',organizer:'Organizacja',
 automation:'Automatyzacja',errors:'Błędy',review:'Do weryfikacji',provider:'Usługa zewnętrzna',other:'Inne zadania',
 auto_cover:'Wyszukiwanie okładek',apply:'Zapis tagów',undo:'Cofnięcie tagów',organize:'Zmiana nazw',organize_undo:'Cofnięcie nazw',
 started:'Rozpoczęto',completed:'Zakończono',completed_with_errors:'Zakończono z błędami',completed_with_skips:'Zakończono z pominięciami',failed:'Błąd',cancelled:'Anulowano',
 provider_issue:'Problem z usługą zewnętrzną',artwork_lookup:'Wyszukiwanie okładek',info:'Informacja',warning:'Ostrzeżenie',error:'Błąd'};
const names=(lang:string,key:string)=>(lang==='pl'?PL:EN)[key]||key;
const providerNames:Record<string,string>={musicbrainz:'MusicBrainz',acoustid:'AcoustID',caa:'Cover Art Archive',fanart:'Fanart.tv',commons:'Wikimedia Commons'};
const changed=()=>window.dispatchEvent(new Event(changedEvent));

export function useNotificationUnread(api:Api,enabled:boolean):number {
 const [unread,setUnread]=useState(0);
 useEffect(()=>{
  let alive=true,busy=false;
  if(!enabled){setUnread(0);return}
  const load=()=>{if(busy)return;busy=true;api('/notifications/count').then(r=>{if(alive)setUnread(Number(r.unread)||0)}).catch(()=>{/* Optional indicator: the panel reports connection errors. */}).finally(()=>{busy=false})};
  load();const timer=window.setInterval(load,15000);window.addEventListener(changedEvent,load);
  return()=>{alive=false;window.clearInterval(timer);window.removeEventListener(changedEvent,load)};
 },[api,enabled]);
 return unread;
}

function LevelIcon({level}:{level:string}){
 const Icon=level==='error'?AlertCircle:level==='warning'?AlertTriangle:Info;
 return <Icon size={20} aria-hidden="true"/>;
}

function NotificationRow({item,lang,onRead,busy}:{item:Row,lang:string,onRead:()=>void,busy:boolean}){
 const l=(en:string,pl:string)=>tr(lang,pl,en),title=names(lang,item.action),kind=names(lang,item.kind),source=providerNames[item.source]||'';
 const ref=item.run_id?l('Cycle','Cykl')+' #'+item.run_id:item.job_id?l('Job','Zadanie')+' #'+item.job_id:'';
 const date=formatTime(item.updated||item.created,lang);
 return <li className={'notification-item notification-'+item.level+(item.read_at?'':' notification-unread')}>
  <div className="notification-icon"><LevelIcon level={item.level}/></div>
  <div className="notification-text">
   <div className="notification-title"><strong>{title} · {kind}</strong>{!item.read_at&&<span className="notification-dot" role="img" aria-label={l('Unread','Nieprzeczytane')}/>}</div>
   <p className="small muted">{[ref,source,names(lang,item.category)].filter(Boolean).join(' · ')}</p>
   <div className="notification-meta"><span className="notification-level">{names(lang,item.level)}</span>
    {(item.count>1||['errors','review','provider_issue','artwork_lookup'].includes(item.action))&&<span>{item.action==='errors'?l('Errors reported','Zgłoszone błędy'):item.action==='review'?l('Albums flagged','Albumy oznaczone'):l('Events','Zdarzenia')}: <b>{Number(item.count).toLocaleString(lang==='pl'?'pl-PL':'en-US')}</b></span>}
    <time dateTime={item.updated?new Date(Number(item.updated)*1000).toISOString():undefined}>{date}</time>
   </div>
  </div>
  {!item.read_at&&<button type="button" className="notification-read" onClick={onRead} disabled={busy}><Check size={16}/>{l('Mark read','Oznacz przeczytane')}</button>}
 </li>
}

export function NotificationsPanel({api,lang,onSettings}:{api:Api,lang:string,onSettings?:()=>void}){
 const l=(en:string,pl:string)=>tr(lang,pl,en);
 const [data,setData]=useState<Row|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[revision,setRevision]=useState(0);
 const [category,setCategory]=useState(''),[level,setLevel]=useState(''),[state,setState]=useState(''),[page,setPage]=useState(1),[size,setSize]=usePageSize('notifications',25);
 useEffect(()=>{
  let alive=true,pending=false;
  const load=()=>{if(pending)return;pending=true;
   api('/notifications?'+new URLSearchParams({page:String(page),limit:String(size),category,level,state}))
    .then(r=>{if(alive){setError('');setData(r);if(page>1&&page>Math.max(1,Math.ceil(r.total/size)))setPage(Math.max(1,Math.ceil(r.total/size)))}})
    .catch(e=>{if(alive)setError(errorText(e,lang))}).finally(()=>{pending=false});
  };
  setData(null);load();const timer=window.setInterval(load,10000);
  return()=>{alive=false;window.clearInterval(timer)};
 },[api,lang,page,size,category,level,state,revision]);
 async function read(ids?:string[]){
  setBusy(true);setError('');try{
   await api('/notifications/read',ids?{ids}:{all:true});changed();setRevision(n=>n+1)
  }catch(e){setError(errorText(e,lang))}finally{setBusy(false)}
 }
 return <div className="notifications-view">
  <header className="notification-heading">
   <div><h1><Bell size={24}/>{l('Notifications','Powiadomienia')}</h1><p className="muted">{l('Job and automation events. External channels are optional.','Zdarzenia zadań i automatyzacji. Kanały zewnętrzne są opcjonalne.')}</p></div>
   <div className="notification-actions">{onSettings&&<button type="button" onClick={onSettings}><Settings size={17}/>{l('Notification settings','Ustawienia powiadomień')}</button>}<button type="button" aria-label={l('Refresh','Odśwież')} onClick={()=>setRevision(n=>n+1)}><RefreshCw size={17}/>{l('Refresh','Odśwież')}</button><button type="button" disabled={busy||!data?.unread} onClick={()=>read()}><CheckCheck size={18}/>{l('Mark all read','Oznacz wszystkie jako przeczytane')}</button></div>
  </header>
  <article className="panel notification-list-panel">
   <div className="notification-filter-heading"><strong>{l('History','Historia')}</strong><span className="tag good" aria-live="polite">{data?.unread??'—'} {l('unread','nieprzeczytane')}</span></div>
   <div className="notification-filters">
    <label>{l('Category','Kategoria')}<select value={category} onChange={e=>{setCategory(e.target.value);setPage(1)}} aria-label={l('Category','Kategoria')}><option value="">{l('All categories','Wszystkie kategorie')}</option>{categories.map(k=><option key={k} value={k}>{names(lang,k)}</option>)}</select></label>
    <label>{l('Importance','Ważność')}<select value={level} onChange={e=>{setLevel(e.target.value);setPage(1)}} aria-label={l('Importance','Ważność')}><option value="">{l('All levels','Wszystkie poziomy')}</option>{['info','warning','error'].map(k=><option key={k} value={k}>{names(lang,k)}</option>)}</select></label>
    <label>{l('Read state','Stan odczytu')}<select value={state} onChange={e=>{setState(e.target.value);setPage(1)}} aria-label={l('Read state','Stan odczytu')}><option value="">{l('All','Wszystkie')}</option><option value="unread">{l('Unread','Nieprzeczytane')}</option><option value="read">{l('Read','Przeczytane')}</option></select></label>
   </div>
   {error&&<p className="bad" role="alert">{error}</p>}
   {!data&&!error&&<p className="muted" role="status">{l('Loading…','Ładowanie…')}</p>}
   {data&&(!data.items?.length?<div className="notification-empty"><Bell size={26}/><p>{l('No notifications match these filters.','Brak powiadomień spełniających filtry.')}</p><small className="muted">{l('Enabled categories and thresholds are configured separately in Notification settings.','Aktywne kategorie i progi można skonfigurować osobno w Ustawieniach powiadomień.')}</small></div>:<ul className="notification-list">{data.items.map((item:Row)=><NotificationRow key={item.id} item={item} lang={lang} busy={busy} onRead={()=>read([item.id])}/>)}</ul>)}
   {data&&<Pager page={page} size={size} total={data.total||0} onPage={setPage} onSize={n=>{setSize(n);setPage(1)}} lang={lang} busy={busy}/>}
  </article>
 </div>;
}

export function NotificationSettings({api,lang,onBack}:{api:Api,lang:string,onBack?:()=>void}){
 const l=(en:string,pl:string)=>tr(lang,pl,en);
 const [settings,setSettings]=useState<Row|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[message,setMessage]=useState('');
 useEffect(()=>{let alive=true;api('/notifications/settings').then(r=>alive&&setSettings(r)).catch(e=>alive&&setError(errorText(e,lang)));return()=>{alive=false}},[api,lang]);
 async function save(){
  if(!settings)return;setBusy(true);setError('');setMessage('');
  try{setSettings(await api('/notifications/settings',settings));changed();setMessage(l('Settings saved.','Ustawienia zapisane.'))}catch(e){setError(errorText(e,lang))}finally{setBusy(false)}
 }
 return <div className="notifications-view">
  <header className="notification-heading"><div><h1><Settings size={24}/>{l('Notification settings','Ustawienia powiadomień')}</h1><p className="muted">{l('Choose which local notifications are displayed. History stays stored locally.','Wybierz, które powiadomienia lokalne mają być wyświetlane. Historia pozostaje zapisana lokalnie.')}</p></div>{onBack&&<button type="button" onClick={onBack}><Bell size={17}/>{l('Notifications','Powiadomienia')}</button>}</header>
  <article className="panel notification-settings-panel">
   <h2>{l('Categories','Kategorie')}</h2>
   {error&&<p className="bad" role="alert">{error}</p>}
   {!settings&&!error&&<p className="muted">{l('Loading…','Ładowanie…')}</p>}
   {settings&&<>
    {categories.map(k=><Toggle key={k} label={names(lang,k)} checked={!!settings.categories[k]} disabled={busy} onChange={v=>setSettings(s=>s?{...s,categories:{...s.categories,[k]:v}}:s)}/>)}
    <div className="notification-setting-grid">
     <label>{l('Minimum importance','Minimalna ważność')}<select value={settings.minimum_level} disabled={busy} onChange={e=>setSettings(s=>s?{...s,minimum_level:e.target.value}:s)}>{['info','warning','error'].map(k=><option key={k} value={k}>{names(lang,k)}</option>)}</select></label>
     <label>{l('Minimum errors per group','Minimalna liczba błędów w grupie')}<input type="number" min={1} max={10000} step={1} value={settings.minimum_errors} disabled={busy} onChange={e=>setSettings(s=>s?{...s,minimum_errors:Number(e.target.value)}:s)}/></label>
    </div>
    <p className="notice">{l('Repeated errors are grouped by job or cycle. Changing these filters does not delete history. Read notifications stay read even if the group count grows.','Powtarzające się błędy są grupowane według zadania lub cyklu. Zmiana filtrów nie usuwa historii. Przeczytana grupa pozostaje przeczytana, nawet gdy jej licznik wzrośnie.')}</p>
    <div className="notification-actions"><button type="button" className="primary" disabled={busy||!Number.isInteger(settings.minimum_errors)||settings.minimum_errors<1||settings.minimum_errors>10000} onClick={save}><Check size={18}/>{l('Save settings','Zapisz ustawienia')}</button>{message&&<span role="status" className="good">{message}</span>}</div>
   </>}
  </article>
  <DeliverySettings api={api} lang={lang}/>
 </div>;
}

const deliveryChannels=['discord','telegram','ntfy'] as const;
const channelTitles={discord:'Discord',telegram:'Telegram',ntfy:'ntfy'};
const channelFields={discord:['webhook'],telegram:['bot_token','chat_id'],ntfy:['url','token']};
const fieldTitles:Record<string,[string,string]>={webhook:['Webhook URL','Adres webhooka'],bot_token:['Bot token','Token bota'],chat_id:['Chat ID','Identyfikator czatu'],url:['Topic URL (HTTP or HTTPS)','Adres tematu (HTTP lub HTTPS)'],token:['Access token (optional)','Token dostępu (opcjonalny)']};

function DeliverySettings({api,lang}:{api:Api,lang:string}){
 const l=(en:string,pl:string)=>tr(lang,pl,en);
 const [data,setData]=useState<Row|null>(null),[draft,setDraft]=useState<Record<string,Record<string,string>>>({}),[clear,setClear]=useState<Record<string,string[]>>({}),[busy,setBusy]=useState(''),[status,setStatus]=useState<Record<string,string>>({});
 useEffect(()=>{let active=true;api('/notifications/channels').then(r=>active&&setData(r)).catch(()=>active&&setStatus({load:l('Could not load delivery settings.','Nie udało się odczytać ustawień kanałów.')}));return()=>{active=false}},[api]);
 const edit=(ch:string,patch:Row)=>setData(old=>old?{...old,[ch]:{...old[ch],...patch}}:old);
 async function send(ch:string,test=false){
  if(!data)return;
  setBusy(ch);setStatus(s=>({...s,[ch]:''}));
  try{
   if(test){
    const r=await api('/notifications/channels/'+ch+'/test',{});
    setStatus(s=>({...s,[ch]:r.status==='success'?l('Test sent.','Wysłano test.'):r.status==='not_configured'?l('Save the credentials first.','Najpierw zapisz dane dostępowe.'):r.status==='rate_limited'?l('Wait 30 seconds before testing again.','Poczekaj 30 sekund przed kolejnym testem.'):l('Test failed. Check credentials and connection.','Test nieudany. Sprawdź dane dostępowe i połączenie.')}));
   }else{
    const c=data[ch];
    const r=await api('/notifications/channels/'+ch,{enabled:!!c.enabled,categories:c.categories,minimum_level:c.minimum_level,minimum_errors:c.minimum_errors,language:c.language,credentials:draft[ch]||{},clear:clear[ch]||[]});
    edit(ch,r);setDraft(d=>({...d,[ch]:{}}));setClear(d=>({...d,[ch]:[]}));setStatus(s=>({...s,[ch]:l('Channel saved.','Kanał zapisany.')}));
   }
  }catch{setStatus(s=>({...s,[ch]:l('Could not save or test channel. Check settings.','Nie udało się zapisać lub przetestować kanału. Sprawdź ustawienia.')}))}
  finally{setBusy('')}
 }
 return <article className="panel notification-settings-panel delivery-settings"><h2>{l('External notification channels','Zewnętrzne kanały powiadomień')}</h2>
  <p className="notice">{l('Disabled by default. Only grouped events are sent; no file paths, tag data or credentials. Existing history is not replayed after enabling or changing a channel. Save before testing.','Domyślnie wyłączone. Wysyłane są tylko grupy zdarzeń, bez ścieżek plików, tagów ani danych dostępowych. Historia nie jest ponownie wysyłana po włączeniu lub zmianie kanału. Zapisz przed testem.')}</p>
  {status.load&&<p role="alert">{status.load}</p>}
  {data&&deliveryChannels.map(ch=>{
   const c=data[ch];const fields=channelFields[ch],disabled=!!busy;
   return <section className="delivery-channel" key={ch}><h3>{channelTitles[ch]}</h3>
    <Toggle checked={!!c.enabled} disabled={disabled} onChange={v=>edit(ch,{enabled:v})} label={l('Enable '+channelTitles[ch],'Włącz '+channelTitles[ch])}/>
    <div className="notification-setting-grid">{fields.map(field=>{
     const cleared=(clear[ch]||[]).includes(field),configured=c.configured[field]&&!cleared;
     return <div key={field} className="delivery-field"><label>{l(...fieldTitles[field])}<input type="password" autoComplete="new-password" value={draft[ch]?.[field]||''} disabled={disabled||cleared} placeholder={configured?l('Saved (unchanged if empty)','Zapisano (puste = bez zmian)'):''} onChange={e=>setDraft(d=>({...d,[ch]:{...d[ch],[field]:e.target.value}}))}/></label>
      {c.configured[field]&&<button type="button" disabled={disabled} onClick={()=>{setClear(v=>({...v,[ch]:cleared?(v[ch]||[]).filter(f=>f!==field):[...(v[ch]||[]),field]}));setDraft(v=>({...v,[ch]:{...v[ch],[field]:''}}))}}>{cleared?l('Keep saved value','Zachowaj zapisaną wartość'):l('Clear saved value','Usuń zapisaną wartość')}</button>}</div>
    })}
    <label>{l('Message language','Język wiadomości')}<select value={c.language} disabled={disabled} onChange={e=>edit(ch,{language:e.target.value})}><option value="en">English</option><option value="pl">Polski</option></select></label>
    <label>{l('Minimum importance','Minimalna ważność')}<select value={c.minimum_level} disabled={disabled} onChange={e=>edit(ch,{minimum_level:e.target.value})}>{['info','warning','error'].map(k=><option key={k} value={k}>{names(lang,k)}</option>)}</select></label>
    <label>{l('Minimum errors per group','Minimalna liczba błędów w grupie')}<input type="number" min={1} max={10000} value={c.minimum_errors} disabled={disabled} onChange={e=>edit(ch,{minimum_errors:Number(e.target.value)})}/></label></div>
    {ch==='ntfy'&&<p className="muted small">{l('Use HTTPS for authenticated topics. Plain HTTP is supported only without an access token.','Używaj HTTPS dla tematów wymagających uwierzytelnienia. HTTP jest obsługiwane wyłącznie bez tokena dostępu.')}</p>}
    <details><summary>{l('Categories sent by '+channelTitles[ch],'Kategorie wysyłane przez '+channelTitles[ch])}</summary>{categories.map(k=><Toggle key={k} label={names(lang,k)} checked={!!c.categories[k]} disabled={disabled} onChange={v=>edit(ch,{categories:{...c.categories,[k]:v}})}/>)}</details>
    <div className="notification-actions"><button type="button" className="primary" disabled={disabled||!Number.isInteger(c.minimum_errors)||c.minimum_errors<1||c.minimum_errors>10000} onClick={()=>send(ch)}>{l('Save '+channelTitles[ch],'Zapisz '+channelTitles[ch])}</button><button type="button" disabled={disabled} onClick={()=>send(ch,true)}>{l('Test '+channelTitles[ch],'Testuj '+channelTitles[ch])}</button>{status[ch]&&<span role="status">{status[ch]}</span>}</div>
   </section>
  })}
 </article>
}
