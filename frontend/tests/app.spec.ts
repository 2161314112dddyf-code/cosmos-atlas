import {test,expect} from '@playwright/test';
import {writeFileSync} from 'node:fs';

test('full overview becomes usable within the local five-second target',async({browser})=>{
  const samples:number[]=[];
  for(let i=0;i<3;i++){
    const context=await browser.newContext({viewport:{width:1440,height:900}});
    const page=await context.newPage();const started=Date.now();
    await page.goto('http://127.0.0.1:8000/overview',{waitUntil:'domcontentloaded'});
    await expect(page.locator('.metric strong').first()).not.toHaveText('—');
    await expect(page.locator('.chart canvas').first()).toBeVisible();
    await expect(page.locator('.skeleton')).toHaveCount(0,{timeout:10000});
    samples.push(Date.now()-started);
    await page.locator('nav').getByText('星系天球',{exact:true}).click();
    await expect(page).toHaveURL(/galaxies/);
    await context.close();
  }
  writeFileSync('../reports/browser/interactive.json',JSON.stringify({executed_at:new Date().toISOString(),scope:'Three fresh browser contexts; navigation to overview metrics, chart canvas and all loaders finished, then navigation click verified; not a browser standard TTI metric',milliseconds:samples,target_ms:5000,passed:samples.every(n=>n<=5000)},null,2));
  expect(Math.max(...samples)).toBeLessThanOrEqual(5000);
});
test('eight pages and three viewport sizes have no horizontal overflow',async({page})=>{
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
  for(const size of [{width:1440,height:900},{width:1920,height:1080},{width:390,height:844}]){
    await page.setViewportSize(size);
    for(const route of ['overview','observatory','galaxies','planets','lab','crawler','pipeline','methods']){
      await page.goto('/'+route);await expect(page.locator('h1')).toBeVisible();
      await page.waitForTimeout(400);
      await expect(page.locator('.skeleton')).toHaveCount(0,{timeout:20000});
      await page.waitForTimeout(250);
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),`${route} at ${size.width}px`).toBeTruthy();
      await page.screenshot({path:`../reports/screenshots/${route}-${size.width}.png`,fullPage:true});
    }
  }
  expect(errors).toEqual([]);
});
test('observatory rotates real coordinates and filters discovery history',async({page})=>{
  await page.goto('/observatory');
  await page.getByRole('button',{name:'方向天球',exact:true}).click();
  const globe=page.getByRole('img',{name:/真实星系方向球面/});
  await expect(globe).toBeVisible();
  await globe.focus();await page.keyboard.press('ArrowRight');
  await page.getByRole('button',{name:'开始旋转'}).click();
  await expect(page.getByRole('button',{name:'暂停旋转'})).toBeVisible();
  await page.getByRole('button',{name:'暂停旋转'}).click();
  await page.getByLabel('时间图发现方法').selectOption('Transit');
  await page.getByRole('button',{name:'参数完整度',exact:true}).click();
  await page.getByLabel('完整度目录').selectOption('planets');
  await expect(page.getByText('数据请求未完成')).toHaveCount(0);
  await expect(page.getByText(/单位球面上，不表示三维空间距离/)).toBeVisible();
});
test('crawler searches saved real fields and preserves evidence on request failure',async({page,request})=>{
  const report=await (await request.get('/api/v1/crawler/status')).json();
  const successful=report.data.history.find((r:any)=>r.state==='succeeded');
  expect(successful).toBeTruthy();
  await page.goto('/crawler');
  await page.getByLabel('采集历史运行').selectOption(successful.run_id);
  await expect(page.getByText('抓取完成',{exact:true})).toBeVisible();
  await page.getByLabel('搜索抓取字段').fill('pl_rade');
  await expect(page.locator('.dictionary-table tbody code').filter({hasText:/^pl_rade$/})).toHaveCount(1);
  expect((await page.locator('.dictionary-table tbody code').allTextContents()).every(name=>name.includes('pl_rade'))).toBeTruthy();
  await expect(page.locator('.crawl-pages article')).toHaveCount(5);
  await page.route('**/api/v1/crawler/runs',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:{message:'测试：采集网络不可用'}})}));
  await page.getByRole('button',{name:'启动网页爬虫'}).click();
  await expect(page.getByRole('alert').filter({hasText:'测试：采集网络不可用'})).toBeVisible();
  await page.getByLabel('采集历史运行').selectOption(successful.run_id);
  await expect(page.getByText('抓取完成',{exact:true})).toBeVisible();
});
test('mobile navigation opens and routes',async({page})=>{
  await page.setViewportSize({width:390,height:844});await page.goto('/overview');
  await page.getByRole('button',{name:'打开导航'}).click();
  await page.locator('nav').getByText('行星与恒星系统').click();
  await expect(page).toHaveURL(/planets/);await expect(page.locator('h1')).toContainText('发现恒星');
});
test('real planet selection, galaxy filters and one release per page',async({page,request})=>{
  const catalogs=await (await request.get('/api/v1/catalogs')).json();
  test.skip(!catalogs.data.data_ready,'No published snapshot');
  const versions=new Set<string>();
  page.on('request',req=>{const u=new URL(req.url());if(u.pathname.startsWith('/api/v1/')&&u.searchParams.has('release_id'))versions.add(u.searchParams.get('release_id')!);});
  await page.goto('/planets');await page.locator('tbody .table-link').first().click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByRole('dialog').locator('dl')).toBeVisible();
  await page.keyboard.press('Escape');await expect(page.getByRole('dialog')).not.toBeVisible();
  await page.goto('/galaxies');
  await page.locator('input[name="ra_min"]').fill('350');await page.locator('input[name="ra_max"]').fill('10');
  await page.getByRole('button',{name:'应用筛选'}).click();
  await expect(page).toHaveURL(/ra_min=350/);
  await page.waitForTimeout(1500);await expect(page.getByText('数据请求未完成')).toHaveCount(0);
  expect(versions.size).toBe(1);
});
test('failed API never falls back to a chart',async({page})=>{
  await page.route('**/api/v1/catalogs*',route=>route.abort());
  await page.goto('/overview');await expect(page.getByText(/无法连接后端/)).toBeVisible();
  await expect(page.locator('.metric strong').first()).toContainText('—');
});

test('sky selection survives a distance layer change and the radial view uses that layer', async ({page}) => {
  await page.goto('/observatory?view=sky');
  const layers = page.getByLabel('全天密度距离层');
  const layerId = 'd2';
  await page.locator('.ad-overlay').focus();
  await page.keyboard.press('ArrowRight');
  const coords = await page.locator('.ad-coords').innerText();
  await layers.selectOption(layerId);
  await expect(page.locator('.ad-inset')).toBeVisible();
  await expect(page.locator('.ad-coords')).toHaveText(coords.replace(/\s+/g,' '), {useInnerText:true});
  await page.getByRole('button', {name:'径向剖面',exact:true}).click();
  await expect(page.locator('.radial-filter select')).toHaveValue(layerId);
  await expect(page.locator('.gw-inspector')).toBeVisible();
  await page.locator('.radial-filter select').selectOption('unqualified');
  await expect(page.getByRole('heading', {name:'该层缺少合格距离'})).toBeVisible();
});

test('raster error offers a retry without displaying invented points', async ({page}) => {
  let reject = true;
  await page.route('**/observatory/density/raster?**', async route => {
    if (reject) await route.fulfill({status:503,body:'test service unavailable'});
    else await route.continue();
  });
  await page.goto('/observatory?view=sky');
  await expect(page.locator('.ad-state[role=alert]')).toContainText('503');
  await expect(page.locator('.ad-raster')).toHaveCount(0);
  reject = false;
  await page.getByRole('button', {name:'重新读取',exact:true}).click();
  await expect(page.locator('.ad-inset')).toBeVisible();
});
