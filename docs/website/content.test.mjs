import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {parseContent,releaseNotes,loadContent} from './content.mjs';
const here=path.dirname(fileURLToPath(import.meta.url));
const version=JSON.parse(await fs.readFile(path.join(here,'../../frontend/package.json'),'utf8')).version;
const raw=await fs.readFile(path.join(here,'content.en.md'),'utf8');
test('real bilingual content and public/private variants',async()=>{
 const p=await loadContent(here,version,true);
 const d=await loadContent(here,version,false);
 assert.equal(p.en.badge,'PUBLIC BETA');assert.equal(p.pl.badge,'PUBLICZNA BETA');
 assert.equal(d.en.badge,'PRIVATE DEVELOPMENT PREVIEW');assert.equal(p.en.features.length,6);
 assert.equal(p.pl.images.length,7);assert.ok(p.pl.releaseNotes.length>=3);assert.equal(p.pl.releaseNotes.length,p.en.releaseNotes.length);
 assert.ok(p.en.composeGenerator.title.includes('Docker Compose'));
});
test('editing Markdown changes the parsed copy; incomplete schema fails closed',()=>{
 const changed=raw.replace('Your music.','Markdown source test.');
 assert.match(parseContent(changed,true).title,/Markdown source test\./);
 assert.throws(()=>parseContent(raw.replace('## intro','## unknown'),true),/schema/);
 assert.throws(()=>parseContent(raw+'\n## title\n\nDuplicate',true),/Duplicate/);
});
test('release notes must match requested version and both languages',()=>{
 const sample='# Changelog\n\n## 0.8.0-beta.1 — newer\n\n### English\n- Newer EN\n\n### Polski\n- Newer PL\n\n## 0.7.6-beta.1 — beta\n\n### English\n- Correct EN\n\n### Polski\n- Correct PL';
 assert.deepEqual(releaseNotes(sample,'0.7.6-beta.1','en'),['Correct EN']);
 assert.deepEqual(releaseNotes(sample,'0.7.6-beta.1','pl'),['Correct PL']);
 assert.throws(()=>releaseNotes(sample,'0.7.5-beta.1','en'),/exactly one/);
 assert.throws(()=>releaseNotes(sample.replace('### Polski\n- Correct PL','### Other\n- missing'),'0.7.6-beta.1','pl'),/both languages/);
});
