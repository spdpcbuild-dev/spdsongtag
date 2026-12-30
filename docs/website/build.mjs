import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {loadContent} from './content.mjs';
const here=path.dirname(fileURLToPath(import.meta.url));
const pkg=JSON.parse(await fs.readFile(path.join(here,'../../frontend/package.json'),'utf8'));
const out=path.resolve(process.argv[2]||path.join(here,'dist'));
const repo='https://github.com/spdpcbuild-dev/spdsongtag';
const site='https://spdpcbuild-dev.github.io/spdsongtag/';
const isPublic=process.env.SPDTAG_PUBLIC_PAGES==='1';
if(isPublic&&!/^\d+\.\d+\.\d+-beta(?:\.\d+)?$/.test(pkg.version))throw Error('Public Pages require a beta source version');
const branch=isPublic?'beta':'dev';
const image='ghcr.io/spdpcbuild-dev/spdsongtag-beta:'+pkg.version;
// Public GA4 stream and Search Console tag, used only by the public site. Do not remove the tag: it keeps the ownership verified.
const analytics=isPublic?'G-QG1DRV06T4':'';
const verification=isPublic?'zElXtHDnSFXWJ-QQHRk9IWrNGwsEtZojGMdsuYsUR-I':'';
const hash=b=>createHash('sha256').update(b).digest('hex');
const cssRev=hash(await fs.readFile(path.join(here,'style.css'))).slice(0,8);
const jsRev=hash(await fs.readFile(path.join(here,'theme.js'))).slice(0,8);
const consentRev=hash(await fs.readFile(path.join(here,'consent.js'))).slice(0,8);
const composeRev=hash(await fs.readFile(path.join(here,'compose-generator.mjs'))).slice(0,8);
const publicCompose=['name: spdsongtag','services:','  spdsongtag:','    image: '+image,'    container_name: spdsongtag','    restart: unless-stopped','    init: true','    user: "1000:1000"','    ports:','      - "127.0.0.1:18787:8080"','    environment:','      TZ: Europe/Warsaw','      SPDTAG_ALLOWED_HOSTS: "localhost,127.0.0.1,[::1]"','      SPDTAG_WRITE_ENABLED: "false"','      SPDTAG_SECURE_COOKIE: "false"','    volumes:','      - "./data:/data"','      - "./test-music:/music:ro"','    security_opt:','      - no-new-privileges:true','    cap_drop:','      - ALL'].join('\n');
const views=['dashboard','library','automation','history','organizer','notifications','mobile'];
const variants=['dark','light'];
const languages=['en','pl'];
const copy=await loadContent(here,pkg.version,isPublic);
const enc=s=>String(s).replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
function composeGenerator(l,image) {
 const g=l.composeGenerator;
 const text=(key,value,type='text')=>'<label class="compose-field"><span>'+enc(g[key])+'</span><input type="'+type+'" value="'+enc(value)+'" data-compose-field="'+key+'" autocomplete="off"></label>';
 const flag=key=>'<label class="compose-flag"><input type="checkbox" data-compose-field="'+key+'"><span>'+enc(g[key])+'</span></label>';
 return '<form class="compose-generator" data-compose-generator data-image="'+enc(image)+'" data-labels="'+enc(JSON.stringify(g))+'"><h3>'+enc(g.title)+'</h3><p class="lead">'+enc(g.intro)+'</p><div class="compose-fields">'+text('dataPath','./data')+text('bindIp','127.0.0.1')+text('port','18787','number')+text('allowedHosts','localhost,127.0.0.1,[::1]')+text('uid','1000','number')+text('gid','1000','number')+text('timezone','Europe/Warsaw')+'</div><fieldset><legend>'+enc(g.libraries)+'</legend><div data-compose-libraries></div><button type="button" class="secondary" data-compose-action="add">+ '+enc(g.add)+'</button><p class="compose-hint">'+enc(g.multipleHint)+'</p></fieldset><div class="compose-flags">'+flag('write')+flag('https')+'</div><p class="compose-warning" data-compose-warning hidden>'+enc(g.writeWarning)+'</p><p class="compose-hint">'+enc(g.hint)+'</p><label class="compose-field"><span>'+enc(g.output)+'</span><textarea rows="17" readonly spellcheck="false" data-compose-output></textarea></label><div class="compose-buttons"><button type="button" class="primary" data-compose-action="copy" disabled>'+enc(g.copy)+'</button><button type="button" class="secondary" data-compose-action="download" disabled>'+enc(g.download)+'</button><span data-compose-status role="status" aria-live="polite"></span></div></form>';
}
await fs.mkdir(out,{recursive:true});
await fs.mkdir(path.join(out,'assets'),{recursive:true});
const names=views.flatMap(v=>languages.flatMap(l=>variants.map(t=>v+'-'+l+'-'+t+'.webp')));
let manifest=null;
if(isPublic){
 manifest=JSON.parse(await fs.readFile(path.join(here,'assets/captures.json'),'utf8'));
 if(manifest.version!==pkg.version||!/^[a-f0-9]{40}$/.test(manifest.source_sha)||Object.keys(manifest.assets).length!==names.length)throw Error('Current audited beta capture manifest required');
}
for(const f of names){
 const bytes=await fs.readFile(path.join(here,'assets',f));
 if(isPublic&&manifest.assets[f]!==hash(bytes))throw Error('Invalid capture hash: '+f);
 await fs.writeFile(path.join(out,'assets',f),bytes);
}
await fs.copyFile(path.join(here,'assets/spd-web-logo.webp'),path.join(out,'assets/spd-web-logo.webp'));
await fs.copyFile(path.join(here,'../../frontend/public/favicon.svg'),path.join(out,'assets/logo.svg'));
for(const f of ['style.css','theme.js','compose-generator.mjs',...(analytics?['consent.js']:[])])await fs.copyFile(path.join(here,f),path.join(out,f));
await fs.writeFile(path.join(out,'.nojekyll'),'');
await fs.copyFile(path.join(here,'../../LICENSE'),path.join(out,'LICENSE.txt'));
await fs.writeFile(path.join(out,'robots.txt'),isPublic?'User-agent: *\nAllow: /\nSitemap: '+site+'sitemap.xml\n':'User-agent: *\nDisallow: /\n');
if(isPublic)await fs.writeFile(path.join(out,'sitemap.xml'),'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>'+site+'</loc></url><url><loc>'+site+'pl/'+'</loc></url></urlset>\n');
for(const lang of languages){
 const l=copy[lang], other=lang==='en'?'pl':'en', root=lang==='en'?'./':'../', href=lang==='en'?'./pl/':'../', doc=repo+'/blob/'+branch+'/'+(lang==='en'?'README.md':'README.pl.md');
 const img=(view,alt,cls='')=>{let src=root+'assets/'+view+'-'+lang+'-dark.webp';return '<a class="capture '+cls+'" href="'+src+'" data-capture-link="'+view+'"><img src="'+src+'" data-capture="'+view+'" data-root="'+root+'" data-lang="'+lang+'" alt="'+enc(alt)+'" '+(view==='mobile'?'width="390" height="844"':'width="1440" height="920"')+' loading="'+(view==='dashboard'?'eager':'lazy')+'"></a>'};
 const sections=['features','gallery','install','release'];
 const html='<!doctype html><html lang="'+lang+'" data-theme="dark"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="description" content="'+enc(l.intro)+'"><title>SPDsongtag · '+enc(l.title.replace('\n',' '))+'</title>'+ (isPublic?'<link rel="canonical" href="'+site+(lang==='pl'?'pl/':'')+'"><link rel="alternate" hreflang="en" href="'+site+'"><link rel="alternate" hreflang="pl" href="'+site+'pl/"><link rel="alternate" hreflang="x-default" href="'+site+'">':'<meta name="robots" content="noindex,nofollow">')+(verification&&lang==='en'?'<meta name="google-site-verification" content="'+verification+'">':'')+'<link rel="icon" href="'+root+'assets/logo.svg" type="image/svg+xml"><link rel="stylesheet" href="'+root+'style.css?v='+cssRev+'"><script src="'+root+'theme.js?v='+jsRev+'" defer></script>'+(analytics?'<script src="'+root+'consent.js?v='+consentRev+'" defer></script>':'')+'<script type="module" src="'+root+'compose-generator.mjs?v='+composeRev+'"></script></head><body><header class="top"><div class="wrap top-inner"><a class="brand" href="'+root+'"><img src="'+root+'assets/logo.svg" alt="" width="44" height="44"><b>SPD<span>songtag</span><small>Music Library Tagger &amp; Organizer</small></b></a><nav aria-label="'+(lang==='en'?'Main navigation':'Menu główne')+'">'+sections.map((s,i)=>'<a href="#'+s+'">'+enc(l.nav[i])+'</a>').join('')+'</nav><div class="controls"><div class="theme-switch" role="group" aria-label="'+enc(l.theme)+'"><button type="button" data-theme-button="dark" aria-pressed="true" title="'+enc(l.dark)+'">☾</button><button type="button" data-theme-button="light" aria-pressed="false" title="'+enc(l.light)+'">☀</button></div><a class="lang" href="'+href+'" hreflang="'+other+'">'+enc(l.language)+'</a></div></div></header><main><section class="hero wrap"><div class="hero-copy"><div class="eyebrow"><span class="dot"></span>'+enc(l.badge)+' · '+enc(pkg.version)+'</div><h1>'+l.title.split('\n').map(enc).join('<br>')+'</h1><p>'+enc(l.intro)+'</p><div class="actions"><a class="primary" href="#install">'+enc(l.guide)+' <span>→</span></a><a class="secondary" href="'+repo+'">'+enc(l.source)+' ↗</a></div><div class="micro">'+enc(l.scope)+' · Docker · AMD64 / ARM64 · EN / PL</div></div><div class="hero-media"><div class="window-head"><span></span><span></span><span></span><b>SPDsongtag / '+enc(pkg.version)+'</b></div>'+img('dashboard',l.images[0][0])+'</div></section><section id="features" class="wrap section"><div class="overline">01 / '+enc(l.nav[0])+'</div><h2>'+enc(l.featuresTitle)+'</h2><p class="lead">'+enc(l.featuresIntro)+'</p><div class="feature-grid">'+l.features.map((f,i)=>'<article class="feature"><span class="feature-no">'+String(i+1).padStart(2,'0')+'</span><h3>'+enc(f[0])+'</h3><p>'+enc(f[1])+'</p></article>').join('')+'</div></section><section id="gallery" class="wrap section"><div class="overline">02 / '+enc(l.nav[1])+'</div><h2>'+enc(l.gallery)+'</h2><p class="lead">'+enc(l.galleryIntro)+'</p><div class="gallery">'+views.map((v,i)=>'<article class="gallery-card '+(v==='mobile'?'phone-card':'')+'">'+img(v,l.images[i][0])+'<div><h3>'+enc(l.images[i][0])+'</h3><p>'+enc(l.images[i][1])+'</p></div></article>').join('')+'</div></section><section id="install" class="wrap section"><div class="overline">03 / '+enc(l.nav[2])+'</div><h2>'+enc(l.installTitle)+'</h2><p class="lead">'+enc(l.installIntro)+'</p><div class="install-grid"><pre><code>'+enc(isPublic?publicCompose+'\n# mkdir -p data test-music\n# docker compose pull\n# docker compose up -d --wait\n# http://localhost:18787':'git clone -b dev '+repo+'.git\ncd spdsongtag\nmkdir -p data test-music\ndocker compose pull\ndocker compose up -d --wait\n# http://localhost:18787')+'</code></pre><ol>'+l.steps.map(s=>'<li>'+enc(s)+'</li>').join('')+'</ol></div>'+composeGenerator(l,image)+'<a class="secondary" href="'+doc+'">'+enc(l.docs)+' ↗</a>'+(isPublic?' <a class="secondary" href="https://github.com/spdpcbuild-dev/spdsongtag/pkgs/container/spdsongtag-beta">GHCR ↗</a>':'')+'</section><section id="release" class="wrap section"><div class="overline">04 / '+enc(l.nav[3])+'</div><div class="release"><div><div class="eyebrow"><span class="dot"></span>'+enc(pkg.version)+'</div><h2>'+enc(l.releaseTitle)+'</h2><p>'+enc(l.releaseText)+'</p><ul class="release-notes" data-release-notes>'+l.releaseNotes.map(note=>'<li>'+enc(note)+'</li>').join('')+'</ul></div><a class="secondary" href="'+repo+'/releases">'+enc(l.releaseLink)+' ↗</a></div></section></main><footer><div class="wrap foot"><a href="https://buymeacoffee.com/spdpc">☕ '+enc(l.support)+'</a><a href="https://www.spdweb.pl/">'+enc(l.footer)+' <img src="'+root+'assets/spd-web-logo.webp" alt="SPD web" width="95" height="24"></a><a href="'+repo+'">GitHub · SPDsongtag v'+enc(pkg.version)+' ↗</a>'+(analytics?'<button type="button" data-consent-again hidden>'+enc(l.consent.again)+'</button>':'')+'</div><div class="wrap footer-note">'+enc(l.private)+' · <a href="'+root+'LICENSE.txt">'+enc(l.license)+'</a> · <a href="'+repo+'/blob/'+branch+'/NOTICE.md">NOTICE</a></div></footer>'+(analytics?'<section class="consent" data-stream="'+analytics+'" aria-label="'+enc(l.consent.title)+'" hidden><h2>'+enc(l.consent.title)+'</h2><p>'+enc(l.consent.text)+'</p><div><button type="button" class="secondary" data-consent="yes">'+enc(l.consent.yes)+'</button><button type="button" class="secondary" data-consent="no">'+enc(l.consent.no)+'</button></div></section>':'')+'</body></html>';
 const dest=lang==='en'?out:path.join(out,'pl');await fs.mkdir(dest,{recursive:true});await fs.writeFile(path.join(dest,'index.html'),html);
}
console.log('Generated EN/PL site for '+pkg.version);
