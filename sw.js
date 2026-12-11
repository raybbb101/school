// 教室 3Dビュー: オフラインでも開けるようにキャッシュする
const CACHE='classroom-v7';
const CORE=['./','index.html','classroom_glb.js','extras_glb.js','corridor_glb.js','upper_glb.js','manifest.webmanifest','icons/icon-192.png','icons/icon-512.png'];
self.addEventListener('install',e=>{e.waitUntil(caches.open(CACHE).then(c=>c.addAll(CORE)).then(()=>self.skipWaiting()))});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener('fetch',e=>{
  const req=e.request;if(req.method!=='GET')return;
  const url=new URL(req.url);
  if(url.origin===location.origin&&(req.mode==='navigate'||/\.(html|webmanifest)$/.test(url.pathname))){
    // ページ本体はネット優先（更新がすぐ反映される）、だめならキャッシュ
    e.respondWith(fetch(req).then(r=>{const c=r.clone();caches.open(CACHE).then(k=>k.put(req,c));return r}).catch(()=>caches.match(req).then(r=>r||caches.match('index.html'))));
    return;
  }
  // それ以外（three.js、フォント、モデル、画像）はキャッシュ優先
  e.respondWith(caches.match(req).then(hit=>hit||fetch(req).then(r=>{if(r.ok||r.type==='opaque'){const c=r.clone();caches.open(CACHE).then(k=>k.put(req,c))}return r})));
});
