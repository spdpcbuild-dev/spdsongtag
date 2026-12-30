import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
const here=path.dirname(fileURLToPath(import.meta.url));
const out=path.resolve(process.argv[2]||path.join(here,'dist'));
const isPublic=process.env.SPDTAG_PUBLIC_PAGES==='1';
const v=JSON.parse(await fs.readFile(path.join(here,'../../frontend/package.json'),'utf8')).version;
const views=['dashboard','library','automation','history','organizer','notifications','mobile'];
for(const lang of ['en','pl']){
 const p=lang==='en'?path.join(out,'index.html'):path.join(out,'pl/index.html');
 const html=await fs.readFile(p,'utf8');
 assert.match(html,new RegExp('<html lang="'+lang+'"'));
 assert.match(html,/data-theme="dark"/);
 assert.equal((html.match(/data-capture="/g)||[]).length,8);
 for(const v of views){
  assert.match(html,new RegExp('assets/'+v+'-'+lang+'-dark\\.webp'));
  for(const theme of ['dark','light']){
   const image=await fs.readFile(path.join(out,'assets',v+'-'+lang+'-'+theme+'.webp'));
   assert.ok(image.length>1000&&image.subarray(0,4).toString()==='RIFF'&&image.subarray(8,12).toString()==='WEBP');
  }
 }
 assert.ok(html.includes('SPDsongtag v'+v));
 assert.ok(html.includes('data-compose-generator')&&html.includes('data-compose-output')&&html.includes('compose-generator.mjs?v='));
 assert.ok(html.includes('data-release-notes')&&html.includes('data-compose-action="copy"')&&html.includes('data-compose-action="download"'));
 
 // Google is contacted by the local script after consent, never by the HTML itself.
 assert.doesNotMatch(html,/googletagmanager|google-analytics/);
 assert.equal(/<meta name="google-site-verification" content="[\w-]{20,}">/.test(html),isPublic&&lang==='en','Search Console tag belongs to the public home page');
 assert.equal(/<section class="consent" data-stream="G-[A-Z0-9]+" aria-label="[^"]+" hidden>/.test(html),isPublic);
 for(const part of ['data-consent="yes"','data-consent="no"','data-consent-again','consent.js?v='])assert.equal(html.includes(part),isPublic,part);
 if(isPublic){
  assert.ok(html.includes('ghcr.io/spdpcbuild-dev/spdsongtag-beta:'+v));
  assert.ok(html.includes('rel="canonical"')&&html.includes('hreflang="en"')&&html.includes('hreflang="pl"')&&html.includes('hreflang="x-default"'));
  assert.ok((await fs.readFile(path.join(out,'sitemap.xml'),'utf8')).includes('/pl/'));
  assert.ok((await fs.readFile(path.join(out,'robots.txt'),'utf8')).includes('Allow: /'));
 }else{assert.ok(html.includes('noindex,nofollow'));assert.ok((await fs.readFile(path.join(out,'robots.txt'),'utf8')).includes('Disallow: /'))}
 assert.ok((await fs.readFile(path.join(out,'LICENSE.txt'),'utf8')).includes('GNU GENERAL PUBLIC LICENSE'));
 assert.ok(html.includes('https://www.spdweb.pl/')&&html.includes('https://buymeacoffee.com/spdpc')&&html.includes('https://github.com/spdpcbuild-dev/spdsongtag'));
}
console.log('PASS: 28 localized and themed assets, EN default, both HTML versions, shared links.');
