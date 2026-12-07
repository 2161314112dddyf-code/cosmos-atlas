import {test,expect} from '@playwright/test';

test('registered images support an accessible split, target change and catalogue overlay', async ({page}) => {
  await page.goto('/observatory?view=bands&target=M81');
  const split=page.getByRole('slider',{name:'左右波段比较分界'});
  await expect(split).toBeVisible();
  await split.focus();
  await split.press('End');
  await expect(split).toHaveValue('100');
  await expect(page.locator('.bv-plane img').first()).toHaveCSS('clip-path','inset(0px 0px 0px 100%)');
  await page.getByLabel('右侧波段').selectOption('mips24');
  await expect(split).toBeVisible();
  const images=page.locator('.bv-plane img');
  await expect(images).toHaveCount(2);
  expect(await images.evaluateAll(els=>els.every(e=>(e as HTMLImageElement).naturalWidth>500))).toBe(true);
  await page.getByRole('button',{name:/M51/}).click();
  await expect(page).toHaveURL(/target=M51/);
  await expect(split).toBeVisible();
  await page.locator('.bv-body input[type=checkbox]').check();
  await expect(page.locator('svg.bv-contour')).toBeVisible();
  await page.setViewportSize({width:390,height:844});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('a missing SINGS manifest can be retried without placeholder imagery',async ({page})=>{
  let fail=true;
  await page.route('**/observations/sings.json*',route=>fail?route.fulfill({status:503,body:''}):route.continue());
  await page.goto('/observatory?view=bands');
  await expect(page.getByRole('alert')).toContainText('无法读取');
  await expect(page.locator('.bv-plane img')).toHaveCount(0);
  fail=false;
  await page.getByRole('button',{name:'重试'}).click();
  await expect(page.getByRole('slider',{name:'左右波段比较分界'})).toBeVisible();
});
