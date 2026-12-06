import assert from 'node:assert/strict';
import {mkdirSync,mkdtempSync,writeFileSync,readFileSync} from 'node:fs';
import path from 'node:path';
import {_electron as electron} from 'playwright';
import {openTestPanel} from './themed-menu-test-helper.mjs';

const out=path.resolve('test-results/cafe-0300');
mkdirSync(out,{recursive:true});
const profile=mkdtempSync(path.join(out,'profile-'));
const exe=process.env.BA_EXECUTABLE;
const env={...process.env,BA_TEST_DATA:profile};
delete env.ELECTRON_RUN_AS_NODE;
writeFileSync(path.join(profile,'settings.json'),JSON.stringify({character:'airi',size:240,position:{x:100,y:90},soundEnabled:false}));
const errors=[],report={executable:exe||'development',errors};
const launch=()=>electron.launch(exe?{executablePath:exe,args:[],env}:{args:['.'],env});
let app=await launch();
function listen(page){
 page.on('pageerror',error=>{errors.push(error.message);console.error(error.message);});
 page.on('console',m=>{if(m.type()==='error')console.error(m.text().slice(0,500));});
}
const record=()=>writeFileSync(path.join(out,'runtime.json'),JSON.stringify(report,null,2));
const ready=page=>page.waitForFunction(()=>window.petDiagnostics?.pending===0&&window.petDiagnostics?.frames>5,null,{timeout:90000});
try{
 let pet=await app.firstWindow();listen(pet);await pet.context().setOffline(true);
 await app.evaluate(({screen})=>{screen.getCursorScreenPoint=()=>({x:-5000,y:-5000});});
 let panel=await openTestPanel(app,pet);listen(panel);
 await panel.locator('[data-page="cafe"]').click();
 const field=id=>panel.locator('#cafe'+id);
 const add=async(query,id)=>{await field('Search').fill(query);await panel.locator('[data-add-furniture="'+id+'"]').click();};
 await add('原木大桌','f10');
 await add('原木大桌','f10');await panel.waitForFunction(()=>document.querySelector('#cafeWarnings').textContent.includes('重叠'));
 await field('Remove').click();await field('Items').selectOption({index:1});
 await field('X').fill('4');await field('X').press('Tab');await field('Width').fill('4');await field('Width').press('Tab');
 assert.match(await field('Warnings').textContent(),/超出/);
 const oob=await panel.evaluate(()=>window.cafeEditorDiagnostics?.().oobMarkers);
 assert.ok(oob>=1,'out-of-bounds item must be highlighted in preview');
 await field('Undo').click();await field('Undo').click();
 report.overlapAndBoundary={ok:true,oobMarkers:oob};
 await field('Canvas').scrollIntoViewIfNeeded();
 async function tablePoint(){
  return panel.evaluate(()=>{
   const c=document.getElementById('cafeCanvas'),r=c.getBoundingClientRect();
   for(let y=r.top+r.height*.40;y<r.bottom;y+=4)for(let x=r.left+r.width*.32;x<r.left+r.width*.72;x+=4){
    c.dispatchEvent(new PointerEvent('pointermove',{clientX:x,clientY:y}));
    if(c.title==='原木大桌')return {x,y};
   }
   return null;
  });
 }
 async function dragTable(dx,dy){
  let p;for(let i=0;i<8&&!p;i++){await panel.waitForTimeout(100);p=await tablePoint();}
  assert.ok(p,'visible table hit');await panel.mouse.move(p.x,p.y);await panel.mouse.down();await panel.mouse.move(p.x+dx,p.y+dy,{steps:4});await panel.mouse.up();
 }
 await dragTable(41,13);const snapped=[+(await field('X').inputValue()),+(await field('Z').inputValue())];
 assert.ok(snapped.every(Number.isInteger)&&snapped.some(n=>n!==0));await field('Undo').click();
 await field('Snap').uncheck();await dragTable(19,5);const free=[+(await field('X').inputValue()),+(await field('Z').inputValue())];
 assert.ok(free.some(n=>!Number.isInteger(n)));await field('Undo').click();
 await add('白板','f4');await field('Mount').selectOption('right');await field('Height').fill('1.7');await field('Height').press('Tab');
 await field('Style').selectOption('open');await field('Style').selectOption('room');assert.equal(await field('Height').inputValue(),'1.7');
 await field('Remove').click();await field('Items').selectOption({index:1});report.placement={snapped,free};
 await field('Rotate').click();await field('Duplicate').click();
 assert.equal(await field('Items').locator('option').count(),3);
 await field('Undo').click();assert.equal(await field('Items').locator('option').count(),2);
 await field('Redo').click();await field('Remove').click();await field('Items').selectOption({index:1});
 await field('Snap').uncheck();await field('X').fill('1.25');await field('X').press('Tab');
 await field('Style').selectOption('open');await field('OpenFloor').uncheck();
 await field('Name').fill('窗边');await field('Name').press('Tab');
 await field('Save').click();
 await panel.waitForFunction(async()=> (await window.panel.state()).cafes.layouts.some(l=>l.name==='窗边'));
 await field('Copy').click();
 await panel.waitForFunction(async()=> (await window.panel.state()).cafes.layouts.length===2);
 await field('Style').selectOption('room');await field('Save').click();await field('Show').click();
 await pet.waitForURL('**/cafe-desktop.html');await ready(pet);
 await pet.screenshot({path:path.join(out,'table.png'),omitBackground:true});
 await field('Back').click();await pet.waitForURL('**/index.html');await pet.waitForFunction(()=>window.petDiagnostics?.frames>3);
 const restoredPos=await app.evaluate(({BrowserWindow})=>BrowserWindow.getAllWindows().find(w=>w.webContents.getURL().endsWith('/index.html')).getBounds());
 assert.ok(Math.abs(restoredPos.x-100)<=1&&Math.abs(restoredPos.y-90)<=1,'character window position restored: '+JSON.stringify(restoredPos));
 // Verify unoccupied vs occupied vs unoccupied selectionBox alignment at non-origin (x=2, z=2)
 await add('f5205','f5205');
 await panel.waitForFunction(()=>window.cafeEditorDiagnostics?.().pending===0);
 await field('X').fill('2');await field('X').press('Tab');await field('Z').fill('2');await field('Z').press('Tab');
 const emptyUnit=await panel.evaluate(()=>window.cafeEditorDiagnostics().units.find(u=>!u.id.startsWith('@')&&u.id!==document.querySelector('#cafeItems option:nth-child(2)')?.value));
 const emptySel=(await panel.evaluate(()=>window.cafeEditorDiagnostics())).selectionBox;
 const occOption=await field('Variant').locator('option[value^="a:airi:"]').first().getAttribute('value');
 assert.ok(occOption,'Airi counter occupied variant exists');
 await field('Variant').selectOption(occOption);
 await panel.waitForFunction(()=>window.cafeEditorDiagnostics?.().pending===0);
 const occUnit=await panel.evaluate(id=>window.cafeEditorDiagnostics().units.find(u=>u.id===id),emptyUnit.id);
 const occSel=(await panel.evaluate(()=>window.cafeEditorDiagnostics())).selectionBox;
 assert.ok(emptyUnit.bounds&&occUnit.bounds&&emptySel&&occSel,'both empty and occupied variants report furniture base bounds and selection box');
 const anchorDrift=Math.max(...[0,1,2].flatMap(k=>[Math.abs(emptyUnit.bounds[0][k]-occUnit.bounds[0][k]),Math.abs(emptyUnit.bounds[1][k]-occUnit.bounds[1][k])]));
 const selDrift=Math.max(...[0,1,2].flatMap(k=>[Math.abs(emptySel[0][k]-occSel[0][k]),Math.abs(emptySel[1][k]-occSel[1][k])]));
 assert.ok(anchorDrift<0.15,'unoccupied/occupied furniture base bounds must stay aligned, drift='+anchorDrift);
 assert.ok(selDrift<0.15,'selection box at non-origin must stay aligned, drift='+selDrift);
 await field('Remove').click();
 report.editor={ok:true,restoredCharacterBounds:[restoredPos.x,restoredPos.y],anchorDrift:+anchorDrift.toFixed(4),selectionDrift:+selDrift.toFixed(4)};
 const fixture=await panel.evaluate(async()=>{
  const {cafes,furnitureCatalog}=await window.panel.state();
  const l=structuredClone(cafes.layouts[0]);l.id='performance-room';l.name='互动测试';l.width=18;l.depth=14;l.open=false;l.items=[];
  const occupants=[['f210372','kikyou_swimsuit'],['f211307','shun_swimsuit_small'],['f207312','mika'],['f5205','airi']];
  const ids=[...occupants.map(v=>v[0]),...furnitureCatalog.filter(c=>c.subCategory==='Chair'&&c.hasEmpty).slice(0,12).map(c=>c.id)];
  for(const [index,id] of ids.entries()){
   const c=furnitureCatalog.find(c=>c.id===id),a=occupants[index];
   const v=a&&c.variants.find(v=>(index!==2||v.partySize===3)&&v.participants.some(p=>p.characterId===a[1]));
   const part=v?.participants.find(p=>p.characterId===a[1]);
   if(a&&!part)throw Error('Fixture interaction missing '+id);
   l.items.push({base:id,id:'item-'+index,empty:c.emptyVariants?.[0]?.id||'',actor:part?.characterId||'',interaction:part?.furnitureId||'',
    mount:'floor',x:(index%4-1.5)*4,z:(Math.floor(index/4)-1.5)*3,height:0,yaw:0});
  }
  await window.panel.command('cafe-save',l);return l;
 });
 await panel.locator('[data-page="appearance"]').click();
 await panel.locator('#settings-tab-general').click();
 const show=id=>panel.evaluate(id=>window.panel.command('cafe-show',id),id);
 await show(fixture.id);await pet.waitForURL('**/cafe-desktop.html');await ready(pet);
 const diag=()=>pet.evaluate(()=>window.petDiagnostics);
 const first=await diag();assert.equal(first.units.length,20);assert.ok(first.units.some(u=>u.id==='@corner'),'complete room includes corner pillar');assert.deepEqual(first.units.filter(s=>s.warning),[]);
 await pet.screenshot({path:path.join(out,'room.png'),omitBackground:true});
 const sample=async()=>({time:Date.now(),frames:(await diag()).frames,memory:(await diag()).memory,
  processes:await app.evaluate(({app})=>app.getAppMetrics().map(m=>({type:m.type,workingSetMB:Math.round(m.memory.workingSetSize/1024)})))});
 const point=await pet.evaluate(()=>{
  const c=document.querySelector('canvas'),pts=[];for(let y=10;y<innerHeight;y+=6)for(let x=10;x<innerWidth;x+=6){
   c.dispatchEvent(new PointerEvent('pointermove',{clientX:x,clientY:y}));
   if(window.petDiagnostics.hit==='item-3')pts.push({x,y});
  }return pts.length?pts[Math.floor(pts.length*0.65)]:null;
 });
 assert.ok(point,'Airi counter must be pickable');
 await pet.mouse.move(1,1);assert.equal((await diag()).hit,'');
 await pet.waitForTimeout(1400);await pet.mouse.click(point.x,point.y);
 const clicked=await diag();assert.ok(clicked.units.find(u=>u.id==='item-3').time<.65);
 assert.ok(clicked.units.find(u=>u.id==='item-2').time>.65);
 const bounds=()=>app.evaluate(({BrowserWindow})=>BrowserWindow.getAllWindows().find(w=>w.webContents.getURL().endsWith('/cafe-desktop.html')).getBounds());
 const before=await bounds();const dx=before.x<100?30:-30,dy=before.y<100?20:-20;
 await pet.mouse.move(point.x,point.y);await pet.mouse.down();await pet.mouse.move(point.x+8,point.y);
 await pet.waitForTimeout(100);await app.evaluate(({screen},[ox,oy])=>{screen.getCursorScreenPoint=()=>({x:-5000+ox,y:-5000+oy});},[dx,dy]);await pet.waitForTimeout(120);
 await pet.mouse.up();const after=await bounds();assert.ok(Math.abs(after.x-before.x-dx)<=2,`drag x: before=${before.x} after=${after.x} dx=${dx}`);assert.ok(Math.abs(after.y-before.y-dy)<=2,`drag y: before=${before.y} after=${after.y} dy=${dy}`);
 report.desktopInput={replay:true,transparentCorner:true,drag:[after.x-before.x,after.y-before.y]};
 const a=await sample();await pet.waitForTimeout(30000);const b=await sample();
 report.performance={items:16,animated:4,fps:(b.frames-a.frames)*1000/(b.time-a.time),samples:[a,b]};
 await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows().find(w=>w.webContents.getURL().endsWith('cafe-desktop.html'));w.hide();w.webContents.send('pet:visibility',false);});
 await pet.waitForTimeout(300);const frozen=(await diag()).frames;await pet.waitForTimeout(400);assert.equal((await diag()).frames,frozen);
 await panel.evaluate(()=>window.panel.command('recover'));await pet.waitForFunction(old=>window.petDiagnostics.frames>old,frozen);
 report.hiddenPaused=true;
 report.repeated=[];
 for(let i=0;i<2;i++){
  await show('');await pet.waitForURL('**/index.html');await pet.waitForFunction(()=>window.petDiagnostics?.frames>3);
  report.repeated.push({character:(await diag()).memory});
  await show(fixture.id);await pet.waitForURL('**/cafe-desktop.html');await ready(pet);report.repeated.at(-1).room=(await diag()).memory;
 }
 await app.close();app=await launch();pet=await app.firstWindow();listen(pet);await ready(pet);
 assert.ok(pet.url().endsWith('cafe-desktop.html'));report.restart=true;
 await app.close();
 const missing=JSON.parse(readFileSync(path.join(profile,'cafes.json'),'utf8'));const selected=missing.layouts.find(l=>l.id===missing.active);
 selected.items[0].interaction='removed-interaction';selected.items.at(-1).base='removed-furniture';selected.items.at(-1).empty='removed-model';
 writeFileSync(path.join(profile,'cafes.json'),JSON.stringify(missing));
 app=await launch();pet=await app.firstWindow();listen(pet);await ready(pet);
 const partial=await pet.evaluate(()=>window.petDiagnostics.units);
 assert.ok(partial.find(u=>u.id==='item-0').warning.includes('无人版本'));assert.ok(partial.find(u=>u.id==='item-0').time>0);
 assert.ok(partial.find(u=>u.id==='item-15').warning);assert.ok(partial.find(u=>u.id==='item-3').time>0);
 report.missingResourceRecovery=true;
 const store=JSON.parse(readFileSync(path.join(profile,'cafes.json'),'utf8'));assert.equal(store.active,fixture.id);
 assert.equal(JSON.parse(readFileSync(path.join(profile,'settings.json'),'utf8')).size,240);
 assert.deepEqual(errors,[]);record();console.log(JSON.stringify(report));
}catch(error){
 console.error(error);report.failure=String(error);
 const page=app.windows().find(p=>p.url().endsWith('/panel.html'));
 if(page){console.error(await page.locator('#error, #cafeSaved, #cafeWarnings').allTextContents());await page.screenshot({path:path.join(out,'failure.png'),timeout:3000}).catch(()=>{});}
 app.process().kill();throw error;
}finally{record();await app.close().catch(()=>{});}
