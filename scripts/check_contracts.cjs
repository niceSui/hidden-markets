const { chromium } = require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const data=JSON.parse(fs.readFileSync('contracts/curated.json','utf8'));
(async()=>{
 const browser=await chromium.launch({headless:true,channel:'chrome',args:['--no-sandbox']});
 const errors=[];
 try{
 for(const viewport of [{width:1280,height:800},{width:390,height:844},{width:320,height:700}]){
  const page=await browser.newPage({viewport,acceptDownloads:true});
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:8000/',{waitUntil:'domcontentloaded'});
  assert.equal(await page.locator('a[href="contracts/"]').count(),1);
  await page.locator('a[href="contracts/"]').click();
  await page.waitForURL('**/contracts/');
  assert.equal(await page.locator('.record:visible').count(),20);
  assert.equal(await page.locator('.market-filter').count(),14);
  await page.locator('#query').fill('research ship');
  assert.equal(await page.locator('.record:visible').count(),1);
  await page.locator('#query').fill('');
  await page.locator('#evidence').selectOption('api');
  assert.equal(await page.locator('.record:visible').count(),11);
  await page.locator('#evidence').selectOption('full');
  assert.equal(await page.locator('.record:visible').count(),3);
  await page.locator('#evidence').selectOption('');
  await page.locator('#awards').check();
  assert.equal(await page.locator('.record:visible').count(),17);
  await page.locator('#awards').uncheck();
  for(const t of data.themes){
   await page.locator('.market-filter').filter({hasText:'See supporting records'}).nth(data.themes.indexOf(t)).click();
   assert.equal(await page.locator('#market').inputValue(),t.market);
   assert.equal(await page.locator('.record:visible').count(),data.rows.filter(r=>r.market===t.market).length);
  }
  await page.locator('#market').selectOption('');
  const [download]=await Promise.all([page.waitForEvent('download'),page.locator('a[download]').click()]);
  const downloaded=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
  assert.deepEqual(downloaded,data);
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2);
  assert.equal(overflow,false,'Horizontal overflow at '+viewport.width);
  await page.locator('footer a[href="../"]').click();
  await page.waitForURL('http://127.0.0.1:8000/');
  await page.close();
  console.log('PASS viewport '+viewport.width+': navigation, 20 rows, search, evidence, estimated exclusion, all 14 market filters, export, no horizontal overflow, return navigation');
 }
 assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
