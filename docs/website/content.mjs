import fs from 'node:fs/promises';
import path from 'node:path';

const scalars = ['title','intro','badge','scope','featuresTitle','featuresIntro','gallery','galleryIntro','installTitle','installIntro','releaseTitle','releaseText','guide','source','releaseLink','language','theme','dark','light','support','footer','docs','license','private'];
const publicKeys = ['badge','galleryIntro','installIntro','releaseTitle','releaseText','releaseLink','license','private'];
const consentKeys = ['title','text','yes','no','again'];
const generatorKeys = ['title','intro','dataPath','bindIp','port','allowedHosts','uid','gid','timezone','libraries','libraryPath','alias','add','remove','write','https','copy','download','copied','selected','invalid','output','hint','multipleHint','writeWarning','required','duplicate','pathError','aliasError','hostError','portError','idError','tzError','bindError'];
function sections(text, level) {
  const pattern = new RegExp('^' + '#'.repeat(level) + ' (.+)$', 'gm');
  const matches = [...text.matchAll(pattern)];
  if (!matches.length) throw Error('Expected Markdown headings at level '+level);
  const map = new Map();
  for (let i=0;i<matches.length;i++) {
    const m=matches[i], key=m[1].trim();
    if (map.has(key)) throw Error('Duplicate Markdown heading: '+key);
    const value=text.slice(m.index+m[0].length, matches[i+1]?.index ?? text.length).trim();
    if(!value) throw Error('Empty Markdown section: '+key);
    map.set(key,value);
  }
  return map;
}
function exact(map,keys,label) {
  if (map.size!==keys.length || keys.some(k=>!map.has(k))) throw Error(label+' fields differ from schema: '+[...map.keys()].join(', '));
}
function list(s,count,label) {
  const lines=s.split('\n').map(l=>l.trim()).filter(Boolean);
  if(lines.length!==count||lines.some(l=>!l.startsWith('- '))||lines.some(l=>!l.slice(2).trim()))throw Error(label+' requires '+count+' Markdown bullets');
  return lines.map(l=>l.slice(2));
}
function nested(s,keys,label) {
  const map=sections(s,3);exact(map,keys,label);return Object.fromEntries(map);
}
export function parseContent(text,publicBuild=false) {
  text=text.replace(/\r\n?/g,'\n');
  const m=sections(text,2);
  exact(m,[...scalars,'nav','features','images','steps','consent','public','composeGenerator'],'Content');
  const out=Object.fromEntries(scalars.map(k=>[k,m.get(k)]));
  out.nav=list(m.get('nav'),4,'Navigation');out.steps=list(m.get('steps'),3,'Install steps');
  for(const [key,count] of [['features',6],['images',7]]) {
    const entries=[...sections(m.get(key),3)];
    if(entries.length!==count)throw Error(key+' must have exactly '+count+' entries');
    out[key]=entries;
  }
  out.consent=nested(m.get('consent'),consentKeys,'Consent');
  out.composeGenerator=nested(m.get('composeGenerator'),generatorKeys,'Compose generator');
  const overrides=nested(m.get('public'),publicKeys,'Public overrides');
  if(publicBuild)Object.assign(out,overrides);
  return out;
}
export function releaseNotes(markdown,version,lang) {
  const normalized=markdown.replace(/\r\n?/g,'\n');
  const entries=[...sections(normalized,2)].filter(([k])=>k===version||k.startsWith(version+' '));
  if(entries.length!==1)throw Error('Changelog must contain exactly one entry for version '+version);
  const languages=sections(entries[0][1],3);
  const key=lang==='pl'?'Polski':'English';
  if(!languages.has('English')||!languages.has('Polski'))throw Error('Release notes require both languages');
  const bullets=languages.get(key).split('\n').map(l=>l.trim()).filter(l=>l.startsWith('- ')).map(l=>l.slice(2).trim());
  if(!bullets.length||bullets.some(x=>!x))throw Error('Release notes require nonempty bullet list: '+key);
  return bullets;
}
export async function loadContent(here,version,publicBuild=false) {
  const changelog=await fs.readFile(path.join(here,'../../CHANGELOG.md'),'utf8');
  return Object.fromEntries(await Promise.all(['en','pl'].map(async lang=>{
    const content=parseContent(await fs.readFile(path.join(here,'content.'+lang+'.md'),'utf8'),publicBuild);
    content.releaseNotes=releaseNotes(changelog,version,lang);
    return [lang,content];
  })));
}
