const {chromium} = require('playwright');
const fs=require('fs'),path=require('path');
(async()=>{
 const browser=await chromium.launch();
 try {
 const ctx=await browser.newContext({reducedMotion:'reduce'});
 const root=path.resolve('app/assets'), dir=path.resolve(process.argv[2]);
 await ctx.route('**/*',route=>{
 const u=new URL(route.request().url());
 const filename=path.basename(u.pathname);
 if(u.hostname!='fixture.test')return route.abort();
 return route.fulfill({path:path.join(u.pathname.startsWith('/assets/')?root:dir,filename)});
 });
 const page=await ctx.newPage();page.setDefaultTimeout(2200)
 const failures=[];
 page.on('pageerror',e=>failures.push([page.url(),e.message]));
 let n=0;
 for(const width of [1440,390,768]){
 await page.setViewportSize({width,height:width==1440?980:900})
 for(const file of fs.readdirSync(dir).filter(f=>f.endsWith('.html'))){
 const name=file.slice(0,-5);
 await page.goto('http://fixture.test/'+file);
 await page.evaluate(()=>document.fonts.ready);
 const info=await page.evaluate(()=>[document.documentElement.scrollWidth,Array.from(document.querySelectorAll('i[data-lucide]')).map(e=>e.dataset.lucide),document.querySelectorAll('main').length]);
 if(info[0]>width+1||info[1].length||!info[2])failures.push([name,width,...info,await page.evaluate(()=>Array.from(document.querySelectorAll('body *')).filter(el=>el.getBoundingClientRect().right>innerWidth+1).slice(0,7).map(el=>el.tagName+'.'+el.className))]);
 await page.screenshot({path:path.join(dir,name+'-'+width+'.png'),fullPage:true});
 if(name=='landing'){
 for(const id of ['agenda','openings','sample-board']){await page.locator('[aria-controls='+id+']').click();await page.locator('#'+id).waitFor()}
 }
 if(name=='login'){
 await page.locator('[data-reveal]').click();
 if(await page.locator('input[name=password]').getAttribute('type')!='text')failures.push('password')
 }
 if(name.endsWith('-dashboard') && width<850){
 await page.locator('.menu-toggle').click();
 await page.locator('#workspace-menu').waitFor();
 await page.keyboard.press('Escape');
 if(await page.locator('#workspace-menu').isVisible())failures.push('menu')
 }
 if(name=='admin-pipeline'){await page.locator('.appcard').first().click();await page.locator('dialog').waitFor();await page.keyboard.press('Escape')}
 if(name=='candidate-apply'){
 await page.locator('#resume').setInputFiles({name:'bad.txt',mimeType:'text/plain',buffer:Buffer.from('test')});
 if(await page.locator('#submit-btn').isEnabled()) failures.push('invalid file');
 await page.locator('#drop-area').evaluate(zone=>{
     const dataTransfer = new DataTransfer();
     dataTransfer.items.add(new File(['pdf'],'dropped.pdf',{type:'application/pdf'}));
     zone.dispatchEvent(new DragEvent('drop',{dataTransfer,bubbles:true,cancelable:true}));
 });
 if(!(await page.locator('#submit-btn').isEnabled()))failures.push('drop');
 await page.locator('#clear-file').click();
 await page.locator('#resume').setInputFiles({name:'sample.pdf',mimeType:'application/pdf',buffer:Buffer.from('fake')});await page.locator('#clear-file').click()}
 n++;
 }
 }
 console.log('Browser renders',n,'failures',JSON.stringify(failures));if(failures.length)process.exitCode=1;
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})