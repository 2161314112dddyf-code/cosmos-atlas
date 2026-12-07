import {test,expect} from '@playwright/test';

test('M51 sky field selects two measured outlines and links to both observation views',async ({page})=>{
  await page.goto('/observatory?view=outlines&ra=202.48&dec=47.22&object=MESSIER+051a');
  const selector=page.getByLabel('选择比较星系');
  await expect(selector).toBeEnabled();
  await page.getByLabel('选择比较位置 B').click();
  await selector.selectOption({label:'MESSIER 051b'});
  await expect(page.getByRole('img',{name:'M51b同角尺度轮廓'})).toBeVisible();
  await page.getByRole('link',{name:'九波段指纹'}).last().click();
  await expect(page).toHaveURL(/view=fingerprint.*051b/);
  await page.goBack();
  await page.getByRole('link',{name:'对照实拍'}).first().click();
  await expect(page).toHaveURL(/view=bands&target=M51/);
});
