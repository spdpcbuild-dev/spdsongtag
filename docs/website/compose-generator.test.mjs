import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {generateCompose} from './compose-generator.mjs';
const image='ghcr.io/spdpcbuild-dev/spdsongtag-beta:0.7.6-beta.1';
const defaults={dataPath:'./data',bindIp:'127.0.0.1',port:'18787',allowedHosts:'localhost,127.0.0.1,[::1]',uid:'1000',gid:'1000',timezone:'Europe/Warsaw',libraries:[{path:'./test-music',alias:'library-1'}],write:false,https:false};
const sample={...defaults,dataPath:'/fixture/data',bindIp:'192.0.2.10',allowedHosts:'localhost,192.0.2.10,songtag.example.test',port:'18788',write:true,https:true,libraries:[{path:'/fixture/My Music: FLAC',alias:'flac'},{path:'/fixture/Albums $Archive',alias:'archive'}]};
test('safe defaults and single mount',()=>{
 const r=generateCompose(defaults,image);assert.deepEqual(r.errors,[]);
 assert.match(r.yaml,/target: "\/music"\n        read_only: true/);
 assert.match(r.yaml,/SPDTAG_WRITE_ENABLED: "false"/);
 assert.match(r.yaml,/ports:\n      - "127\.0\.0\.1:18787:8080"/);
 assert.match(r.yaml,/create_host_path: false/);
});
test('several libraries, aliases, literal paths and HTTPS/RW',()=>{
 const r=generateCompose(sample,image);assert.deepEqual(r.errors,[]);
 assert.match(r.yaml,/source: "\/fixture\/My Music: FLAC"\n        target: "\/music\/flac"\n        read_only: false/);
 assert.match(r.yaml,/source: "\/fixture\/Albums \$\$Archive"/);
 assert.match(r.yaml,/target: "\/music\/archive"/);assert.match(r.yaml,/SPDTAG_WRITE_ENABLED: "true"/);
 assert.match(r.yaml,/SPDTAG_SECURE_COOKIE: "true"/);
});
test('invalid and overlapping paths, aliases and values fail closed',()=>{
 for(const bad of [
  {...defaults,port:'65536'}, {...defaults,uid:'0'}, {...defaults,allowedHosts:'*'},
  {...defaults,allowedHosts:'https://example.test'}, {...defaults,bindIp:'999.1.1.1'},
  {...defaults,libraries:[]}, {...defaults,libraries:[{path:'/',alias:'root'}]},
  {...defaults,libraries:[{path:'./data/../data/music',alias:'music'}]},
  {...sample,libraries:[{path:'/fixture/A',alias:'same'},{path:'/fixture/B',alias:'same'}]},
  {...sample,libraries:[{path:'/fixture/A',alias:'../bad'},{path:'/fixture/B',alias:'good'}]},
  {...defaults,libraries:[{path:'path\nfoo: bar',alias:'bad'}]}
 ]){const r=generateCompose(bad,image);assert.ok(r.errors.length);assert.equal(r.yaml,'');}
});
test('generated YAML accepted by real Docker Compose config', {skip:process.env.SPDTAG_COMPOSE_TEST!=='1'},()=>{
 const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'spdsongtag-yaml-'));
 try{
  for(const [fixture,input] of [['single',defaults],['multi',sample]]){
   const f=path.join(tmp,fixture+'.yaml');fs.writeFileSync(f,generateCompose(input,image).yaml);
   const p=spawnSync('docker',['compose','-f',f,'config','--format','json'],{encoding:'utf8'});
   assert.equal(p.status,0,p.stderr);const s=JSON.parse(p.stdout).services.spdsongtag;
   assert.equal(s.image,image);assert.equal(s.environment.SPDTAG_WRITE_ENABLED,String(input.write));
   assert.equal(s.volumes.length,1+input.libraries.length);
   for(const [i,v] of s.volumes.entries()){
    if(!i){assert.equal(v.target,'/data');continue;}
    assert.equal(v.target,input.libraries.length===1?'/music':'/music/'+input.libraries[i-1].alias);
    assert.equal(Boolean(v.read_only),!input.write);
   }
   // Compose serializes literal-dollar strings back into interpolation-safe form.
   // Confirm the actual bind source via Docker inspect below.
   if(fixture==='multi')assert.equal(s.volumes[2].source,'/fixture/Albums $$Archive');
  }
  const actualInput={...sample,dataPath:path.join(tmp,'persist'),bindIp:'127.0.0.1',libraries:[{path:path.join(tmp,'My Music: FLAC'),alias:'flac'},{path:path.join(tmp,'Albums $Archive'),alias:'archive'}]};
  for(const p of [actualInput.dataPath,...actualInput.libraries.map(x=>x.path)])fs.mkdirSync(p);
  const f=path.join(tmp,'actual.yaml');fs.writeFileSync(f,generateCompose(actualInput,image).yaml);
  const cmd=(...args)=>{const p=spawnSync('docker',args,{encoding:'utf8'});assert.equal(p.status,0,p.stderr);return p.stdout};
  try{
   cmd('compose','-p','songtag-generator-test','-f',f,'create','--pull','always');
   const mounts=JSON.parse(cmd('inspect','spdsongtag','--format','{{json .Mounts}}'));
   assert.equal(mounts.find(x=>x.Destination==='/music/archive').Source,actualInput.libraries[1].path);
   assert.equal(mounts.find(x=>x.Destination==='/music/flac').Source,actualInput.libraries[0].path);
   assert.equal(mounts.find(x=>x.Destination==='/music/archive').RW,true);
  }finally{spawnSync('docker',['compose','-p','songtag-generator-test','-f',f,'down','--remove-orphans'],{encoding:'utf8'})}
 }finally{fs.rmSync(tmp,{recursive:true,force:true})}
});
