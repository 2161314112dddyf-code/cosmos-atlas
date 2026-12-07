import {test, expect} from '@playwright/test';

test('the opening star field links a screen pick and its neighbour to two catalog records', async ({page}) => {
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.goto('/');
  const stage = page.locator('.flight-interaction');
  await stage.focus();
  await stage.press('Enter');
  const archive = page.getByRole('complementary', {name:'选中星系档案'});
  const object = archive.getByRole('heading');
  await expect(object).toBeVisible();
  const firstName = await object.innerText();
  await expect(archive.getByRole('link', {name:'NASA/IPAC NED'})).toHaveAttribute('href', /ned\.ipac\.caltech\.edu/);
  await archive.getByRole('button', {name:'飞近目标'}).click();
  await expect(archive.getByRole('button', {name:'返回远景'})).toBeVisible();
  await archive.getByRole('button', {name:'前往近邻'}).click();
  await expect(object).toBeVisible();
  await expect(object).not.toHaveText(firstName);
  await page.keyboard.press('Escape');
  await expect(archive).toHaveCount(0);
});

test('star field retries failed coordinates and offers an explicit empty state', async ({page}) => {
  let first = true;
  await page.route('**/observatory/cloud?**', async route => {
    if (first) {
      first = false;
      await route.fulfill({status:503,body:'catalog unavailable'});
      return;
    }
    const id = new URL(route.request().url()).searchParams.get('release_id')!;
    await route.fulfill({body:'',contentType:'application/octet-stream',headers:{
      'X-Release-Id':id,'X-Point-Count':'0','X-Eligible-Count':'0'
    }});
  });
  await page.goto('/observatory?view=flight');
  await expect(page.getByRole('alert')).toContainText('503');
  await expect(page.locator('.flight-interaction')).toHaveCount(0);
  await page.getByRole('button',{name:'重新载入'}).click();
  await expect(page.getByText('当前快照没有可绘制星系')).toBeVisible();
  await expect(page.getByRole('button',{name:'最近的样本'})).toBeDisabled();
});
