import React,{useEffect,useState} from 'react';
import {Pause,Play,Zap,ChevronRight,RefreshCw,Save,ShieldCheck,FolderOpen} from 'lucide-react';
import {Api,Row,Toggle,FolderChooser,Pager,SortHead,useTableSort,usePageSize,tr,formatTime,errorText,eventState,eventAction,JobTarget} from './ui';
import {planError,validExcluded} from './organizerPanel';

const fields=['title','artist','album','albumartist','date','genre','track','tracktotal','disc','disctotal','composer','originaldate','release_id','release_group_id','recording_id','track_id','artist_id','albumartist_id','barcode','catalog'];
const fieldPL:Row={title:'Tytuł',artist:'Wykonawca',album:'Album',albumartist:'Wykonawca albumu',date:'Data',genre:'Gatunek',track:'Numer ścieżki',tracktotal:'Liczba ścieżek',disc:'Płyta',disctotal:'Liczba płyt',composer:'Kompozytor',originaldate:'Data oryginalnego wydania',release_id:'MBID wydania',release_group_id:'MBID grupy',recording_id:'MBID nagrania',track_id:'MBID ścieżki',artist_id:'MBID wykonawcy',albumartist_id:'MBID wykonawcy albumu',barcode:'Kod kreskowy',catalog:'Numer katalogowy',folder:'Folder',file:'Plik'};
const states:Record<string,[string,string]>={pausing:['Wstrzymywanie…','Pausing…'],paused:['Wstrzymano','Paused'],idle:['Oczekiwanie','Idle'],waiting_provider:['Oczekiwanie na dostawcę','Waiting for provider'],running:['W toku','Running'],disabled:['Wyłączona','Disabled'],waiting_jobs:['Oczekiwanie na inne zadania','Waiting for other jobs'],renamed:['Zmieniono nazwy','Renamed'],planned:['Do zmiany','To be renamed'],unchanged:['Bez zmian','Unchanged'],completed:['Zakończono','Completed'],failed:['Błąd','Failed'],cancelling:['Anulowanie…','Cancelling…'],completed_with_skips:['Zakończono z pominięciami','Completed with skips'],cancelled:['Anulowano','Cancelled'],applied:['Zapisano','Applied'],undone:['Cofnięto','Undone'],skipped:['Pominięto','Skipped'],completed_with_errors:['Zakończono z błędami','Completed with errors']};
const title=(state:string,lang:string)=>states[state]?.[lang==='pl'?0:1]||eventState(state,lang);
const stateTone=(state:string)=>['idle','running','completed','applied','renamed'].includes(state)?'good':['paused','disabled','skipped','undone','unchanged'].includes(state)?'muted':'warn';
function useAutomation(api:Api,lang:string,poll=true,base='/automation'){
 const [status,setStatus]=useState<Row|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const load=()=>api(base).then(s=>{setStatus(s);setError('');return s}).catch(e=>{setError(errorText(e,lang));return null});
 useEffect(()=>{let alive=true,pending=false;const get=async()=>{if(pending)return;pending=true;try{const s=await api(base);if(alive){setStatus(s);setError('')}}catch(e){if(alive)setError(errorText(e,lang))}finally{pending=false}};get();const timer=poll?setInterval(get,3500):undefined;return()=>{alive=false;if(timer)clearInterval(timer)}},[lang,poll,base]);
 const action=async(name:string)=>{setBusy(true);setError('');try{await api(base+'/'+name,{});await load();return true}catch(e){setError(errorText(e,lang));return false}finally{setBusy(false)}};
 return {status,setStatus,error,setError,busy,action,load}
}
function AutomationState({status,lang}:{status:Row|null,lang:string}){return <span className={'tag '+stateTone(status?.state)}><i className="dot"/>{status?title(status.state,lang):tr(lang,'Ładowanie…','Loading…')}</span>}

export function AutomationHero({api,lang,onOpen}:{api:Api,lang:string,onOpen:()=>void}){
 const l=(a:string,b:string)=>tr(lang,a,b),{status,error,busy,action}=useAutomation(api,lang);
 const s=status?.settings||{},canRun=!!status&&Array.isArray(s.scopes)&&s.scopes.length>0;
 return <article className="panel autopilot" tabIndex={0} aria-label={l('Tryb autonomiczny','Autonomous mode')}>
  <div className="panelhead"><h2 className="job-heading"><Zap size={24}/>{l('Tryb autonomiczny','Autonomous mode')}</h2><AutomationState status={status} lang={lang}/></div>
  <div className="flex between wrap"><div><strong>{l('Rozpoznawanie i zapis','Identify and write')}</strong><p className="small muted">{s.apply_tags||s.apply_covers?l('Automatyczny zapis w zatwierdzonym zakresie.','Automatic writes within the approved scope.'):l('Podgląd i propozycje, bez automatycznych zapisów.','Preview and suggestions, no automatic writes.')}</p></div><button type="button" className="primary" aria-label={status?.paused?l('Wznów automatyzację','Resume automation'):l('Wstrzymaj automatyzację','Pause automation')} disabled={busy||!status||(status.paused&&!canRun)} onClick={()=>action(status?.paused?'play':'pause')}>{status?.paused?<Play size={18}/>:<Pause size={18}/>} {status?.paused?l('Wznów','Play'):l('Wstrzymaj','Pause')}</button></div>
  <div className="thresholds"><div className="cut"><small>{l('Próg tagów','Tag threshold')}</small><strong>{s.tag_threshold!=null?'≥'+s.tag_threshold+'%':'—'}</strong></div><div className="cut"><small>{l('Próg okładek','Artwork threshold')}</small><strong>{s.cover_threshold!=null?'≥'+s.cover_threshold+'%':'—'}</strong></div><div className="cut"><small>{l('Ostatni cykl','Last cycle')}</small><p>{formatTime(status?.last_run?.ended||status?.last_run?.started,lang)}</p></div></div>
  {error&&<p role="alert" className="small bad">{error}</p>}
  {status&&!canRun&&<p className="small muted">{l('Najpierw skonfiguruj zakres biblioteki.','Configure library scope first.')}</p>}
  <div className="flex between wrap"><span className="small muted"><ShieldCheck size={16}/> {l('Raport i cofanie zmian','Report and Undo')}</span><button className="subtle" onClick={onOpen}>{l('Ustawienia automatyzacji','Automation settings')}<ChevronRight size={17}/></button></div>
 </article>
}
function Rate({lang,label,value,onChange,min=0}:{lang:string,label:string,value:number,onChange:(n:number)=>void,min?:number}){
 return <div className="rate-control"><label className="flex between"><strong>{label}</strong><b className="good">{value}%</b></label><div className="flex"><input type="range" min={min} max={100} value={value} aria-label={label} onChange={e=>onChange(+e.target.value)}/><input aria-label={label+' %'} type="number" min={min} max={100} value={value} onChange={e=>onChange(Math.max(0,Math.min(100,+e.target.value||0)))}/></div><div className="flex between small muted"><span>{min}%</span><span>100%</span></div></div>
}

export function AutomationReport({api,lang,run,organizer=false}:{api:Api,lang:string,run?:Row|null,organizer?:boolean}){
 const l=(a:string,b:string)=>tr(lang,a,b),base=organizer?'/organizer/automation':'/automation';
 const reasonText=(row:Row)=>organizer?planError({error:row.reason,error_detail:row.error_detail},lang):errorText(row.error||row.reason,lang);
 const [report,setReport]=useState<Row|null>(null),[page,setPage]=useState(1),[size,setSize]=usePageSize(organizer?'organizer-automation-report':'automation-report'),[error,setError]=useState(''),[category,setCategory]=useState('changed'),[loadedKey,setLoadedKey]=useState('');
 const [sort,direction,setTableSort]=useTableSort((organizer?'organizer-automation-report-':'automation-report-')+category,['created','path','state','details'],'created','desc');
 const categories=organizer?[['changed',l('Zmieniono nazwy','Renamed')],['planned',l('Do zmiany (podgląd)','To be renamed (preview)')],['unchanged',l('Bez zmian','Unchanged')],['skipped',l('Pominięto','Skipped')],['errors',l('Błędy','Errors')]]:[['matched',l('Dopasowano','Matched')],['review',l('Do weryfikacji','Review')],['cover_selected',l('Wybrano okładki','Artwork selected')],['changed',l('Zapisano','Written')],['skipped',l('Pominięto','Skipped')],['errors',l('Błędy','Errors')]];
 const key=[run?.id,category,page,size,sort,direction].join(':');
 const categoryLabel=categories.find(([name])=>name===category)?.[1];
 useEffect(()=>{setPage(1);setReport(null);setLoadedKey('')},[run?.id]);
 useEffect(()=>{
  if(!run?.id){setReport(null);return}
  let alive=true,pending=false;
  const load=async()=>{if(pending)return;pending=true;try{const x=await api(base+'/report?'+new URLSearchParams({run_id:String(run.id),category,page:String(page),limit:String(size),sort,direction}));if(alive){setReport(x);setLoadedKey(key);setError('')}}catch(e){if(alive)setError(errorText(e,lang))}finally{pending=false}};
  load();const timer=setInterval(load,5000);return()=>{alive=false;clearInterval(timer)}
 },[run?.id,run?.state,category,page,size,sort,direction,lang]);
 const changeSort=(value:string)=>{setTableSort(value,value===sort&&direction==='asc'?'desc':'asc');setPage(1)};
 const data=loadedKey===key?report:null;
 return <article className="panel sectiongap automation-report"><div className="panelhead"><h2>{l('Raport ostatniego cyklu','Last cycle report')}</h2>{run&&<span className={'tag '+stateTone(run.state)}>{title(run.state,lang)} · #{run.id}</span>}</div>
 {!run?<p className="small muted">{l('Nie wykonano jeszcze cyklu automatycznego.','No automatic cycle has run yet.')}</p>:<>
 <p className="small muted report-help">{l('Wybierz kafel, aby wyświetlić szczegóły tego cyklu.','Choose a tile to view details for this cycle.')}</p>
 <div className="summary-grid">{categories.map(([name,label])=><button type="button" className={'stat report-tile '+(name===category?'active':'')} key={name} onClick={()=>{setCategory(name);setPage(1)}} aria-pressed={name===category} aria-controls="automation-category-details"><strong className={name==='errors'?'bad':name==='matched'||name==='changed'||organizer&&name==='planned'?'good':''}>{report?.[name]??'—'}</strong><span className="report-tile-label"><small>{label}</small><ChevronRight size={17} aria-hidden="true"/></span></button>)}</div>
 <div id="automation-category-details" className="report-details sectiongap" aria-busy={!data&&!error}>
  <h3>{categoryLabel} · #{run.id}</h3>
  {error&&<p role="alert" className="bad">{error}</p>}
  {!data&&!error&&<p className="emptymsg" role="status">{l('Ładowanie szczegółów…','Loading details…')}</p>}
  {data&&<>{!data.items?.length?<p className="emptymsg">{l('Brak zdarzeń w tej kategorii.','No events in this category.')}</p>:<div className="tablewrap"><table className="responsive report-table"><thead><tr><SortHead label={l('Plik / album','File / album')} column="path" sort={sort} direction={direction} onSort={changeSort}/><SortHead label={l('Szczegóły','Details')} column="details" sort={sort} direction={direction} onSort={changeSort}/><SortHead label={l('Stan','State')} column="state" sort={sort} direction={direction} onSort={changeSort}/><SortHead label={l('Data','Date')} column="created" sort={sort} direction={direction} onSort={changeSort}/></tr></thead><tbody>{data.items.map((row:Row,i:number)=><tr key={row.id??i}>
   <td className="path mobile-main" data-label={l('Plik / album','File / album')}><strong>{row.title||row.album||row.path||'—'}</strong>{row.artist&&<div className="small muted">{row.artist}</div>}{row.path&&(row.title||row.album)&&<div className="small muted path">{row.path}</div>}</td>
   <td className="mobile-wide" data-label={l('Szczegóły','Details')}>{(row.changes||Object.entries(row.new||row.fields||{}).filter(([field])=>!field.startsWith('_')).map(([field,after])=>({field,before:row.old?.[field],after}))).map((d:Row,j:number)=><div className="report-diff" key={d.field||j}><b>{lang==='pl'?fieldPL[d.field]||d.field:d.field}</b><span className="muted">{String(d.before??'—')}</span><span className="good"> → {String(d.after??'—')}</span></div>)}
   {row.source&&<small className="muted">{row.source}{row.score!=null?' · '+row.score+'%':''}</small>}{!row.source&&row.score!=null&&<small className="muted">{row.score}%</small>}
   {row.job_id&&<div className="small muted">{l('Zadanie','Job')} #{row.job_id}</div>}{row.verified_write===true&&<div className="small good">{l('Zapis zweryfikowany','Write verified')}</div>}</td>
   <td className="mobile-wide" data-label={l('Stan','State')}><span className={'tag '+stateTone(row.state)}>{title(row.state,lang)}</span>{(row.reason||row.error)&&<p className="small warn report-reason">{reasonText(row)}{row.reason&&row.error&&row.reason!==row.error?' · '+errorText(row.reason,lang):''}</p>}</td>
   <td data-label={l('Data','Date')}>{formatTime(row.created,lang)}</td></tr>)}</tbody></table></div>}
  <Pager page={page} size={size} total={data.total||0} onPage={setPage} onSize={n=>{setSize(n);setPage(1)}} lang={lang}/></>}
 </div></>}
 </article>
}

// Both automations (recognition and renaming) use the same execution and schedule controls.
function ExecutionState({status,lang,busy,dirty,action}:{status:Row|null,lang:string,busy:boolean,dirty:boolean,action:(name:string)=>void}){
 const l=(a:string,b:string)=>tr(lang,a,b);
 return <>
   <h3 className="sectiongap">{l('Stan wykonywania','Execution state')}</h3><div className="source flex between"><span>{l('Następny cykl','Next cycle')}</span><span className="next-cycle">{status?.next_run&&status?.settings?.start_time?new Date(status.next_run*1000).toLocaleString(lang==='pl'?'pl-PL':'en-GB',{timeZone:status.schedule_timezone||'UTC',dateStyle:'short',timeStyle:'short'}):formatTime(status?.next_run,lang)}{status?.paused&&status?.next_run&&<small className="muted next-paused">{l('dopiero po wznowieniu','only after resuming')}</small>}</span></div><div className="source flex between"><span>{l('Ostatni cykl','Last cycle')}</span><span>{formatTime(status?.last_run?.started,lang)}</span></div>
   {status?.state==='waiting_provider'&&<p className="notice warn">{l('Dostawca ograniczył zapytania. Cykl wznowi się bez uruchamiania drugiego zadania.','Provider requests are limited. The cycle will resume without starting a second job.')}{(status.active_jobs||[]).find((j:Row)=>j.retry_at)?.retry_at&&' · '+formatTime((status.active_jobs||[]).find((j:Row)=>j.retry_at).retry_at,lang)}</p>}
   {(status?.active_jobs||[]).length>0&&<div className="notice small"><strong>{l("Bieżące zadania","Current jobs")}</strong>{status.active_jobs.slice(0,5).map((j:Row)=><div key={j.id} className="wrap-text">{eventAction(j.kind||j.type||'',lang)} · <JobTarget path={j.current_path||j.path} album={j.current_album||j.album||j.title} fallback={j.current}/>{j.retry_at&&<div>{j.retry_service||""} · {formatTime(j.retry_at,lang)}{j.retry_reason&&" · "+errorText(j.retry_reason,lang)}</div>}</div>)}</div>}
   <div className="flex wrap sectiongap"><button disabled={busy||(!status?.paused&&status?.state==='disabled')||(status?.paused&&!status?.settings?.scopes?.length)} onClick={()=>action(status?.paused?'play':'pause')}>{status?.paused?<Play size={18}/>:<Pause size={18}/>} {status?.paused?l('Wznów','Resume'):l('Wstrzymaj','Pause')}</button><button className="primary" disabled={busy||dirty||status?.paused||!status?.settings?.scopes?.length||status?.active_jobs?.length>0} onClick={()=>action('run')}><RefreshCw size={17}/>{l('Uruchom teraz','Run now')}</button></div>{(dirty||status?.paused||status?.active_jobs?.length>0||!status?.settings?.scopes?.length)&&<p className="small muted run-help">{dirty?l('Zapisz ustawienia przed uruchomieniem.','Save settings before running.'):status?.paused?l('Wznów automatyzację przed uruchomieniem.','Resume automation before running.'):status?.active_jobs?.length>0?l('Cykl już trwa — drugi cykl jest zablokowany.','A cycle is already running — a second cycle is blocked.'):l('Wybierz i zapisz zakres biblioteki.','Choose and save a library scope.')}</p>}
 </>
}
function ScheduleFields({status,lang,draft,patch,label,help}:{status:Row|null,lang:string,draft:Row,patch:(key:string,value:any)=>void,label:string,help:string}){
 const l=(a:string,b:string)=>tr(lang,a,b);
 return <>
   <Toggle label={label} checked={draft.enabled} onChange={v=>patch('enabled',v)} help={help}/>
   <div className="schedule-fields">
   <label className="stacked-label interval">{l('Interwał (godziny)','Interval (hours)')}<input type="number" min={1} max={720} step={1} value={draft.interval_hours} onChange={e=>patch('interval_hours',+e.target.value)}/></label>
   <label className="stacked-label interval">{l('Godzina rozpoczęcia','Start time')}<input type="time" step={60} value={draft.start_time||''} onChange={e=>patch('start_time',e.target.value)}/></label>
   <div className="flex between wrap small muted schedule-zone"><span>{l('Strefa czasowa kontenera','Container time zone')}: {status?.schedule_timezone||'UTC'}</span>{draft.start_time&&<button type="button" className="subtle" onClick={()=>patch('start_time','')}>{l('Wyczyść godzinę','Clear start time')}</button>}</div>
   <p className="small muted">{l('Pusta godzina zachowuje dotychczasowy interwał. Przy ustawionej godzinie pierwszy cykl czeka na ten czas; interwały całodobowe zachowują godzinę lokalną. Uruchom teraz nie przesuwa przyszłego cyklu.','Leave empty for the previous interval behavior. With a time set, the first cycle waits for that time; whole-day intervals retain local time. Run now does not move a future cycle.')}</p>
   </div>
 </>
}
const validSchedule=(draft:Row)=>draft.interval_hours>=1&&draft.interval_hours<=720&&(!draft.start_time||/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/.test(draft.start_time));

type PanelProps={api:Api,lang:string,writeEnabled:boolean,writeReason?:string,onDirty:(dirty:boolean)=>void};
function RecognitionPanel({api,lang,writeEnabled,writeReason,onDirty}:PanelProps){
 const l=(a:string,b:string)=>tr(lang,a,b),{status,setStatus,error,setError,busy,action,load}=useAutomation(api,lang),[draft,setDraft]=useState<Row|null>(null),[saving,setSaving]=useState(false),[message,setMessage]=useState('');
 useEffect(()=>{if(!draft&&status?.settings)setDraft({...status.settings})},[status,draft]);
 const patch=(key:string,value:any)=>{setDraft(s=>s?{...s,[key]:value}:s);setMessage('')};
 const dirty=!!draft&&!!status?.settings&&JSON.stringify(draft)!==JSON.stringify(status.settings);
 useEffect(()=>onDirty(dirty),[dirty]);
 async function save(){
  if(!draft)return;
  const writes=draft.apply_tags||draft.apply_covers;
  if(writes&&!window.confirm(l('Zezwolić na automatyczny zapis w wybranych folderach zgodnie z ustawieniami? Zmiana nazw pozostaje osobną operacją.','Authorize automatic writes in the selected folders with these settings? Renames remain separate.')))return;
  setSaving(true);setMessage('');setError('');
  try{
   const next=await api('/automation',{...draft,confirmed:!!writes});
   // The server returns status including persisted settings.
   if(next?.settings){setStatus(next);setDraft({...next.settings})}
   else{const loaded=await load();if(loaded?.settings)setDraft({...loaded.settings})}
   setMessage(l('Ustawienia zapisane.','Settings saved.'));
  }catch(e){setError(errorText(e,lang))}finally{setSaving(false)}
 }
 if(!draft)return <article className="panel"><p className={error?'bad':'muted'} role={error?'alert':undefined}>{error||l('Ładowanie…','Loading…')}</p><button disabled={busy} onClick={load}>{l('Odśwież','Refresh')}</button></article>;
 const invalid=!Array.isArray(draft.scopes)||(!draft.scopes.length&&(draft.enabled||draft.apply_tags||draft.apply_covers))||!validSchedule(draft)||draft.apply_tags&&!draft.match_enabled||draft.apply_covers&&!draft.covers_enabled||((draft.apply_tags||draft.apply_covers)&&!writeEnabled);
 return <>
  <div className="settings-grid"><article className="panel autopilot"><div className="panelhead"><h2 className="job-heading"><Zap size={22}/>{l('Tryb autonomiczny','Autonomous mode')}</h2><AutomationState status={status} lang={lang}/></div>
   <ExecutionState status={status} lang={lang} busy={busy||saving} dirty={dirty} action={action}/>
<hr className="automation-divider"/>
   <ScheduleFields status={status} lang={lang} draft={draft} patch={patch} label={l('Cykliczne skanowanie','Scheduled scanning')} help={l('Uruchamiaj cykl w wybranych katalogach.','Run cycles within selected folders.')}/>
   <Toggle label={l('Dopasowanie całych albumów i nagrań','Match albums and recordings')} checked={draft.match_enabled} onChange={v=>{setDraft(s=>s?{...s,match_enabled:v,apply_tags:v?s.apply_tags:false}:s)}}/>
   {!writeEnabled&&writeReason&&<p className="notice warn" role="status">{errorText(writeReason,lang)}</p>}
   <Toggle label={l('Automatyczny zapis tagów','Automatic tag writes')} checked={draft.apply_tags} disabled={!draft.apply_tags&&(!writeEnabled||!draft.match_enabled)} onChange={v=>patch('apply_tags',v)}/>
   <Toggle label={l('Wyszukuj brakujące okładki','Find missing artwork')} checked={draft.covers_enabled} onChange={v=>setDraft(s=>s?{...s,covers_enabled:v,apply_covers:v?s.apply_covers:false}:s)}/>
   <Toggle label={l('Automatyczny zapis brakujących okładek','Automatic missing artwork writes')} checked={draft.apply_covers} disabled={!draft.apply_covers&&(!writeEnabled||!draft.covers_enabled)} onChange={v=>patch('apply_covers',v)}/>
   <Toggle label={l('Zastępuj istniejące tagi','Replace existing tags')} checked={draft.overwrite} disabled={!draft.apply_tags||!writeEnabled} onChange={v=>patch('overwrite',v)} help={l('Domyślnie uzupełniamy tylko brakujące wartości. Istniejące okładki nie są zastępowane.','By default, only missing fields are filled. Existing artwork is never replaced.')}/>
  </article>
  <article className="panel"><div className="panelhead"><h2>{l('Poziomy dopasowania','Matching thresholds')}</h2><span className="tag good">{l('Konfigurowalne','Configurable')}</span></div>
   <Rate lang={lang} label={l('Tagi i wydanie (od)','Tags and release (at least)')} value={draft.tag_threshold} onChange={v=>patch('tag_threshold',v)}/>
   <Rate lang={lang} label={l('Okładki (od)','Artwork (at least)')} value={draft.cover_threshold} onChange={v=>patch('cover_threshold',v)}/>
   <Rate lang={lang} label={l('Minimalna przewaga kandydata','Minimum candidate margin')} value={draft.margin} onChange={v=>patch('margin',v)}/>
   <p className="notice">{l('Wartość to heurystyka, nie gwarancja. Niejednoznaczne wydanie, remis, niepełne dane lub konflikt zawsze wymagają decyzji.','Confidence is heuristic, not a guarantee. Ambiguity, ties, missing evidence or conflicts always require review.')}</p>
  </article></div>
  <article className="panel sectiongap"><div className="panelhead"><h2>{l('Zakres i bezpieczeństwo','Scope and safety')}</h2><span className={'tag '+(writeEnabled?'warn':'good')}>{writeEnabled?l('Zapis dostępny','Writes available'):l('Tylko odczyt','Read only')}</span></div>
   <FolderChooser api={api} lang={lang} values={draft.scopes||[]} onChange={v=>patch('scopes',v)} allowRoot label={l('Zakres automatyzacji','Automation scope')}/>
   <FolderChooser api={api} lang={lang} values={draft.excluded||[]} onChange={v=>patch('excluded',v)} label={l('Wykluczone katalogi','Excluded folders')}/>
   <h3>{l('Dozwolone pola tagów','Allowed tag fields')}</h3><p className="small muted tag-field-help">{l('Pusta lista oznacza wszystkie pola.','An empty list means all fields.')}</p><div className="tag-field-grid">{fields.map(f=><label key={f} className="tag flex"><input type="checkbox" checked={(draft.fields||[]).includes(f)} onChange={e=>patch('fields',e.target.checked?[...(draft.fields||[]),f]:(draft.fields||[]).filter((n:string)=>n!==f))}/>{lang==='pl'?fieldPL[f]:f}</label>)}</div>
   <p className="notice">{l('Zmiana nazw katalogów i plików nie jest częścią automatycznej zmiany tagów. Ma osobne ustawienia w zakładce Porządkowanie folderów i nazw.','File and folder renames are not part of automatic tagging. They have separate settings in the Folder and file names tab.')}</p>
   <div className="flex wrap sectiongap"><button className="primary" disabled={invalid||saving||busy} onClick={save}><Save size={18}/>{saving?l('Zapisuję…','Saving…'):l('Zapisz ustawienia','Save settings')}</button>{dirty&&<button onClick={()=>setDraft({...status?.settings})} disabled={saving}>{l('Porzuć zmiany','Discard changes')}</button>}{message&&<span role="status" className="good">{message}</span>}{invalid&&<span className="small warn">{l('Sprawdź zakres i uprawnienia.','Check scope and permissions.')}</span>}</div>
   {error&&<p className="bad" role="alert">{error}</p>}
  </article>
  <AutomationReport api={api} lang={lang} run={status?.last_run}/>
 </>
}

function OrganizerAutomationPanel({api,lang,writeEnabled,writeReason,onDirty}:PanelProps){
 const l=(a:string,b:string)=>tr(lang,a,b),{status,setStatus,error,setError,busy,action,load}=useAutomation(api,lang,true,'/organizer/automation'),[draft,setDraft]=useState<Row|null>(null),[saving,setSaving]=useState(false),[message,setMessage]=useState('');
 useEffect(()=>{if(!draft&&status?.settings)setDraft({...status.settings})},[status,draft]);
 const patch=(key:string,value:any)=>{setDraft(s=>s?{...s,[key]:value}:s);setMessage('')};
 const dirty=!!draft&&!!status?.settings&&JSON.stringify(draft)!==JSON.stringify(status.settings);
 useEffect(()=>onDirty(dirty),[dirty]);
 async function save(){
  if(!draft)return;
  if(draft.apply&&!window.confirm(l('Zezwolić na automatyczną zmianę nazw folderów i plików w wybranych katalogach? Każdą zmianę można cofnąć w Organizacji biblioteki.','Authorize automatic renaming of folders and files in the selected locations? Every change can be undone in Library organizer.')))return;
  setSaving(true);setMessage('');setError('');
  try{const next=await api('/organizer/automation',{...draft,confirmed:!!draft.apply});setStatus(next);setDraft({...next.settings});setMessage(l('Ustawienia zapisane.','Settings saved.'))}catch(e){setError(errorText(e,lang))}finally{setSaving(false)}
 }
 if(!draft)return <article className="panel"><p className={error?'bad':'muted'} role={error?'alert':undefined}>{error||l('Ładowanie…','Loading…')}</p><button disabled={busy} onClick={load}>{l('Odśwież','Refresh')}</button></article>;
 const scopes:string[]=draft.scopes||[],excluded:string[]=draft.excluded||[],names=draft.rename_folders||draft.rename_files;
 const strayExclusion=excluded.some(path=>!validExcluded(path,scopes)),active=draft.enabled||draft.apply;
 const invalid=!validSchedule(draft)||draft.threshold<75||strayExclusion||active&&(!scopes.length||!names)||draft.apply&&!writeEnabled;
 const templates=status?.templates;
 return <>
  <div className="settings-grid"><article className="panel autopilot"><div className="panelhead"><h2 className="job-heading"><FolderOpen size={22}/>{l('Automatyczne porządkowanie','Automatic organizing')}</h2><AutomationState status={status} lang={lang}/></div>
   <ExecutionState status={status} lang={lang} busy={busy||saving} dirty={dirty} action={action}/>
   {status?.state==='waiting_jobs'&&<p className="notice warn">{l('Cykl zacznie się po zakończeniu trwających zadań. Wstrzymany cykl rozpoznawania też trzeba dokończyć lub anulować.','The cycle starts after current jobs finish. A paused recognition cycle must also be completed or cancelled.')}</p>}
<hr className="automation-divider"/>
   <ScheduleFields status={status} lang={lang} draft={draft} patch={patch} label={l('Cykliczne porządkowanie','Scheduled organizing')} help={l('Uruchamiaj cykl dla rozpoznanych albumów w wybranych katalogach.','Run cycles for recognized albums within selected folders.')}/>
   <Toggle label={l('Porządkuj nazwy folderów albumów','Organize album folder names')} checked={draft.rename_folders} onChange={v=>patch('rename_folders',v)}/>
   <Toggle label={l('Porządkuj nazwy plików utworów','Organize track filenames')} checked={draft.rename_files} onChange={v=>patch('rename_files',v)}/>
   {!writeEnabled&&writeReason&&<p className="notice warn" role="status">{errorText(writeReason,lang)}</p>}
   <Toggle label={l('Automatyczny zapis zmian nazw','Automatic rename writes')} checked={draft.apply} disabled={!draft.apply&&(!writeEnabled||!names)} onChange={v=>patch('apply',v)} help={l('Gdy wyłączone, cykl tylko pokazuje w raporcie, co by zmienił.','When off, a cycle only reports what it would rename.')}/>
  </article>
  <article className="panel"><div className="panelhead"><h2>{l('Poziomy dopasowania','Matching thresholds')}</h2><span className="tag good">{l('Konfigurowalne','Configurable')}</span></div>
   <Rate lang={lang} label={l('Rozpoznanie albumu (od)','Album recognition (at least)')} min={75} value={draft.threshold} onChange={v=>patch('threshold',v)}/>
   <p className="notice">{l('Porządkowane są tylko w pełni rozpoznane albumy. Składanki, albumy odłożone, niekompletne i z kolizją nazw są pomijane, a powód trafia do raportu.','Only fully recognized albums are organized. Compilations, deferred or incomplete albums and name collisions are skipped, with the reason in the report.')}</p>
   <div className="template-section"><h3>{l('Szablony nazw','Name templates')}</h3>
   {templates?<div className="template-examples"><div><small className="muted">{l('Przykładowy folder albumu','Example album folder')}</small><code className="path">{templates.examples?.folder}</code></div><div><small className="muted">{l('Przykładowy plik utworu','Example track file')}</small><code className="path">{templates.examples?.file_single}</code></div></div>:<p className="small warn">{errorText('invalid_template',lang)}</p>}
   <p className="small muted">{l('Szablony są wspólne z ręcznym porządkowaniem. Zmienisz je w Organizacji biblioteki, w ustawieniach porządkowania.','Templates are shared with manual organizing. Change them in Library organizer, under Organizer settings.')}</p></div>
  </article></div>
  <article className="panel sectiongap"><div className="panelhead"><h2>{l('Zakres i bezpieczeństwo','Scope and safety')}</h2><span className={'tag '+(writeEnabled?'warn':'good')}>{writeEnabled?l('Zapis dostępny','Writes available'):l('Tylko odczyt','Read only')}</span></div>
   <FolderChooser api={api} lang={lang} values={scopes} onChange={v=>patch('scopes',v)} label={l('Zakres automatyzacji','Automation scope')}/>
   <FolderChooser api={api} lang={lang} values={excluded} onChange={v=>patch('excluded',v)} label={l('Wykluczone katalogi','Excluded folders')}/>
   {strayExclusion&&<p className="bad small" role="alert">{errorText('exclusion_outside_scope',lang)}</p>}
   <p className="notice">{l('Pliki nie są kasowane, nadpisywane ani przenoszone do innych katalogów. Zmiany cofniesz w Organizacji biblioteki, w zakładce Historia i cofanie. Cofniętego albumu automat nie zmieni ponownie.','Files are never deleted, overwritten or moved to other folders. Undo changes in Library organizer, under History and Undo. An undone album is not renamed automatically again.')}</p>
   <div className="flex wrap sectiongap"><button className="primary" disabled={invalid||saving||busy} onClick={save}><Save size={18}/>{saving?l('Zapisuję…','Saving…'):l('Zapisz ustawienia','Save settings')}</button>{dirty&&<button onClick={()=>setDraft({...status?.settings})} disabled={saving}>{l('Porzuć zmiany','Discard changes')}</button>}{message&&<span role="status" className="good">{message}</span>}{invalid&&<span className="small warn">{l('Sprawdź zakres i uprawnienia.','Check scope and permissions.')}</span>}</div>
   {error&&<p className="bad" role="alert">{error}</p>}
  </article>
  <AutomationReport api={api} lang={lang} run={status?.last_run} organizer/>
 </>
}

export function AutomationPanel(props:Omit<PanelProps,'onDirty'>){
 const l=(a:string,b:string)=>tr(props.lang,a,b),[tab,setTab]=useState<'identify'|'organize'>('identify'),dirty=React.useRef(false);
 const onDirty=(value:boolean)=>{dirty.current=value};
 const choose=(next:'identify'|'organize')=>{if(next===tab||dirty.current&&!window.confirm(l('Porzucić niezapisane ustawienia?','Discard unsaved settings?')))return;dirty.current=false;setTab(next)};
 return <>
  <div className="tabs" role="group" aria-label={l('Rodzaj automatyzacji','Automation type')}>
   <button type="button" className={tab==='identify'?'active':''} aria-pressed={tab==='identify'} onClick={()=>choose('identify')}><Zap size={19}/>{l('Rozpoznawanie i zapis','Identify and write')}</button>
   <button type="button" className={tab==='organize'?'active':''} aria-pressed={tab==='organize'} onClick={()=>choose('organize')}><FolderOpen size={19}/>{l('Porządkowanie folderów i nazw','Folder and file names')}</button>
  </div>
  {tab==='identify'?<RecognitionPanel {...props} onDirty={onDirty}/>:<OrganizerAutomationPanel {...props} onDirty={onDirty}/>}
 </>
}
