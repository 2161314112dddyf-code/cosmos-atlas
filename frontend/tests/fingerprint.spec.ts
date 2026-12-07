import {test,expect} from '@playwright/test';

test('fingerprint accepts a catalogue name, switches scale and compares another object', async ({page})=>{
  await page.goto('/observatory?view=fingerprint&object=MESSIER%20031');
  const section=page.getByRole('region',{name:'九波段测光指纹'});
  const band=section.getByRole('region',{name:'当前波段读数'});
  await expect(band).toBeVisible({timeout:20000});
  await expect(section.getByRole('button',{name:'选择星系 A'})).toContainText('M31');
  await section.getByRole('button',{name:'W1 归一化',exact:true}).click();
  await section.getByRole('button',{name:'查看 W1 波段'}).click();
  await expect(band.locator('.fp-reading-0')).toHaveText('1');
  await expect(band.locator('.fp-reading-1')).toHaveText('1');
  await section.getByRole('button',{name:'选择星系 B'}).click();
  const search=section.getByRole('textbox',{name:'查找星系 B'});
  await search.fill('m87');
  await expect(section.getByRole('button',{name:'MESSIER 087',exact:true})).toBeVisible();
  await search.press('Enter');
  await expect(section.getByRole('button',{name:'选择星系 B'})).toContainText('M87');
  await expect(band).toBeVisible();
  await section.getByRole('button',{name:'交换比较对象'}).click();
  await expect(section.getByRole('button',{name:'选择星系 A'})).toContainText('M87');
  await expect(band).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('fingerprint offers retry when the catalogue or network is unavailable',async({page})=>{
  await page.route('**/api/v1/observatory/photometry?**',r=>r.fulfill({status:503,body:'unavailable'}));
  await page.goto('/observatory?view=fingerprint');
  await expect(page.getByRole('alert')).toContainText('503');
  await expect(page.getByRole('button',{name:'重试',exact:true})).toBeVisible();
  await expect(page.locator('.fp-plot svg')).toHaveCount(0);
});
