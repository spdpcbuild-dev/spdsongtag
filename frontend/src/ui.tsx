import React,{useEffect,useState} from 'react';
import {ChevronLeft,ChevronRight,ChevronDown,ChevronUp,Folder,FolderUp,Plus,X} from 'lucide-react';

export type Row=Record<string,any>;
export type Api=(path:string,body?:Row)=>Promise<any>;
export type Direction='asc'|'desc';
export const tr=(lang:string,a:string,b:string)=>lang==='pl'?a:b;
export const pageSizes=[10,25,50,100,200] as const;
export const formatTime=(v:any,lang:string)=>v?new Date(Number(v)*1000).toLocaleString(lang==='pl'?'pl-PL':'en-US'):'—';
const countNouns:Record<string,[string,string,string,string,string]>={
 tracks:['utwór','utwory','utworów','track','tracks'],
 albums:['album','albumy','albumów','album','albums'],
 folders:['folder','foldery','folderów','folder','folders'],
 artists:['wykonawca','wykonawcy','wykonawców','artist','artists'],
 files:['plik','pliki','plików','file','files'],
 results:['wynik','wyniki','wyników','result','results'],
 events:['zdarzenie','zdarzenia','zdarzeń','event','events'],
};
export function countNoun(n:number,kind:string,lang:string){
 const forms=countNouns[kind];if(!forms)return kind;
 if(lang!=='pl')return forms[n===1?3:4];
 const form=new Intl.PluralRules('pl-PL').select(n);
 return forms[form==='one'?0:form==='few'?1:2];
}
export function retrySeconds(value:any,lang:string){
 const seconds=Number(value);
 return Number.isFinite(seconds)?Math.ceil(Math.max(0,seconds)).toLocaleString(lang==='pl'?'pl-PL':'en-US')+' s':'—';
}
export function JobTarget({path,album,fallback}:{path?:string,album?:string,fallback?:string}){
 return <span className="job-target">{album&&<strong>{album}</strong>}{path&&path!==album&&<span className={album?'small muted path':'path'}>{path}</span>}{!album&&!path&&(fallback||'—')}</span>
}

export function usePageSize(key='library',fallback=25):[number,(value:number)=>void]{
 const [size,setSize]=useState(()=>{let n=fallback;try{n=Number(localStorage.getItem('spdtable:'+key)||fallback)}catch{}return pageSizes.includes(n as any)?n:fallback});
 return [size,(value:number)=>{setSize(value);try{localStorage.setItem('spdtable:'+key,String(value))}catch{}}]
}
// Keep each table's column and direction together, including across route changes.
type TableSort={column:string,direction:Direction};
export function useTableSort(key:string,columns:readonly string[],fallback:string,defaultDirection:Direction):[string,Direction,(column:string,direction:Direction)=>void]{
 const [memory,setMemory]=useState<Record<string,TableSort>>({});
 const valid=(value:any):value is TableSort=>!!value&&columns.includes(value.column)&&(value.direction==='asc'||value.direction==='desc');
 let current=memory[key];
 if(!valid(current)){
  try{const saved=JSON.parse(localStorage.getItem('spdsort:'+key)||'null');if(valid(saved))current=saved}catch{}
 }
 if(!valid(current))current={column:fallback,direction:defaultDirection};
 return [current.column,current.direction,(column,direction)=>{
  const next={column,direction};if(!valid(next))return;
  setMemory(previous=>({...previous,[key]:next}));
  try{localStorage.setItem('spdsort:'+key,JSON.stringify(next))}catch{}
 }];
}
// Sort complete, bounded in-memory tables without mutating server responses.
export function sortedRows<T>(rows:readonly T[],value:(row:T)=>unknown,direction:Direction,lang:string):T[]{
 const collator=new Intl.Collator(lang==='pl'?'pl':'en',{numeric:true,sensitivity:'base'});
 return rows.map((row,index)=>({row,index,value:value(row)})).sort((a,b)=>{
  const left=a.value,right=b.value;
  const cmp=typeof left==='number'&&typeof right==='number'?left-right:collator.compare(String(left??''),String(right??''));
  return (direction==='asc'?cmp:-cmp)||a.index-b.index;
 }).map(x=>x.row);
}
export function Toggle({checked,onChange,label,disabled=false,help}:{checked:boolean,onChange:(next:boolean)=>void,label:React.ReactNode,disabled?:boolean,help?:string}){
 return <div className="switch-row"><div className="switch-copy"><span>{label}</span>{help&&<small className="muted">{help}</small>}</div><button type="button" className="spd-switch" role="switch" aria-label={typeof label==='string'?label:undefined} aria-checked={!!checked} disabled={disabled} onClick={()=>onChange(!checked)}><i aria-hidden="true"/></button></div>
}
export function Pager({page,size,total,onPage,onSize,lang,busy=false}:{page:number,size:number,total:number,onPage:(n:number)=>void,onSize:(n:number)=>void,lang:string,busy?:boolean}){
 const l=(a:string,b:string)=>tr(lang,a,b),last=Math.max(1,Math.ceil(total/size));
 return <div className="pagebar" aria-label={l('Stronicowanie','Pagination')}>
  <label className="flex"><span className="small muted">{l('Wierszy na stronę','Rows per page')}</span><select aria-label={l('Wierszy na stronę','Rows per page')} value={size} onChange={e=>onSize(+e.target.value)}>{pageSizes.map(n=><option key={n}>{n}</option>)}</select></label>
  <span className="small muted pagecount">{l('Strona','Page')} {page} / {last} · {total.toLocaleString(lang==='pl'?'pl-PL':'en-US')} {countNoun(total,'results',lang)}</span>
  <div className="flex pagebuttons"><button disabled={busy||page<=1} onClick={()=>onPage(page-1)}><ChevronLeft size={16}/>{l('Poprzednia','Previous')}</button><button disabled={busy||page>=last} onClick={()=>onPage(page+1)}>{l('Następna','Next')}<ChevronRight size={16}/></button></div>
 </div>
}
export function SortHead({label,column,sort,direction,onSort,className=''}:{label:string,column:string,sort:string,direction:Direction,onSort:(key:string)=>void,className?:string}){
 const on=column===sort; return <th scope="col" className={className} aria-sort={on?(direction==='asc'?'ascending':'descending'):'none'}><button type="button" className={'sorthead '+(on?'selected-sort':'')} onClick={()=>onSort(column)}>{label}{on?(direction==='asc'?<ChevronUp size={15}/>:<ChevronDown size={15}/>):<span className="sort-hint" aria-hidden="true">↕</span>}</button></th>
}
// Stable codes are rendered as actionable explanations rather than backend identifiers.
const errorLabels:Record<string,[string,string]>={
 write_disabled:['Zapis wyłączony','Writes disabled'],
 library_unavailable:['Biblioteka niedostępna','Library unavailable'],
 library_read_only:['Biblioteka zamontowana tylko do odczytu','Library mounted read-only'],
 library_permission_denied:['Brak uprawnień zapisu do biblioteki','Library write permission denied'],
 write_available:['Zapis dostępny','Writes available'],
 folder_unavailable:['Katalog jest niedostępny','Folder unavailable'],
 missing_scope:['Wybierz zakres biblioteki','Choose a library scope'],
 select_scope:['Wybierz zakres biblioteki','Choose a library scope'],
 invalid_scope:['Nieprawidłowy zakres','Invalid scope'],
 invalid_settings:['Nieprawidłowe ustawienia','Invalid settings'],
 invalid_automation_settings:['Nieprawidłowe ustawienia automatyzacji','Invalid automation settings'],
 confirmation_required:['Wymagane potwierdzenie','Confirmation required'],
 conflict:['Konflikt. Odśwież i sprawdź stan.','Conflict. Refresh and verify.'],
 processing_error:['Operacja nie powiodła się. Szczegóły w zadaniu.','Operation failed. See job details.'],
 automation_paused:['Automatyzacja wstrzymana','Automation paused'],
 automation_busy:['Cykl automatyzacji już trwa','An automation cycle is already running'],
 automation_retry_requires_run:['Zakończone zadanie automatyczne należy do starego cyklu. Uruchom nowy cykl zamiast ponawiać zadanie.','A finished automatic job belongs to its old cycle. Start a new automation cycle instead of retrying it.'],
 automation_policy_changed:['Zmieniono politykę automatyzacji','Automation policy changed'],
 unsupported_audio:['Nierozpoznany format lub nieczytelny nagłówek audio','Unrecognized format or unreadable audio header'],
 audio_parse_error:['Nie udało się odczytać pliku audio','Could not parse audio file'],
 audio_format_mismatch:['Format audio nie odpowiada rozszerzeniu pliku','Audio format does not match the file extension'],
 invalid_audio_metadata:['Nieprawidłowe metadane audio','Invalid audio metadata'],
 review:['Wymaga weryfikacji','Review required'],
 invalid_tag:['Nieprawidłowe metadane pliku','Invalid file metadata'],
 permission_denied:['Brak uprawnień','Permission denied'],
 filesystem_error:['Błąd systemu plików','Filesystem error'],
 discovery_error:['Błąd odczytu katalogu','Folder discovery failed'],
 provider_rate_limited:['Limit zapytań API. Poczekaj na wznowienie.','API rate limit. Wait for resumption.'],
 provider_unavailable:['Dostawca chwilowo niedostępny','Provider temporarily unavailable'],
 provider_deferred:['Zapytanie odroczone przez dostawcę','Request deferred by provider'],
 waiting_provider:['Oczekiwanie na dostawcę','Waiting for provider'],
 provider_invalid_response:['Nieprawidłowa odpowiedź dostawcy','Invalid provider response'],
 provider_response_too_large:['Odpowiedź dostawcy jest zbyt duża','Provider response too large'],
 acoustid_lookup_failed:['Wyszukiwanie AcoustID nie powiodło się','AcoustID lookup failed'],
 fingerprint_failed:['Nie udało się odczytać odcisku akustycznego','Acoustic fingerprint could not be read'],
 album_deferred:['Album odłożony. Przywróć go do weryfikacji.','Album deferred. Resume review first.'],
 release_not_confirmed:['Niepotwierdzone wydanie albumu','Album release not confirmed'],
 release_type_unverified:['Niepotwierdzony typ wydania','Release type not verified'],
 release_conflict:['Konflikt wydania','Release conflict'],
 album_unverified:['Album nie został w pełni zweryfikowany','Album is not fully verified'],
 album_too_large:['Album zawiera zbyt wiele plików','Album contains too many files'],
 mixed_or_unindexed_album:['Folder zawiera mieszane lub niezaindeksowane pliki','Folder contains mixed or unindexed files'],
 unsupported_album_entry:['Nieobsługiwany wpis albumu','Unsupported album entry'],
 compilation_excluded:['Składanka wyłączona z porządkowania','Compilation excluded from organization'],
 outside_scope:['Poza dozwolonym zakresem','Outside the allowed scope'],
 excluded_scope:['Wykluczony zakres','Excluded scope'],
 exclusion_outside_scope:['Wykluczony folder musi znajdować się wewnątrz dozwolonego zakresu','Excluded folder must be inside an allowed scope'],
 overlapping_scopes:['Zakresy się nakładają','Overlapping scopes'],
 scope_conflict:['Konflikt zakresu lub niekompletny odczyt','Scope conflict or incomplete scan'],
 scope_changed:['Zakres uległ zmianie','Scope changed'],
 scope_root_protected:['Katalog główny zakresu jest chroniony','Scope root is protected'],
 match_required:['Najpierw rozpoznaj album','Identify the album first'],
 matching_disabled:['Dopasowywanie wyłączone','Matching disabled'],
 manual_metadata_review:['Wymagana ręczna weryfikacja metadanych','Manual metadata review required'],
 manual_or_undo_protected:['Chroniona ręczna zmiana lub cofnięcie','Protected manual change or undo'],
 manual_or_applied_selection:['Ręcznie wybrane lub zapisane wydanie','Manually selected or applied release'],
 cover_needs_review:['Okładka wymaga weryfikacji','Artwork needs review'],
 cover_unavailable:['Okładka niedostępna','Artwork unavailable'],
 cover_release_unavailable:['Brak potwierdzonego wydania do wyszukania okładki','No confirmed release for artwork lookup'],
 artwork_not_found:['Nie znaleziono okładki','Artwork not found'],
 cover_lookup_failed:['Nie udało się wyszukać okładki','Artwork lookup failed'],
 cover_not_cached:['Najpierw pobierz lub wybierz okładkę','Find or select artwork first'],
 cover_auth_failed:['Uwierzytelnienie dostawcy okładek nie powiodło się','Artwork provider authentication failed'],
 cover_key_required:['Dostawca okładek wymaga klucza','Artwork provider requires a key'],
 no_changes:['Brak zmian do zapisania','No changes to write'],
 no_match:['Brak dopasowania','No match'],
 file_missing:['Brak pliku','File missing'],
 changed_file:['Plik zmienił się od skanowania','File changed since scanning'],
 undo_conflict:['Plik zmieniony po operacji','File changed after operation'],
 stale_plan:['Podgląd nieaktualny — przygotuj go ponownie','Preview is stale — prepare it again'],
 name_collision:['Konflikt nazwy — inny plik już istnieje','Name collision — another file exists'],
 organization_conflict:['Konflikt porządkowania','Organization conflict'],
 rename_undo_protected:['Nazwy cofnięto ręcznie, automat ich nie zmienia','Names were undone manually; automation leaves them'],
 below_threshold:['Pewność rozpoznania poniżej ustawionego progu','Recognition score is below the set threshold'],
 organization_disabled:['Porządkowanie nazw wyłączone','Name organization disabled'],
 missing_name_metadata:['Brak danych do utworzenia nazwy','Missing metadata for the name'],
 invalid_track_number:['Nieprawidłowy numer utworu','Invalid track number'],
 invalid_template:['Nieprawidłowy szablon nazwy','Invalid name template'],
 pending_filesystem_operation:['Niezakończona operacja plikowa','Pending filesystem operation'],
 pending_tag_operation:['Niezakończona operacja tagów','Pending tag operation'],
 recovery_conflict:['Konflikt odzyskiwania','Recovery conflict'],
 undo_temp_conflict:['Plik tymczasowy cofania zmieniony zewnętrznie. Pozostawiono go do weryfikacji.','Undo temporary file changed externally. Retained for review.'],
 operation_conflict:['Konflikt operacji','Operation conflict'],
 readback_failed:['Nie udało się zweryfikować zapisu','Write verification failed'],
 insufficient_space:['Za mało wolnego miejsca','Insufficient storage space'],
 unsafe_file:['Niebezpieczna lub niedozwolona ścieżka pliku','Unsafe or forbidden file path'],
 unsafe_path:['Niedozwolona ścieżka','Forbidden path'],
 invalid_report:['Nieprawidłowy raport','Invalid report'],
 incomplete_scan:['Niekompletny skan — zapis zablokowany','Incomplete scan — writes blocked'],
};
export function errorText(error:any,lang:string){
 const key=String(error?.message||error||'processing_error');
 if(key.startsWith('provider_http_')){const code=key.slice('provider_http_'.length);return (/^5\d\d$/.test(code)?tr(lang,'Dostawca chwilowo niedostępny (HTTP ','Provider temporarily unavailable (HTTP '):tr(lang,'Odpowiedź dostawcy (HTTP ','Provider response (HTTP '))+code+')';}
 return errorLabels[key]?.[lang==='pl'?0:1]||key
}
export function eventCategory(category:string,lang:string){
 const categories:Record<string,[string,string]>={provider:['Dostawcy metadanych','Metadata providers'],artwork:['Okładki','Artwork'],tags:['Tagi','Tags'],organizer:['Zmiany nazw','File organization'],job:['Zadania','Jobs'],automation:['Automatyzacja','Automation']};
 return categories[category]?.[lang==='pl'?0:1]||category||'—';
}
export function eventAction(action:string,lang:string){
 const labels:Record<string,[string,string]>={request:['Zapytanie','Request'],search:['Wyszukiwanie','Search'],lookup:['Wyszukiwanie','Lookup'],fetch:['Pobranie','Fetch'],download:['Pobranie','Download'],cache:['Pamięć podręczna','Cache'],select:['Wybór','Selection'],apply:['Zapis','Apply'],write:['Zapis','Write'],undo:['Cofnięcie','Undo'],recovery:['Odzyskiwanie','Recovery'],preview:['Podgląd','Preview'],rename:['Zmiana nazw','Rename'],organize:['Zmiana nazw','Rename'],auto_organize:['Automatyczne porządkowanie','Automatic organizing'],organize_undo:['Cofnięcie zmiany nazw','Undo rename'],auto_cover:['Wyszukiwanie okładek','Artwork lookup'],scan:['Skanowanie','Scan'],match:['Dopasowanie','Match'],start:['Rozpoczęcie','Start'],started:['Rozpoczęcie','Started'],finish:['Zakończenie','Finish'],completed:['Zakończenie','Completed'],run:['Cykl','Run'],result:['Wynik','Result'],error:['Błąd','Error'],deferred:['Odroczenie','Deferred']};
 return labels[action]?.[lang==='pl'?0:1]||action||'—';
}
export function eventState(state:string,lang:string){
 const labels:Record<string,[string,string]>={pending:['Oczekujące','Pending'],planned:['Zaplanowano','Planned'],queued:['W kolejce','Queued'],started:['Rozpoczęto','Started'],running:['W toku','Running'],waiting_provider:['Oczekiwanie na dostawcę','Waiting for provider'],processing:['Przetwarzanie','Processing'],success:['Sukces','Success'],completed:['Zakończono','Completed'],completed_with_errors:['Zakończono z błędami','Completed with errors'],applied:['Zapisano','Applied'],applied_verified:['Zapis zweryfikowany','Verified write'],cache_hit:['Z pamięci podręcznej','Cache hit'],deferred:['Odroczono','Deferred'],no_match:['Brak dopasowania','No match'],matched:['Dopasowano','Matched'],cover_selected:['Wybrano okładkę','Artwork selected'],review:['Do weryfikacji','Review'],cover_review:['Okładka do weryfikacji','Artwork review'],cover_only:['Tylko okładka','Artwork only'],ready:['Gotowe','Ready'],unchanged:['Bez zmian','Unchanged'],skipped:['Pominięto','Skipped'],failed:['Błąd','Failed'],error:['Błąd','Error'],conflict:['Konflikt','Conflict'],cancelling:['Anulowanie…','Cancelling…'],completed_with_skips:['Zakończono z pominięciami','Completed with skips'],cancelled:['Anulowano','Cancelled'],paused:['Wstrzymano','Paused'],undone:['Cofnięto','Undone']};
 return labels[state]?.[lang==='pl'?0:1]||state||'—';
}

// Root directories are picked from the server-validated, relative folder browser.
// No freeform path can be entered or converted into a filesystem request.
export function FolderChooser({api,lang,values,onChange,allowRoot=false,label,disabled=false}:{api:Api,lang:string,values:string[],onChange:(paths:string[])=>void,allowRoot?:boolean,label:string,disabled?:boolean}){
 const l=(a:string,b:string)=>tr(lang,a,b);
 const [open,setOpen]=useState(false),[scope,setScope]=useState(''),[page,setPage]=useState(1),[size,setSize]=usePageSize('folders',25),[data,setData]=useState<Row|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const current=scope||'.',canAdd=allowRoot||!!scope;
 useEffect(()=>{if(!open)return;let alive=true;setBusy(true);setError('');setData(null);
 api('/organizer/folders?'+new URLSearchParams({scope,page:String(page),limit:String(size)})).then(r=>{if(alive)setData(r)}).catch(e=>{if(alive)setError(errorText(e,lang))}).finally(()=>{if(alive)setBusy(false)});return()=>{alive=false}},[open,scope,page,size,lang]);
 function navigate(next:string){setScope(next);setPage(1)}
 function add(){if(canAdd&&!values.includes(current))onChange([...values,current]);setOpen(false)}
 return <div className="folder-control"><div className="flex between wrap"><strong>{label}</strong><button type="button" disabled={disabled} onClick={()=>{setOpen(!open);if(!open)navigate('')}}><Folder size={17}/>{open?l('Zamknij wybór','Close browser'):l('Wybierz folder','Choose folder')}</button></div>
 <div className="folder-picks">{values.map(path=><span className="path-pill" key={path}><Folder size={15}/><span className="path">{path==='.'?l('/music — cała biblioteka','/music — entire library'):path}</span><button aria-label={l('Usuń ','Remove ')+path} disabled={disabled} className="square plain" type="button" onClick={()=>onChange(values.filter(v=>v!==path))}><X size={14}/></button></span>)}{!values.length&&<p className="small muted">{l('Nie wybrano katalogów.','No folders selected.')}</p>}</div>
 {open&&<div className="folder-browser"><div className="flex between wrap"><span className="path">/music{scope?'/'+scope:''}</span><button type="button" disabled={!scope} onClick={()=>navigate(scope.split('/').slice(0,-1).join('/'))}><FolderUp size={16}/>{l('Poziom wyżej','Up one level')}</button></div>
 {error&&<p role="alert" className="bad">{error}</p>}{busy&&<p className="muted">{l('Ładowanie…','Loading…')}</p>}
 <div className="folder-items">{(data?.items||[]).map((row:Row)=><button type="button" className="folder-item" key={row.path} onClick={()=>navigate(row.path)}><Folder size={18}/><span className="path">{row.name}</span><ChevronRight size={16}/></button>)}{data&&!data.items?.length&&<p className="small muted">{l('Brak podfolderów','No subfolders')}</p>}</div>
 {data&&<Pager page={page} size={size} total={data.total||0} onPage={setPage} onSize={n=>{setSize(n);setPage(1)}} lang={lang} busy={busy}/>}
 <button type="button" className="primary" disabled={!canAdd||values.includes(current)||busy||!!error||disabled} onClick={add}><Plus size={17}/>{scope?l('Dodaj bieżący katalog','Add current folder'):l('Dodaj całą bibliotekę','Add entire library')}</button>
 </div>}</div>
}

