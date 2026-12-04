/* UI regression suite. API requests are intercepted; no hardware is touched.
 * npm install --no-save playwright && npx playwright install chromium
 * node tests/browser.cjs
 * Optional: TEST_BASE_URL to serve assets from a running application;
 * CHROME_PATH for an installed Chrome; PLAYWRIGHT_MODULE for bundled Playwright;
 * TEST_SCREENSHOTS for an output directory. No production dependencies required.
 */
'use strict';
const http=require('node:http'), fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const root=path.resolve(__dirname,'..');
const hash='a'.repeat(64), source={id:'Windows.iso',name:'Windows <img src=x onerror=alert(1)>.iso',size:6500000000};
const optical={id:'/dev/sr0',name:'BD Writer',kind:'optical',size:8500000000,serial:'DISC-001',available:true,media:'DVD+R DL · Leer',speeds:[4,8]};
const usb={id:'/dev/sdz',name:'USB Test 32 GB',kind:'usb',size:32000000000,serial:'USB-TEST',available:true,media:'USB'};
let jobs=[],plans=0,starts=0,continues=0,online=true,currentPlan,empty=false,expired=false;
const state=()=>({version:'0.1.0-nightly.20261204.1',build_date:'2026-12-04',timezone:'Europe/Berlin',revision:'abc123',csrf:'csrf-test',sources:empty?[]:[source],devices:empty?[]:[optical,usb],jobs});
async function fixture(route){
 if(!online)return route.abort('connectionfailed');
 const req=route.request(), url=new URL(req.url()), send=body=>route.fulfill({contentType:'application/json',body:JSON.stringify(body)});
 if(req.method()==='GET'){
   if(url.pathname==='/api/state')return send(state());
   if(url.pathname==='/api/jobs')return send(jobs);
   if(url.pathname==='/api/source')return send({...source,sha256:hash,extracted_size:6400000000,boot:['BIOS','UEFI'],usb_modes:['windows-uefi','data']});
 }
 assert.equal(req.headers()['x-csrf-token'],'csrf-test');const request=req.postDataJSON()||{};
 if(url.pathname==='/api/plan'){
   assert.equal(request.expected_sha256,hash,'Source hash must bind the plan to the inspected content');
   plans++;currentPlan={token:'p'+plans,confirmation:request.mode==='optical'?'START':'LÖSCHEN USB-TEST',expires_at:new Date(Date.now()+(expired?-1000:300000)).toISOString(),source:{...source,sha256:hash},device:request.device==='/dev/sr0'?optical:usb,mode:request.mode,request,summary:'Geprüfter Auftrag'};return send(currentPlan);
 }
 if(url.pathname==='/api/jobs'){
   assert.equal(request.confirmation,currentPlan.confirmation);starts++;
   jobs=[{id:'job-'+starts,source:{...source,sha256:hash},device:currentPlan.device,mode:currentPlan.mode,status:'running',phase:'writing',progress:null,copy:1,copies:currentPlan.request.copies,started_at:new Date().toISOString(),logs:['Auftrag gestartet','<script>alert(1)</script>'],verify:true,speed:'auto'}];return send(jobs[0]);
 }
 if(url.pathname.endsWith('/continue')){continues++;jobs[0]={...jobs[0],status:'running',copy:2,phase:'burning'};return send(jobs[0]);}
 return route.fulfill({status:404,contentType:'application/json',body:'{"error":"Not found"}'});
}
function staticServer(){
 return http.createServer((req,res)=>{
   const url=new URL(req.url,'http://localhost'),name=url.pathname==='/'?'app/static/index.html':url.pathname==='/banner.png'?'docs/assets/xelavie-burner-banner.png':'app'+url.pathname;
   const target=path.resolve(root,name);if(!target.startsWith(root+path.sep)||!fs.existsSync(target)||!fs.statSync(target).isFile()){res.statusCode=404;res.end();return;}
   res.setHeader('Content-Type',target.endsWith('.html')?'text/html':target.endsWith('.js')?'application/javascript':target.endsWith('.css')?'text/css':'image/png');fs.createReadStream(target).pipe(res);
 });
}
(async()=>{
 const server=process.env.TEST_BASE_URL?null:staticServer();
 if(server)await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const baseURL=process.env.TEST_BASE_URL||`http://127.0.0.1:${server.address().port}/`;
 const browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
 const page=await browser.newPage({viewport:{width:1440,height:1100}}),errors=[];
 page.on('pageerror',error=>errors.push(error.message));page.on('dialog',dialog=>{errors.push('Unexpected JavaScript dialog');dialog.dismiss();});
 await page.route('**/api/**',fixture);
 try{
   await page.goto(baseURL);await page.waitForFunction(()=>document.querySelector('#version').textContent.includes('20261204'));
   assert(await page.locator('#review').isDisabled());assert.equal(starts,0);assert.equal(await page.locator('#build-date').textContent(),'Build: 04.12.2026');
   await page.selectOption('#source','Windows.iso');await page.click('#inspect');await page.waitForFunction(()=>document.querySelector('#actual-hash').textContent==='a'.repeat(64));
   await page.selectOption('#device','/dev/sr0');assert(!(await page.locator('#review').isDisabled()));assert.equal(await page.locator('#source-name img').count(),0);
   await page.fill('#expected-hash','b'.repeat(64));assert(await page.locator('#review').isDisabled());assert((await page.locator('#hash-status').textContent()).includes('nicht überein'));
   await page.fill('#expected-hash',hash);await page.fill('#copies','2');await page.click('#review');await page.waitForSelector('#review-dialog[open]');assert.equal(starts,0);
   await page.fill('#confirmation','start');assert(await page.locator('#confirm-start').isDisabled());await page.click('#cancel-review');assert.equal(starts,0);
   expired=true;await page.click('#review');await page.waitForSelector('#review-dialog[open]');await page.fill('#confirmation','START');assert(await page.locator('#confirm-start').isDisabled());assert((await page.locator('#confirm-status').textContent()).includes('abgelaufen'));await page.click('#cancel-review');expired=false;
   await page.selectOption('#target-kind','usb');await page.selectOption('#device','/dev/sdz');assert.equal(await page.locator('#usb-mode').inputValue(),'windows-uefi');assert(await page.locator('#optical-options').isHidden());
   await page.click('#review');await page.waitForSelector('#review-dialog[open]');assert(await page.locator('#erase-warning').isVisible());assert.equal(await page.locator('#confirmation-phrase').textContent(),'LÖSCHEN USB-TEST');await page.click('#cancel-review');
   await page.selectOption('#target-kind','optical');await page.selectOption('#device','/dev/sr0');await page.click('#review');await page.waitForSelector('#review-dialog[open]');await page.fill('#confirmation','START');await page.click('#confirm-start');await page.waitForFunction(()=>document.querySelector('#job-status').textContent==='Läuft');assert.equal(starts,1);assert(await page.locator('#source').isDisabled());assert.equal(await page.locator('#job-progress').getAttribute('value'),null);assert.equal(await page.locator('#job-log script').count(),0);
   await page.reload();await page.waitForFunction(()=>document.querySelector('#job-status').textContent==='Läuft');assert(await page.locator('#source').isDisabled());
   jobs[0]={...jobs[0],status:'waiting_media',phase:'waiting_media',progress:100};await page.waitForSelector('#next-disc-box:not([hidden])');await page.click('#next-disc');await page.waitForFunction(()=>document.querySelector('#job-copy').textContent==='Disc 2 von 2');assert.equal(continues,1);
   online=false;await page.waitForFunction(()=>document.querySelector('#connection').textContent==='Verbindung unterbrochen');assert(await page.locator('#source').isDisabled());assert.equal(await page.locator('#job-status').textContent(),'Läuft');
   online=true;jobs[0]={...jobs[0],status:'completed',phase:'done',progress:100,finished_at:new Date().toISOString(),results:[{copy:1,verified:true,result:'completed',finished_at:new Date().toISOString()}]};await page.waitForFunction(()=>document.querySelector('#job-status').textContent==='Abgeschlossen');assert(!(await page.locator('#source').isDisabled()));
   await page.click('[data-view="history"]');assert(await page.locator('#history-view').isVisible());assert.equal(await page.locator('.history-item').count(),1);
   await page.click('[data-view="write"]');
   for(const theme of ['classic','black','cinema','signal','oled-ruby','oled-ice','oled-emerald','glass-light','glass-dark','glass-ember']){await page.selectOption('#theme',theme);assert.equal(await page.locator('html').getAttribute('data-theme'),theme);}
   await page.selectOption('#theme','glass-dark');
   if(process.env.TEST_SCREENSHOTS){fs.mkdirSync(process.env.TEST_SCREENSHOTS,{recursive:true});await page.screenshot({path:path.join(process.env.TEST_SCREENSHOTS,'desktop.png'),fullPage:true});}
   await page.setViewportSize({width:390,height:844});
   if(process.env.TEST_SCREENSHOTS)await page.screenshot({path:path.join(process.env.TEST_SCREENSHOTS,'mobile.png'),fullPage:true});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth));
   empty=true;await page.reload();await page.waitForFunction(()=>document.querySelector('#version').textContent.includes('20261204'));assert.equal(await page.locator('#theme').inputValue(),'glass-dark');assert.equal(await page.locator('#source option').count(),1);assert.equal(await page.locator('#device option').count(),1);assert(await page.locator('#review').isDisabled());
   assert.deepEqual(errors,[]);console.log(JSON.stringify({passed:true,plans,starts,continues,checks:['source analysis','HTML escaping','hash mismatch','plan cancellation','plan expiry','USB exact confirmation','write only after confirmation','job lock','restart reconnect','next disc','offline state','history','10 themes','mobile overflow','empty devices']}));
 }finally{await browser.close();if(server)server.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
