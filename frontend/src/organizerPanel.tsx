import React,{useEffect,useState} from 'react';
import {Folder,FolderOpen,FolderUp,ChevronRight,Save,RefreshCw,Check,History,Settings,Play,Plus,X} from 'lucide-react';
import {Api,Row,Toggle,Pager,SortHead,Direction,useTableSort,usePageSize,tr,errorText,formatTime} from './ui';

const defaults={folder_template:'{album_artist_upper} - {year} - {album}',file_template:'{artist_upper} - {track_number} - {title}{feat}'};
const states:Record<string,[string,string]>={ready:['Gotowe','Ready'],unchanged:['Bez zmian','Unchanged'],skipped:['Pominięto','Skipped'],applying:['Zapisywanie','Applying'],applied:['Zapisano','Applied'],undoing:['Cofanie','Undoing'],undone:['Cofnięto','Undone'],failed:['Błąd','Failed'],conflict:['Konflikt','Conflict']};
const names:Record<string,[string,string]>={album_artist:['Wykonawca albumu','Album artist'],album_artist_upper:['WYKONAWCA ALBUMU','ALBUM ARTIST'],artist:['Wykonawca utworu','Track artist'],artist_upper:['WYKONAWCA UTWORU','TRACK ARTIST'],album:['Album','Album'],title:['Tytuł utworu','Title'],year:['Rok pierwszego wydania (lub rok wydania)','Original year (or release year)'],original_year:['Rok oryginalnego wydania','Original year'],release_year:['Rok wybranego wydania','Selected release year'],track:['Numer ścieżki','Track number'],disc:['Numer płyty','Disc number'],disctotal:['Liczba płyt','Total discs'],track_number:['Numer jedno- / wielopłytowy','Single / multi-disc number'],guest:['GOŚĆ','GUEST'],feat:[' (Feat GOŚĆ)',' (Feat GUEST)']};
const stateName=(s:string,lang:string)=>states[s]?.[lang==='pl'?0:1]||s;
const tone=(s:string)=>['ready','applied','undone'].includes(s)?'good':['unchanged','skipped'].includes(s)?'muted':'warn';
function templateExample(template:string,values:Row,extension=''){
 let invalid=false;
 const out=template.replace(/\{([a-z_]+)\}/g,(_,name)=>{if(!Object.hasOwn(values,name)){invalid=true;return '{'+name+'}'}return String(values[name]??'')});
 return invalid?'—':out.replace(/[<>:"/\\|?*\x00-\x1f]/g,'-').trim().replace(/[. ]+$/,'')+extension
}
function TemplateEditor({lang,label,value,tokens,onChange,reset,examples}:{lang:string,label:string,value:string,tokens:string[],onChange:(x:string)=>void,reset:()=>void,examples:Array<{label:string,value:string}>}){
 const l=(a:string,b:string)=>tr(lang,a,b);
 const input=React.useRef<HTMLInputElement>(null);
 function insert(token:string){const field=input.current;const start=field?.selectionStart??value.length,end=field?.selectionEnd??start;const marker='{'+token+'}';onChange(value.slice(0,start)+marker+value.slice(end));requestAnimationFrame(()=>{field?.focus();field?.setSelectionRange(start+marker.length,start+marker.length)})}
 return <div className="template-editor"><div className="flex between wrap"><label htmlFor={label}>{label}</label><button type="button" onClick={reset}><RefreshCw size={15}/>{l('Domyślny','Default')}</button></div><input id={label} ref={input} value={value} onChange={e=>onChange(e.target.value)} maxLength={240} placeholder={label}/>
  <div className="token-grid">{tokens.map(token=><button type="button" key={token} title={names[token]?.[lang==='pl'?0:1]||token} onClick={()=>insert(token)}>{'{'+token+'}'}</button>)}</div>
  <div className="template-examples">{examples.map(x=><div key={x.label}><small className="muted">{x.label}</small><code className="path">{x.value}</code></div>)}</div>
 </div>
}
const organizerErrors:Record<string,[string,string]>={
 library_read_only:['Biblioteka jest zamontowana tylko do odczytu. Zmień tryb montowania, aby zapisywać.','Library mount is read-only. Change the mount mode before writing.'],
 library_permission_denied:['Proces nie ma prawa zapisu do katalogu biblioteki.','The process lacks write permission in the library directory.'],
 library_unavailable:['Biblioteka lub jej punkt montowania jest niedostępny.','The library or its mount is unavailable.'],
 album_deferred:['Album odłożony. Przywróć go do weryfikacji.','Album deferred. Resume review first.'],
 release_not_confirmed:['Wydanie albumu niepotwierdzone. Najpierw dopasuj i zweryfikuj pełne wydanie.','Album release not confirmed. First match and verify the complete release.'],
 release_type_unverified:['Nieznany typ wydania. Dopasuj ponownie album.','Release type not verified. Match the album again.'],
 compilation_excluded:['Składanka — zmiana nazw jest wyłączona.','Compilation — renaming is excluded.'],
 album_unverified:['Nie udało się potwierdzić wszystkich plików albumu. Sprawdź skan i dopasowanie.','Not all album files could be verified. Check scan and match.'],
 local_album_unverified:['Katalog nie jest jednoznaczną grupą albumową.','Folder is not an unambiguous album group.'],
 local_metadata_conflict:['Istniejące tagi są sprzeczne, niekompletne lub numeracja utworów nie jest ciągła.','Existing tags conflict, are incomplete, or track numbering is not contiguous.'],
 preview_changed:['Biblioteka zmieniła się podczas podglądu. Przygotuj podgląd ponownie.','The library changed during preview. Prepare the preview again.'],
 invalid_organization_source:['Nieprawidłowe źródło metadanych.','Invalid metadata source.'],
 mixed_or_unindexed_album:['Katalog zawiera inne lub niezindeksowane utwory. Nie zostanie zmieniony.','Folder includes other or unindexed tracks. It will not be renamed.'],
 outside_scope:['Katalog jest poza dozwolonym zakresem lub został wykluczony.','Folder is outside the allowed scope or excluded.'],
 exclusion_outside_scope:['Wykluczenie musi być podfolderem dozwolonego katalogu, nie samym katalogiem ani jego sąsiadem. Usuń błędne wykluczenie lub zmień zakres.','An exclusion must be a child of an allowed folder, not the folder itself or its sibling. Remove the invalid exclusion or adjust the scope.'],
 scope_root_protected:['Katalog wyznacza granicę zakresu i nie może zmienić nazwy.','Folder defines a scope boundary and cannot be renamed.'],
 organization_disabled:['Zmiana nazw folderów i plików jest wyłączona.','File and folder renaming is disabled.'],
 missing_name_metadata:['Brak metadanych wymaganych przez wybrany szablon.','Metadata required by the selected template is missing.'],
 invalid_template:['Nieprawidłowy szablon nazwy.','Invalid naming template.'],
 invalid_track_number:['Nieprawidłowy numer płyty lub ścieżki.','Invalid disc or track number.'],
 ambiguous_guest:['Nie potwierdzono gościa w utworze.','Featured artist is not verified.'],
 organization_conflict:['Istnieje konflikt poprzedniej operacji. Sprawdź historię.','A prior operation has a conflict. Check the history.'],
 release_conflict:['Metadane pliku są sprzeczne z wybranym wydaniem.','File metadata conflicts with the selected release.'],
 changed_file:['Plik zmienił się po skanie lub podglądzie. Wykonaj nowy podgląd.','File changed since the scan or preview. Prepare a new preview.'],
 name_collision:['Nazwa docelowa jest zajęta. Nic nie nadpisano.','Destination name already exists. Nothing was overwritten.'],
 index_collision:['Nazwa docelowa koliduje z wpisem biblioteki.','Destination conflicts with the library index.'],
 pending_tag_operation:['Trwa inna operacja zapisu tagów.','A tag-write operation is pending.'],
 manual_metadata_review:['Istnieją ręczne propozycje metadanych. Najpierw je zweryfikuj.','Manual metadata proposals exist. Review them first.'],
 pending_filesystem_operation:['Trwa inna operacja na plikach.','A filesystem operation is pending.'],
 unsafe_file:['Niebezpieczny plik lub dowiązanie.','Unsafe file or link.'],
 unsafe_path:['Niebezpieczna ścieżka.','Unsafe path.'],
 nested_mount:['Katalog zawiera inny punkt montowania.','Folder contains another mount.'],
 album_too_large:['Album zawiera za dużo pozycji do bezpiecznej operacji.','Album contains too many entries for a safe operation.'],
 unsupported_album_entry:['Nieobsługiwany typ pliku w katalogu albumu.','Unsupported entry in the album directory.'],
 stale_plan:['Podgląd jest nieaktualny. Przygotuj go ponownie.','Preview is stale. Prepare it again.'],
 scope_changed:['Zakres ustawień zmienił się po podglądzie.','Scope settings changed since the preview.'],
 readback_failed:['Nie powiodło się sprawdzenie wyniku operacji.','Operation readback failed.'],
 recovery_conflict:['Konflikt podczas przywracania. Sprawdź historię.','Recovery conflict. Check the history.'],
 interrupted_organization:['Porządkowanie przerwane i zabezpieczone.','Organization interrupted and protected.'],
 permission_denied:['Odmowa dostępu do pliku lub folderu.','Access to file or folder denied.'],
 filesystem_error:['Błąd systemu plików.','Filesystem error.'],
 file_missing:['Plik nie jest dostępny.','File is unavailable.'],
 explicit_scope_required:['Wskaż konkretne katalogi, nie całą bibliotekę.','Choose explicit folders, not the entire library.'],
 invalid_organization_settings:['Nieprawidłowe ustawienia Organizatora.','Invalid Organizer settings.'],
 plan_not_ready:['Pozycja nie jest gotowa do zapisania.','Plan is not ready to write.'],
 plan_not_found:['Podgląd nie istnieje. Przygotuj go ponownie.','Preview not found. Prepare it again.'],
 organization_error:['Nie udało się przygotować bezpiecznego planu.','Unable to prepare a safe plan.'],
 empty_name:['Po podstawieniu metadanych nazwa jest pusta.','Name is empty after metadata substitution.'],
 name_too_long:['Nazwa jest zbyt długa.','Name is too long.'],
 path_too_long:['Ścieżka jest zbyt długa.','Path is too long.'],
 cross_directory_move:['Przeniesienie do innego katalogu jest niedozwolone.','Cross-directory move is not allowed.'],
 rename_no_replace_unavailable:['System plików nie pozwala bezpiecznie zmieniać nazw bez nadpisywania.','Filesystem does not support safe no-replace renames.']
};
function organizerError(error:any,lang:string){
 const key=String(error?.message||error||'organization_error');
 return organizerErrors[key]?.[lang==='pl'?0:1]||errorText(error,lang)
}
const detailReasons:Record<string,[string,string]>={
 missing_template_fields:['Brak pól szablonu','Missing template fields'],
 missing_field:['Brak pola','Missing field'],
 conflicting_field:['Sprzeczne wartości pola','Conflicting values of field'],
 invalid_year:['Nieprawidłowy rok w polu','Invalid year in field'],
 disc_numbering:['Niepełna lub sprzeczna numeracja płyt','Incomplete or conflicting disc numbering'],
 disc_folder_conflict:['Numer płyty nie zgadza się z folderem','Disc number conflicts with folder'],
 duplicate_tracks:['Powtarzające się numery ścieżek na płycie','Duplicate track numbers on disc'],
 track_numbering_gap:['Brakujące numery ścieżek na płycie','Missing track numbers on disc'],
 tracktotal_conflict:['Liczba ścieżek niezgodna z tagiem na płycie','Track count conflicts with tag on disc'],
 entry_name:['Nazwa pliku','Entry name']
};
export function planError(row:Row,lang:string){
 const key=String(row.error||'');
 if(key==='stale_plan'&&row.state==='applied')return tr(lang,'Dane zapisanej operacji nie odpowiadają aktualnym plikom. Cofanie zablokowane; sprawdź historię zmian i pliki.','Saved operation no longer matches current files. Undo is blocked; review change history and files.');
 const base=organizerError(row.error,lang), detail=row.error_detail;
 const reason=detailReasons[String(detail?.reason)]?.[lang==='pl'?0:1];
 return reason?base+' '+reason+(detail.field?': '+String(detail.field):'.'):base;
}
export const validExcluded=(path:string,roots:string[])=>!roots.includes(path)&&roots.some(root=>path.startsWith(root+'/'));
function OrganizerScopePicker({api,lang,roots,excluded,onRoots,onExcluded,disabled=false}:{api:Api,lang:string,roots:string[],excluded:string[],onRoots:(v:string[])=>void,onExcluded:(v:string[])=>void,disabled?:boolean}){
 const l=(a:string,b:string)=>tr(lang,a,b);
 const [mode,setMode]=useState<'allow'|'exclude'>('allow'),[open,setOpen]=useState(false),[scope,setScope]=useState(''),[page,setPage]=useState(1),[size,setSize]=usePageSize('rename-folders',25),[data,setData]=useState<Row|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const values=mode==='allow'?roots:excluded, change=mode==='allow'?onRoots:onExcluded;
 const selectable=(path:string)=>!!path&&(mode==='allow'?!excluded.includes(path):validExcluded(path,roots));
 const invalid=excluded.filter(path=>!validExcluded(path,roots));
 useEffect(()=>{if(!open)return;let active=true;setBusy(true);setError('');setData(null);
  api('/organizer/folders?'+new URLSearchParams({scope,page:String(page),limit:String(size)})).then(r=>{if(active)setData(r)}).catch(e=>{if(active)setError(organizerError(e,lang))}).finally(()=>{if(active)setBusy(false)});return()=>{active=false}
 },[open,scope,page,size,lang]);
 function navigate(next:string){setScope(next);setPage(1)}
 function toggle(path:string){
  if(disabled)return;
  if(values.includes(path)){change(values.filter(x=>x!==path));return}
  if(!selectable(path))return;
  change([...values,path])
 }
 function chip(path:string,kind:'allow'|'exclude'){
  const bad=kind==='exclude'&&!validExcluded(path,roots);
  return <span className={'path-pill organizer-folder-chip '+kind+(bad?' invalid':'')} key={path}><Folder size={15}/><span className="path">{path}</span><button aria-label={l('Usuń ','Remove ')+path} disabled={disabled} className="square plain" type="button" onClick={()=>kind==='allow'?onRoots(roots.filter(v=>v!==path)):onExcluded(excluded.filter(v=>v!==path))}><X size={14}/></button>{bad&&<small className="warn">{l('Poza zakresem','Outside scope')}</small>}</span>
 }
 return <div className="folder-control organizer-picker">
  <div className="flex between wrap"><strong>{l('Zakres porządkowania','Rename scope')}</strong><button type="button" disabled={disabled} onClick={()=>setOpen(!open)}><Folder size={17}/>{open?l('Zamknij wybór','Close browser'):l('Wybierz folder','Choose folder')}</button></div>
  <div className="organizer-scope-mode" role="group" aria-label={l('Tryb wyboru katalogów','Folder selection mode')}>
   <button type="button" className={'allow'+(mode==='allow'?' active':'')} aria-pressed={mode==='allow'} disabled={disabled} onClick={()=>setMode('allow')}><Check size={16}/>{l('Dozwolone','Allowed')}</button>
   <button type="button" className={'exclude'+(mode==='exclude'?' active':'')} aria-pressed={mode==='exclude'} disabled={disabled} onClick={()=>setMode('exclude')}><X size={16}/>{l('Wykluczone','Excluded')}</button>
  </div>
  <div className="organizer-selection-list"><strong>{l('Dozwolone foldery','Allowed folders')} ({roots.length})</strong><div className="folder-picks">{roots.map(path=>chip(path,'allow'))}{!roots.length&&<p className="small muted">{l('Nie wybrano katalogów.','No folders selected.')}</p>}</div></div>
  <div className="organizer-selection-list"><strong>{l('Wykluczone podfoldery','Excluded subfolders')} ({excluded.length})</strong><div className="folder-picks">{excluded.map(path=>chip(path,'exclude'))}{!excluded.length&&<p className="small muted">{l('Nie wybrano katalogów.','No folders selected.')}</p>}</div></div>
  {!!invalid.length&&<p className="bad small" role="alert">{organizerError('exclusion_outside_scope',lang)} {l('Niezgodne zaznaczenia pozostają widoczne do ręcznej korekty.','Invalid selections remain visible for manual correction.')}</p>}
  {mode==='exclude'&&<p className="notice small">{l('Wyklucz tylko podfoldery dozwolonych katalogów. Pozostałe katalogi już są pomijane.','Exclude only child folders of allowed roots. All other folders are already skipped.')}</p>}
  {open&&<div className="folder-browser"><div className="flex between wrap"><span className="path">/music{scope?'/'+scope:''}</span><button type="button" disabled={!scope} onClick={()=>navigate(scope.split('/').slice(0,-1).join('/'))}><FolderUp size={16}/>{l('Poziom wyżej','Up one level')}</button></div>
   {error&&<p role="alert" className="bad">{error}</p>}{busy&&<p className="muted">{l('Ładowanie…','Loading…')}</p>}
   <div className="folder-items">{(data?.items||[]).map((row:Row)=>{
    const path=String(row.path), allowed=roots.includes(path), blocked=excluded.includes(path), selected=values.includes(path), allowedHere=selectable(path);
    return <div className={'folder-item organizer-folder-row'+(selected?' selected':'')} key={path}>
     <input type="checkbox" checked={selected} disabled={disabled||(!selected&&!allowedHere)} aria-label={(mode==='allow'?l('Dozwolony: ','Allowed: '):l('Wykluczony: ','Excluded: '))+path} onChange={()=>toggle(path)}/>
     <button type="button" className="organizer-folder-open" onClick={()=>navigate(path)}><Folder size={18}/><span className="path">{row.name}</span><ChevronRight size={16}/></button>
     {allowed&&<span className="tag good">{l('Dozwolony','Allowed')}</span>}{blocked&&<span className="tag warn">{l('Wykluczony','Excluded')}</span>}
    </div>
   })}{data&&!data.items?.length&&<p className="small muted">{l('Brak podfolderów','No subfolders')}</p>}</div>
   {data&&<Pager page={page} size={size} total={data.total||0} onPage={setPage} onSize={n=>{setSize(n);setPage(1)}} lang={lang} busy={busy}/>}
   <button type="button" className="primary" disabled={!selectable(scope)||values.includes(scope)||busy||!!error||disabled} onClick={()=>toggle(scope)}><Plus size={17}/>{l('Dodaj bieżący katalog','Add current folder')}</button>
   {!!scope&&!selectable(scope)&&<p className="small warn">{mode==='exclude'?l('Ten katalog nie jest podfolderem wybranego zakresu dozwolonego.','This folder is not a child of an allowed root.'):l('Usuń najpierw wykluczenie tego katalogu.','Remove this folder’s exclusion first.')}</p>}
  </div>}
 </div>
}
function PlanTable({items,lang,selected,onToggle,onAll,history=false,busy=false,sort,direction,onSort}:{items:Row[],lang:string,selected:string[],onToggle:(id:string)=>void,onAll:(ids:string[])=>void,history?:boolean,busy?:boolean,sort:string,direction:Direction,onSort:(key:string)=>void}){
 const l=(a:string,b:string)=>tr(lang,a,b),possible=items.filter(row=>row.state===(history?'applied':'ready')).map(row=>row.id);
 const skipped=items.filter(row=>row.state==='skipped').length,unchanged=items.filter(row=>row.state==='unchanged').length;
 const sortColumns=[['folder',l('Katalog','Folder')],['title',l('Album','Album')],['artist',l('Wykonawca','Artist')],['file_changes',l('Zmiany plików','File changes')],['indexed_files',l('Pliki w indeksie','Indexed files')],['state',l('Stan','State')],[history?'created':'recent',history?l('Data','Date'):l('Ostatnie dopasowanie','Recent match')]];
 return <>
  <div className="flex wrap" role="group" aria-label={l('Sortowanie wyników','Sort results')}>{sortColumns.map(([key,label])=><button type="button" disabled={busy} key={key} className={'sorthead '+(sort===key?'selected-sort':'')} aria-pressed={sort===key} onClick={()=>onSort(key)}>{label} {sort===key?(direction==='asc'?'↑':'↓'):'↕'}</button>)}</div>
  {!!items.length&&<div className="organizer-selected-count flex wrap" role="status"><span className="tag good">{history?l('Do cofnięcia na stronie','Undo eligible on page'):l('Gotowe na stronie','Ready on page')}: {possible.length} / {items.length}</span>{!history&&<><span className="tag muted">{l('Pominięto','Skipped')}: {skipped}</span><span className="tag muted">{l('Bez zmian','Unchanged')}: {unchanged}</span></>}</div>}
  {!history&&!!items.length&&!possible.length&&<p className="notice small">{l('Na tej stronie nie ma pozycji gotowych do zmiany nazwy. Powód znajduje się przy każdej pozycji.','No plans on this page are ready to rename. See the reason next to each item.')}</p>}
  {!!possible.length&&<label className="flex organizer-select-page"><input type="checkbox" aria-label={l('Zaznacz wszystkie na stronie','Select all on page')} disabled={busy} checked={possible.every(id=>selected.includes(id))} onChange={e=>onAll(e.target.checked?possible:[])}/>{l('Zaznacz gotowe na stronie','Select eligible on page')}</label>}
  <div className="tablewrap"><table className="responsive rename-table"><thead><tr><th></th><SortHead label={l('Album / katalog','Album / folder')} column="folder" sort={sort} direction={direction} onSort={onSort}/><SortHead label={l('Planowane lub wykonane zmiany plików','Planned or completed file changes')} column="file_changes" sort={sort} direction={direction} onSort={onSort}/><SortHead label={l('Stan','State')} column="state" sort={sort} direction={direction} onSort={onSort}/><SortHead label={history?l('Data','Date'):l('Ostatnie dopasowanie','Recent match')} column={history?'created':'recent'} sort={sort} direction={direction} onSort={onSort}/></tr></thead><tbody>{items.map(row=>{
   const files=(row.files||[]) as Row[], changed=files.filter(f=>f.before!==f.after), canSelect=possible.includes(row.id);
   return <tr key={row.id}><td data-label={l('Wybór','Selection')}><input type="checkbox" disabled={busy||!canSelect} title={history&&!canSelect?l('Cofanie dotyczy tylko wykonanych operacji.','Only completed renames can be undone.'):undefined} checked={selected.includes(row.id)} aria-label={l('Zaznacz album ','Select album ')+String(row.album_id)} aria-describedby={'organizer-state-'+(history?'history-':'preview-')+row.id} onChange={()=>onToggle(row.id)}/></td>
   <td data-label={l('Album / katalog','Album / folder')}><div><strong>{row.album_title||l('Album','Album')+' #'+row.album_id}</strong>{row.album_artist&&<div className="muted small">{row.album_artist}</div>}</div><div className="small muted">{row.recording_only?l('Pojedynczy utwór','Individual recording'):l('Grupa albumowa','Album group')} · #{row.album_id} · {row.source==='tags'?l('Istniejące tagi','Existing tags'):l('Nowe dopasowania','Matched metadata')}</div><div className="path muted">{row.folder_before||'—'}</div><div className="path good">{row.folder_after&&row.folder_after!==row.folder_before?'→ '+row.folder_after:''}</div></td>
   <td data-label={l('Zmiany plików','File changes')}>{changed.length?<details><summary>{changed.length} {l('zmian plików','file changes')}</summary>{changed.map((f:Row,i:number)=><div className="report-diff" key={i}><span className="path muted">{f.before}</span><span className="path good">→ {f.after}</span></div>)}</details>:<span className="muted">{l('0 zmian plików','0 file changes')}</span>}<p className="small muted">{l('Pliki w indeksie','Indexed files')}: {row.indexed_files??files.length}</p></td>
   <td data-label={l('Stan','State')} className="rename-plan-state" id={'organizer-state-'+(history?'history-':'preview-')+row.id}><span className={'tag '+(history&&row.state==='ready'?'muted':tone(row.state))}>{history&&row.state==='ready'?l('Niewykonany podgląd','Unapplied preview'):stateName(row.state,lang)}</span>{row.error&&<p className="small warn">{planError(row,lang)}</p>}{row.state==='unchanged'&&!row.error&&<p className="small muted">{l('Nazwy są już zgodne z szablonem.','Names already match the template.')}</p>}</td><td data-label={history?l('Data','Date'):l('Ostatnie dopasowanie','Recent match')}>{history?formatTime(row.created,lang):row.matched_at?formatTime(row.matched_at,lang):'—'}</td></tr>
  })}</tbody></table></div>{!items.length&&<p className="muted small">{l('Brak wyników','No results')}</p>}
 </>
}

export function OrganizerPanel({api,lang,writeEnabled}:{api:Api,lang:string,writeEnabled:boolean}){
 const l=(a:string,b:string)=>tr(lang,a,b),[draft,setDraft]=useState<Row|null>(null),[saved,setSaved]=useState<Row|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
 const [preview,setPreview]=useState<Row|null>(null),[previewPage,setPreviewPage]=useState(1),[previewSize,setPreviewSize]=usePageSize('rename-preview',25),[scope,setScope]=useState(''),[source,setSource]=useState<'matched'|'tags'>(()=>{try{return localStorage.getItem('spd-organizer-source')==='tags'?'tags':'matched'}catch{return 'matched'}}),[selected,setSelected]=useState<string[]>([]);
 const [tab,setTab]=useState<'work'|'settings'|'history'>('work');
 const [history,setHistory]=useState<Row|null>(null),[historyPage,setHistoryPage]=useState(1),[historySize,setHistorySize]=usePageSize('rename-history',25),[historySelected,setHistorySelected]=useState<string[]>([]);
 const [previewSort,previewDirection,setPreviewSort]=useTableSort('rename-preview-v2',['folder','title','artist','file_changes','indexed_files','state','recent'],'recent','desc');
 const [matchedOnly,setMatchedOnly]=useState(true);
 const [historyState,setHistoryState]=useState('applied');
 const [historySort,historyDirection,setHistorySort]=useTableSort('rename-history',['created','folder','title','artist','state','file_changes','indexed_files'],'created','desc');
 const settingsLoad=()=>api('/organizer/settings').then(r=>{setDraft({...r});setSaved({...r});setError('');try{const remembered=localStorage.getItem('spd-organizer-scope')||'';setScope(r.roots?.includes(remembered)?remembered:'')}catch{}}).catch(e=>setError(organizerError(e,lang)));
 useEffect(()=>{settingsLoad()},[]);
 useEffect(()=>{if(tab!=='history')return;let alive=true,pending=false;setHistory(null);const load=async()=>{if(pending)return;pending=true;try{const r=await api('/organizer/history?'+new URLSearchParams({page:String(historyPage),limit:String(historySize),sort:historySort,direction:historyDirection,state:historyState}));if(alive)setHistory(r)}catch(e){if(alive)setError(organizerError(e,lang))}finally{pending=false}};void load();const timer=setInterval(load,5000);return()=>{alive=false;clearInterval(timer)}},[tab,historyPage,historySize,historySort,historyDirection,historyState,lang]);
 const dirty=!!draft&&!!saved&&JSON.stringify(draft)!==JSON.stringify(saved);
 const invalidExclusions=!!draft&&(draft.excluded||[]).some((path:string)=>!validExcluded(path,draft.roots||[]));
 function patch(key:string,value:any){if(busy)return;setPreviewError('');setDraft(s=>s?{...s,[key]:value}:s);setMessage('');setPreview(null);setSelected([])}
 async function save(){
  if(!draft)return;
  if(invalidExclusions){setError(organizerError('exclusion_outside_scope',lang));return}
  setBusy(true);setError('');setMessage('');
  try{const r=await api('/organizer/settings',Object.fromEntries(['roots','excluded','rename_folders','rename_files','folder_template','file_template'].map(k=>[k,draft[k]])));setDraft({...r});setSaved({...r});setPreview(null);setSelected([]);const nextScope=r.roots?.includes(scope)?scope:'';setScope(nextScope);try{localStorage.setItem('spd-organizer-scope',nextScope)}catch{};setTab('work');setMessage(l('Ustawienia zapisane.','Settings saved.'))}catch(e){setError(organizerError(e,lang))}finally{setBusy(false)}
 }
 // Full-file verification can take considerable time on large or network libraries.
 // Request small consecutive batches, expose progress/results immediately, and
 // never authorize a partially received or stale preview.
 const [previewProgress,setPreviewProgress]=useState<{done:number,total:number}|null>(null),[previewError,setPreviewError]=useState('');
 const requestGeneration=React.useRef(0);
 useEffect(()=>()=>{requestGeneration.current++},[]);
 async function buildPreview(page:number,size=previewSize,direction=previewDirection,column=previewSort){
  if(busy||!saved||dirty||invalidExclusions||!saved.roots?.length||!(saved.rename_files||saved.rename_folders))return;
  const generation=++requestGeneration.current;
  setBusy(true);setError('');setPreviewError('');setMessage('');setSelected([]);setPreview(null);setPreviewPage(page);
  setPreviewProgress({done:0,total:size});
  try{
   const batchSize=['state','file_changes','title','artist'].includes(column)?size:5, items:Row[]=[];let total:number|undefined;
   for(let offset=0;offset<size;offset+=batchSize){
    const request={scope,page:(page-1)*size/batchSize+offset/batchSize+1,limit:batchSize,sort:column,direction,source,matched_only:source==='matched'&&matchedOnly};
    let part=await api('/organizer/preview',request);
    while(part.sorting){
     if(generation!==requestGeneration.current)return;
     setPreviewProgress({done:part.done,total:part.total});
     await new Promise(resolve=>setTimeout(resolve,1500));
     if(generation!==requestGeneration.current)return;
     part=await api('/organizer/preview',request);
    }
    if(generation!==requestGeneration.current)return;
    if(total!==undefined&&total!==part.total)throw Error('preview_changed');
    total=part.total;items.push(...(part.items||[]));
    if(new Set(items.map(item=>item.album_id)).size!==items.length)throw Error('preview_changed');
    const target=Math.min(size,Math.max(0,total!-(page-1)*size));
    setPreview({items:[...items],total,page,limit:size,source});
    setPreviewProgress({done:items.length,total:target});
    if(items.length>=target||part.items?.length<batchSize)break;
   }
  }catch(e){if(generation===requestGeneration.current){setPreview(null);setSelected([]);setPreviewError(organizerError(e,lang))}}finally{if(generation===requestGeneration.current){setPreviewProgress(null);setBusy(false)}}
 }
 async function write(kind:'apply'|'undo'){
  const picked=kind==='apply'?selected:historySelected;
  if(!picked.length||!writeEnabled||saved?.write_enabled===false||busy||invalidExclusions)return;
  if(kind==='apply'&&(dirty||!preview||previewProgress||preview.source!==source||picked.some(id=>!preview.items?.some((row:Row)=>row.id===id&&row.state==='ready'))))return;
  if(kind==='undo'&&(!history||picked.some(id=>!history.items?.some((row:Row)=>row.id===id&&row.state==='applied'))))return;
  if(!window.confirm(kind==='apply'?l('Uruchomić porządkowanie '+picked.length+' wybranych albumów zgodnie z gotowym podglądem? Nazwy plików i folderów mogą się zmienić.','Run organizing for '+picked.length+' selected albums according to the completed preview? File and folder names may change.'):l('Cofnij wybrane zmiany nazw?','Undo the selected renames?')))return;
  setBusy(true);setError('');setMessage('');
  try{const r=await api('/organizer/'+kind,{confirmed:true,plan_ids:picked});setSelected([]);setHistorySelected([]);setPreview(null);setMessage(l('Zadanie dodane do kolejki','Job queued')+' #'+r.job_id)}catch(e){setError(organizerError(e,lang))}finally{setBusy(false)}
 }
 if(!draft)return <article className="panel"><p className={error?'bad':'muted'}>{error||l('Ładowanie…','Loading…')}</p><button onClick={settingsLoad}>{l('Ponów','Retry')}</button></article>;
 const sample=draft.sample_values||{},tokens=draft.tokens||{},effectiveWrite=writeEnabled&&saved?.write_enabled!==false,writeReason=saved?.write_capability?.reason;
 const canPreview=!busy&&!dirty&&!invalidExclusions&&!!saved?.roots?.length&&!!(saved.rename_folders||saved.rename_files);
 const chooseTab=(next:'work'|'settings'|'history')=>{if(busy)return;setTab(next);setError('');if(next!=='history')setHistorySelected([])};
 return <>
  <div className="tabs organizer-tabs" role="group" aria-label={l('Organizacja biblioteki','Library organizer')}>
   <button type="button" className={tab==='work'?'active':''} aria-pressed={tab==='work'} disabled={busy} onClick={()=>chooseTab('work')}><FolderOpen size={19}/>{l('Porządkowanie','Organize')}</button>
   <button type="button" className={tab==='settings'?'active':''} aria-pressed={tab==='settings'} disabled={busy} onClick={()=>chooseTab('settings')}><Settings size={19}/>{l('Ustawienia porządkowania','Organizer settings')}{dirty?' •':''}</button>
   <button type="button" className={tab==='history'?'active':''} aria-pressed={tab==='history'} disabled={busy} onClick={()=>chooseTab('history')}><History size={19}/>{l('Historia i cofanie','History and Undo')}</button>
  </div>
  {message&&<p className="notice good" role="status">{message}</p>}
  {error&&<p className="notice bad" role="alert">{error}</p>}
  {tab==='work'&&<>
  <article className="panel organizer-workflow"><div className="panelhead"><h2 className="job-heading"><FolderOpen size={23}/>{l('Podgląd operacji','Rename preview')}</h2><span className={'tag '+(effectiveWrite?'warn':'good')}>{effectiveWrite?l('Zapis dostępny','Writes available'):l('Tylko odczyt','Read only')}</span></div>
    <ol className="organizer-steps" aria-label={l("Kolejność porządkowania","Organizer steps")}><li>{l("Wybierz źródło i zakres","Choose source and scope")}</li><li>{l("Przygotuj podgląd","Prepare preview")}</li><li>{l("Zaznacz pozycje i uruchom","Select entries and run")}</li></ol><div className="organizer-work-controls"><label>{l('Źródło metadanych','Metadata source')}<select aria-label={l('Źródło metadanych','Metadata source')} value={source} disabled={busy} onChange={e=>{const value=e.target.value as 'matched'|'tags';setSource(value);try{localStorage.setItem('spd-organizer-source',value)}catch{};setPreviewError('');setPreview(null);setSelected([]);setPreviewPage(1)}}><option value="matched">{l('Nowe dopasowania','Matched metadata')}</option><option value="tags">{l('Istniejące tagi','Existing tags')}</option></select></label><label>{l('Zakres','Scope')}<select aria-label={l('Zakres','Scope')} value={scope} disabled={busy} onChange={e=>{const value=e.target.value;setScope(value);try{localStorage.setItem('spd-organizer-scope',value)}catch{};setPreviewError('');setPreview(null);setSelected([]);setPreviewPage(1)}}><option value="">{l('Wszystkie dozwolone katalogi','All allowed folders')}</option>{(saved?.roots||[]).map((path:string)=><option key={path}>{path}</option>)}</select></label>{!preview&&<label>{l('Wierszy na stronę','Rows per page')}<select value={previewSize} disabled={busy} onChange={e=>setPreviewSize(+e.target.value)} aria-label={l('Wierszy podglądu na stronę','Preview rows per page')}>{[10,25,50,100,200].map(n=><option key={n}>{n}</option>)}</select></label>}</div>
    {source==='matched'&&<Toggle label={l('Tylko rozpoznane i zapisane albumy','Only matched and applied albums')} checked={matchedOnly} disabled={busy} onChange={v=>{setMatchedOnly(v);setPreview(null);setSelected([]);setPreviewPage(1)}}/>}<p className="small muted">{l('Sortowanie według albumu, wykonawcy, stanu lub liczby zmian weryfikuje cały wybrany zakres w tle.','Sorting by album, artist, outcome or change count verifies the entire selected scope in the background.')}</p><div className="organizer-work-action"><button className="primary" disabled={!canPreview} onClick={()=>buildPreview(1)}><RefreshCw size={18}/>{l('Przygotuj podgląd','Prepare preview')}</button><span className="small muted">{l('Katalogi dozwolone','Allowed folders')}: {saved?.roots?.length||0} · {l('Wykluczenia','Exclusions')}: {saved?.excluded?.length||0}</span></div>
    {!canPreview&&!busy&&<div className="notice warn organizer-guard"><span>{dirty?l('Najpierw zapisz zmiany ustawień.','Save settings before preparing a preview.'):invalidExclusions?l('Popraw wykluczenia w ustawieniach.','Correct exclusions in settings.'):!saved?.roots?.length?l('Najpierw wybierz katalogi dozwolone w ustawieniach.','Choose allowed folders in settings first.'):l('Włącz przynajmniej jedną opcję zmiany nazw w ustawieniach.','Enable at least one rename option in settings.')}</span><button onClick={()=>setTab('settings')}><Settings size={17}/>{l('Ustaw zakres','Configure scope')}</button></div>}
    {!effectiveWrite&&<p className="notice warn">{l('Podgląd jest dostępny. Uruchomienie wymaga zapisu do biblioteki.','Preview is available. Running requires library write access.')}{writeReason&&writeReason!=='write_available'?' '+organizerError(writeReason,lang):''}</p>}
    {source==='tags'&&<p className="notice">{l('Używa wyłącznie istniejących tagów zapisanych w plikach. Bez MusicBrainz i bez zapisu tagów. Niejednoznaczne, niepełne lub mieszane albumy są pomijane.','Uses only existing embedded file tags, without MusicBrainz or tag writes. Ambiguous, incomplete or mixed albums are skipped.')}</p>}
    {previewProgress&&<div className="notice" role="status"><strong>{l('Przygotowywanie podglądu','Preparing preview')}… {previewProgress.done} / {previewProgress.total}</strong><p className="small muted">{l('Sprawdzanie plików i istniejących metadanych. Wyniki pojawiają się partiami; potwierdzenie będzie dostępne po zakończeniu bieżącej strony.','Verifying files and metadata. Results appear in batches; confirmation becomes available when the current page is complete.')}</p><div className="organizer-preview-controls"><progress value={previewProgress.done} max={Math.max(1,previewProgress.total)}/><button type="button" onClick={()=>{requestGeneration.current++;setPreviewProgress(null);setBusy(false);setPreview(null);setSelected([]);void api('/organizer/preview/cancel-sort',{}).catch(()=>{})}}>{l('Przerwij podgląd','Cancel preview')}</button></div></div>}
    {previewError&&<p className="bad" role="alert">{previewError}</p>}
    <p className="notice">{l('Podgląd niczego nie zmienia. Dopiero potwierdzenie wybranych pozycji zleca zapis. Nie ma automatycznego kasowania ani nadpisania.' ,'Preview changes nothing. Only confirming selected plans queues writes. No automatic deletion or overwrite.')}</p>
    {!preview&&!previewProgress&&<div className="organizer-ready"><p className="muted small">{l('Najpierw przygotuj podgląd, potem zaznacz gotowe pozycje.','Prepare a preview first, then select ready entries.')}</p><button className="primary" disabled><Play size={18}/>{l('Uruchom porządkowanie','Run organizer')}</button></div>}
    {preview&&<><PlanTable busy={busy} sort={previewSort} direction={previewDirection} onSort={key=>{if(busy)return;const direction=key===previewSort&&previewDirection==='asc'?'desc':key==='recent'&&previewSort!==key?'desc':'asc';setPreviewSort(key,direction);void buildPreview(1,previewSize,direction,key)}} items={preview.items||[]} lang={lang} selected={selected} onToggle={id=>setSelected(s=>s.includes(id)?s.filter(x=>x!==id):[...s,id])} onAll={setSelected}/><Pager page={previewPage} size={previewSize} total={preview.total||0} onPage={n=>buildPreview(n)} onSize={n=>{if(busy)return;setPreviewSize(n);buildPreview(1,n)}} lang={lang} busy={busy}/><div className="applybar"><span>{l('Wybrano','Selected')}: {selected.length}</span><button className="primary" disabled={!selected.length||busy||dirty||invalidExclusions||!effectiveWrite||!!previewProgress} onClick={()=>write('apply')}><Play size={18}/>{l('Uruchom porządkowanie','Run organizer')}</button></div></>}
  </article>

  </>}
  {tab==='settings'&&<>
  <article className="panel"><div className="panelhead"><h2 className="job-heading"><FolderOpen size={24}/>{l('Katalogi i zakres zmian','Folders and rename scope')}</h2><span className={'tag '+(effectiveWrite?'warn':'good')}>{effectiveWrite?l('Zapis dostępny','Writes available'):l('Tylko odczyt','Read only')}</span></div>
   {!effectiveWrite&&writeReason&&writeReason!=='write_available'&&<p className="notice warn">{organizerError(writeReason,lang)}</p>}
   <p className="notice">{l('Zmiana nazw działa wyłącznie w wybranych folderach. W szczególności nie wybieraj katalogu składanek. Pusta lista oznacza brak zmiany nazw, nie całą bibliotekę.','Renaming works only in the selected folders. Exclude compilations. An empty list means no rename operation, not the entire library.')}</p>
   <OrganizerScopePicker api={api} lang={lang} roots={draft.roots||[]} excluded={draft.excluded||[]} onRoots={v=>patch('roots',v)} onExcluded={v=>patch('excluded',v)} disabled={busy}/>
   <p className="notice small">{l('Te katalogi dotyczą ręcznego porządkowania. Automatyczne porządkowanie ma własny zakres w Automatyzacji, ale korzysta z tych samych szablonów nazw.','These folders apply to manual organizing. Automatic organizing has its own scope in Automation but uses the same name templates.')}</p>
   <Toggle label={l('Zmieniaj nazwy katalogów albumów','Rename album folders')} checked={draft.rename_folders} onChange={v=>patch('rename_folders',v)}/>
   <Toggle label={l('Zmieniaj nazwy plików utworów','Rename track files')} checked={draft.rename_files} onChange={v=>patch('rename_files',v)}/>
  </article>
  <div className="settings-grid sectiongap"><article className="panel"><h2>{l('Szablon katalogu albumu','Album folder template')}</h2><TemplateEditor lang={lang} label={l('Nazwa folderu','Folder name')} value={draft.folder_template} onChange={v=>patch('folder_template',v)} tokens={tokens.folder||[]} reset={()=>patch('folder_template',defaults.folder_template)} examples={[{label:l('Przykład (fikcyjne dane)','Example (sample data)'),value:templateExample(draft.folder_template,sample.folder||{})}]}/></article>
   <article className="panel"><h2>{l('Szablon nazwy pliku','Track filename template')}</h2><TemplateEditor lang={lang} label={l('Nazwa pliku bez rozszerzenia','Filename without extension')} value={draft.file_template} onChange={v=>patch('file_template',v)} tokens={tokens.file||[]} reset={()=>patch('file_template',defaults.file_template)} examples={[{label:l('Przykład · jeden dysk','Example · single disc'),value:templateExample(draft.file_template,sample.file_single||{},'.flac')},{label:l('Przykład · wiele płyt i gość','Example · multi-disc and guest'),value:templateExample(draft.file_template,sample.file_multi||{},'.flac')}]}/></article></div>
  <article className="panel sectiongap"><div className="flex wrap"><button className="primary" disabled={busy||invalidExclusions} onClick={save}><Save size={18}/>{l('Zapisz ustawienia','Save settings')}</button>{dirty&&<button disabled={busy} onClick={()=>setDraft({...saved})}>{l('Porzuć zmiany','Discard changes')}</button>}</div></article>

  </>}
  {tab==='history'&&<>
  <article className="panel sectiongap"><div className="panelhead"><h2 className="job-heading"><History size={22}/>{l('Historia organizacji i cofanie','Rename history and Undo')}</h2><label>{l('Stan','State')} <select value={historyState} disabled={busy} onChange={e=>{setHistoryState(e.target.value);setHistoryPage(1);setHistorySelected([])}}><option value="applied">{l('Wykonane (do cofnięcia)','Applied (undo eligible)')}</option><option value="all">{l('Wszystkie','All')}</option>{['undone','ready','skipped','unchanged','failed','conflict'].map(state=><option key={state} value={state}>{stateName(state,lang)}</option>)}</select></label></div>
   {!history&&<p className="emptymsg">{l('Ładowanie historii…','Loading history…')}</p>}{history&&<><p className="notice small">{l('To historia podglądów i wykonanych operacji. Tutaj można tylko cofać wykonane zmiany. Aby wykonać zmianę nazw, przygotuj podgląd w zakładce Porządkowanie i zaznacz gotowe pozycje.','This is the history of previews and completed operations. Only completed renames can be undone here. To rename, open Organize, prepare a preview and select ready entries.')}</p><PlanTable busy={busy} sort={historySort} direction={historyDirection} onSort={key=>{if(busy)return;setHistoryPage(1);setHistorySelected([]);setHistorySort(key,key===historySort&&historyDirection==='asc'?'desc':'asc')}} items={history.items||[]} history lang={lang} selected={historySelected} onToggle={id=>setHistorySelected(s=>s.includes(id)?s.filter(x=>x!==id):[...s,id])} onAll={setHistorySelected}/><Pager page={historyPage} size={historySize} total={history.total||0} onPage={n=>{setHistoryPage(n);setHistorySelected([])}} onSize={n=>{setHistorySize(n);setHistoryPage(1);setHistorySelected([])}} lang={lang}/><button type="button" disabled={!effectiveWrite||busy||invalidExclusions||!historySelected.length} onClick={()=>write('undo')}><History size={18}/>{l('Cofnij wybrane','Undo selected')}</button></>}
  </article>

  </>}
 </>
}
