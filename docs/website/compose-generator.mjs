const quote=value=>JSON.stringify(String(value).replace(/\$/g,'$$$$'));
const ipv4=value=>/^\d{1,3}(\.\d{1,3}){3}$/.test(value)&&value.split('.').every(x=>Number(x)<=255&&String(Number(x))===x);
const validInt=(value,min,max)=>/^\d+$/.test(String(value))&&Number(value)>=min&&Number(value)<=max;
const aliasOk=value=>/^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$/.test(value);
function authorityOk(value){
 if(!value||value.length>512||/[^\x21-\x7e]|[\/?#@\\%*,]/.test(value))return false;
 if(value.startsWith('[')){
  if(!/^\[[0-9a-fA-F:.]+\](?::\d+)?$/.test(value))return false;
  try {const u=new URL('http://'+value);return !u.port||validInt(u.port,1,65535)}catch{return false}
 }
 const m=/^([A-Za-z0-9.-]+)(?::(\d+))?$/.exec(value);
 return !!m&&/^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*\.?$/.test(m[1])&&(!m[2]||validInt(m[2],1,65535));
}
function pathKey(value){
 if(typeof value!=='string'||value!==value.trim()||/[\x00-\x1f\x7f]/.test(value)||!(value.startsWith('/')||value.startsWith('./')||value.startsWith('../')))return null;
 const absolute=value.startsWith('/'), parts=[];
 for(const p of value.split('/')){
  if(!p||p==='.')continue;
  if(p==='..'){
    if(parts.length&&parts.at(-1)!=='..')parts.pop();
    else if(!absolute)parts.push(p);
  }else parts.push(p);
 }
 if(!parts.length||parts.every(x=>x==='..'))return null;
 return (absolute?'/':'./')+parts.join('/');
}
const overlap=(a,b)=>a===b||a.startsWith(b+'/')||b.startsWith(a+'/');
const fail=(key,field)=>({key,field});
export function generateCompose(input,image){
 const errors=[];
 if(!/^ghcr\.io\/spdpcbuild-dev\/spdsongtag-beta:\d+\.\d+\.\d+-beta(?:\.\d+)?$/.test(image))throw Error('Unsupported beta image');
 const data=pathKey(input.dataPath);
 if(!data)errors.push(fail('pathError','dataPath'));
 if(!ipv4(input.bindIp))errors.push(fail('bindError','bindIp'));
 if(!validInt(input.port,1,65535))errors.push(fail('portError','port'));
 for(const f of ['uid','gid'])if(!validInt(input[f],1,65535))errors.push(fail('idError',f));
 if(!input.timezone||input.timezone.length>100)errors.push(fail('tzError','timezone'));
 else try {new Intl.DateTimeFormat('en',{timeZone:input.timezone})}catch{errors.push(fail('tzError','timezone'))}
 const hosts=String(input.allowedHosts??'').split(',').map(x=>x.trim());
 if(hosts.some(x=>!authorityOk(x)))errors.push(fail('hostError','allowedHosts'));
 if(ipv4(input.bindIp)&&input.bindIp!=='0.0.0.0'&&!hosts.includes(input.bindIp))hosts.push(input.bindIp);
 const libs=Array.isArray(input.libraries)?input.libraries:[];
 if(!libs.length)errors.push(fail('required','libraries'));
 const seen=[], aliases=new Set();
 for(const [i,lib] of libs.entries()){
  const p=pathKey(lib.path);
  if(!p)errors.push(fail('pathError','libraryPath-'+i));
  else if((data&&overlap(data,p))||seen.some(x=>overlap(x,p)))errors.push(fail('duplicate','libraryPath-'+i));
  else seen.push(p);
  if(libs.length>1){
   if(!aliasOk(lib.alias)||aliases.has(lib.alias))errors.push(fail('aliasError','alias-'+i));
   else aliases.add(lib.alias);
  }
 }
 if(errors.length)return {errors,yaml:''};
 const bind=(source,target,ro)=>[
  '      - type: bind','        source: '+quote(source),'        target: '+quote(target),
  '        read_only: '+String(ro),'        bind:','          create_host_path: false'
 ];
 const yaml=[
  'name: spdsongtag','services:','  spdsongtag:','    image: '+quote(image),
  '    container_name: spdsongtag','    restart: unless-stopped','    pull_policy: always','    init: true',
  '    user: '+quote(Number(input.uid)+':'+Number(input.gid)),'    ports:',
  '      - '+quote(input.bindIp+':'+Number(input.port)+':8080'),
  '    environment:','      TZ: '+quote(input.timezone),
  '      SPDTAG_ALLOWED_HOSTS: '+quote([...new Set(hosts)].join(',')),
  '      SPDTAG_WRITE_ENABLED: '+quote(String(!!input.write)),
  '      SPDTAG_SECURE_COOKIE: '+quote(String(!!input.https)),
  '    volumes:',...bind(input.dataPath,'/data',false),
  ...libs.flatMap(lib=>bind(lib.path,libs.length===1?'/music':'/music/'+lib.alias,!input.write)),
  '    security_opt:','      - no-new-privileges:true','    cap_drop:','      - ALL',''
 ].join('\n');
 return {errors:[],yaml};
}
function init(form){
 const labels=JSON.parse(form.dataset.labels), image=form.dataset.image;
 const rows=form.querySelector('[data-compose-libraries]'), output=form.querySelector('[data-compose-output]');
 const status=form.querySelector('[data-compose-status]'), warning=form.querySelector('[data-compose-warning]');
 const field=k=>form.querySelector('[data-compose-field="'+k+'"]');
 const action=k=>form.querySelector('[data-compose-action="'+k+'"]');
 let aliasCounter=0;
 function row(path=''){
  const wrap=document.createElement('div');wrap.className='compose-library';
  const create=(caption,type,kind,value)=>{
    const label=document.createElement('label'), title=document.createElement('span'), input=document.createElement('input');
    title.textContent=caption;input.type=type;input.value=value;input.dataset.rowField=kind;input.autocomplete='off';
    label.append(title,input);return label;
  };
  const pathLabel=create(labels.libraryPath,'text','libraryPath',path);
  const aliasLabel=create(labels.alias,'text','alias','library-'+(++aliasCounter));aliasLabel.dataset.aliasField='';
  const remove=document.createElement('button');remove.type='button';remove.className='secondary compose-remove';remove.textContent=labels.remove;remove.dataset.removeLibrary='';
  remove.addEventListener('click',()=>{wrap.remove();update()});
  wrap.append(pathLabel,aliasLabel,remove);rows.append(wrap);
 }
 function update(){
  const children=[...rows.querySelectorAll('.compose-library')];
  for(const [i,r] of children.entries()){
   for(const kind of ['libraryPath','alias'])r.querySelector('[data-row-field="'+kind+'"]').dataset.composeField=kind+'-'+i;
   r.querySelector('[data-alias-field]').hidden=children.length===1;
   r.querySelector('[data-remove-library]').disabled=children.length===1;
  }
  const input={};
  for(const k of ['dataPath','bindIp','port','allowedHosts','uid','gid','timezone'])input[k]=field(k).value;
  input.write=field('write').checked;input.https=field('https').checked;
  input.libraries=children.map(r=>({path:r.querySelector('[data-row-field="libraryPath"]').value,alias:r.querySelector('[data-row-field="alias"]').value}));
  for(const node of form.querySelectorAll('[aria-invalid]'))node.removeAttribute('aria-invalid');
  const result=generateCompose(input,image);
  for(const e of result.errors)field(e.field)?.setAttribute('aria-invalid','true');
  warning.hidden=!input.write;
  output.value=result.yaml;
  action('copy').disabled=action('download').disabled=!!result.errors.length;
  status.textContent=result.errors.length?labels.invalid+' '+[...new Set(result.errors.map(x=>labels[x.key]))].join(' '):'';
 }
 row('./test-music');
 form.addEventListener('input',update);form.addEventListener('change',update);
 form.addEventListener('submit',e=>e.preventDefault());
 action('add').addEventListener('click',()=>{row('');update();rows.lastElementChild.querySelector('input').focus()});
 action('copy').addEventListener('click',async()=>{
  if(!output.value)return;
  try{await navigator.clipboard.writeText(output.value);status.textContent=labels.copied}
  catch{output.focus();output.select();try{if(document.execCommand('copy')){status.textContent=labels.copied;return}}catch{}status.textContent=labels.selected}
 });
 action('download').addEventListener('click',()=>{
  if(!output.value)return;const url=URL.createObjectURL(new Blob([output.value],{type:'text/yaml;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download='compose.yaml';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 });
 update();
}
if(typeof document!=='undefined')for(const form of document.querySelectorAll('[data-compose-generator]'))init(form);
