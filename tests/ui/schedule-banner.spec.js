import {test, expect} from '@playwright/test';

const DAYS = ['mon','tue','wed','thu','fri','sat','sun'];
const banner = page => page.locator('[data-schedule-banner]');
const toggle = page => page.locator('[data-schedule-toggle]');
const paint = page => banner(page).evaluate(element=>({
  background:getComputedStyle(element).backgroundColor,
  border:getComputedStyle(element).borderTopColor,
  icon:getComputedStyle(element.querySelector('[data-schedule-banner-icon]')).color,
}));

test.beforeEach(async ({page}) => {
  page._scheduleErrors=[];
  page.on('pageerror',error=>page._scheduleErrors.push(error.message));
  // This fixture mounts the actual shared card. Its services are in-memory
  // acknowledgements, never an MA backend, media stream or real output device.
  await page.goto('/tests/ui/fixture.html');
  await page.waitForFunction(()=>window.ready);
});

test.afterEach(async ({page}) => {
  expect(page._scheduleErrors).toEqual([]);
  const actions=await page.evaluate(()=>window.requests.map(request=>request.message.action));
  expect(actions.every(action=>action==='save')).toBe(true);
});

async function assertFits(page) {
  const result=await banner(page).evaluate(element=>{
    const rect=element.getBoundingClientRect();
    return {left:rect.left,right:rect.right,viewport:innerWidth,
      documentWidth:document.documentElement.scrollWidth,
      contentWidth:element.scrollWidth,clientWidth:element.clientWidth};
  });
  expect(result.left).toBeGreaterThanOrEqual(-1);
  expect(result.right).toBeLessThanOrEqual(result.viewport+1);
  expect(result.documentWidth).toBeLessThanOrEqual(result.viewport+1);
  expect(result.contentWidth).toBeLessThanOrEqual(result.clientWidth+1);
}

test('saved disabled schedule is clearly visible with no read-only action',async ({page})=>{
  await expect(banner(page)).toBeVisible();
  await expect(banner(page)).toHaveAttribute('data-state','off');
  await expect(page.locator('[data-schedule-title]')).toHaveText('Scheduled playback is disabled');
  await expect(page.locator('[data-schedule-description]')).toBeHidden();
  await expect(page.locator('[data-schedule-description]')).not.toBeEmpty();
  await expect(page.locator('[data-schedule-summary]')).toBeVisible();
  await expect(toggle(page)).toBeHidden();
  await expect(banner(page).locator('button:visible,input:visible')).toHaveCount(0);
  await expect(page.locator('[data-play]')).toBeEnabled();
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(false);
  expect(await page.evaluate(()=>window.requests)).toEqual([]);
  await assertFits(page);
});

test('enabling is a local pending change until one Save is acknowledged',async ({page})=>{
  const disabledPaint=await paint(page);
  await page.locator('[data-edit]').click();
  await expect(page.locator('[data-schedule-description]')).toBeVisible();
  await expect(toggle(page)).toHaveText('Enable schedule');
  await toggle(page).click();
  await expect(banner(page)).toHaveAttribute('data-state','pending-on');
  await expect(page.locator('[data-schedule-title]')).toHaveText('Scheduled playback will be enabled');
  await expect(toggle(page)).toHaveText('Undo enable');
  const pendingPaint=await paint(page);
  expect(pendingPaint.background).not.toBe(disabledPaint.background);
  expect(pendingPaint.border).not.toBe(disabledPaint.border);
  expect(pendingPaint.icon).not.toBe(disabledPaint.icon);
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(false);
  expect(await page.evaluate(()=>window.requests)).toEqual([]);
  await assertFits(page);

  await page.locator('[data-save]').click();
  const requests=await page.evaluate(()=>window.requests);
  expect(requests).toHaveLength(1);
  expect(requests[0].message).toMatchObject({action:'save',expected_revision:5,config:{enabled:true}});
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(false);
  await expect(banner(page)).toHaveAttribute('data-state','pending-on');
  await expect(toggle(page)).toBeDisabled();
  await page.evaluate(()=>window.ack({next_run:'2026-11-12T18:00:00+00:00'}));
  await expect(page.locator('[data-editor]')).toBeHidden();
  await expect(page.locator('[data-schedule-description]')).toBeHidden();
  await expect(banner(page)).toHaveAttribute('data-state','on');
  await expect(page.locator('[data-schedule-title]')).toHaveText('Scheduled playback is enabled');
  expect(await paint(page)).toEqual(pendingPaint);
  await expect(toggle(page)).toBeHidden();
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(true);
  expect(await page.evaluate(()=>window.requests.map(request=>request.message.action))).toEqual(['save']);
});

test('pending disable followed by Cancel retains the saved enabled schedule',async ({page})=>{
  const disabledPaint=await paint(page);
  await page.evaluate(()=>{
    const config={...window.payload.config,enabled:true};
    window.update({config,draft:structuredClone(config),next_run:'2026-11-12T18:00:00+00:00'});
  });
  await expect(banner(page)).toHaveAttribute('data-state','on');
  await page.locator('[data-edit]').click();
  await expect(page.locator('[data-schedule-description]')).toBeVisible();
  await expect(toggle(page)).toHaveText('Disable schedule');
  await toggle(page).click();
  await expect(banner(page)).toHaveAttribute('data-state','pending-off');
  await expect(page.locator('[data-schedule-title]')).toHaveText('Scheduled playback will be disabled');
  await expect(toggle(page)).toHaveText('Undo disable');
  expect(await paint(page)).toEqual(disabledPaint);
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(true);
  expect(await page.evaluate(()=>window.requests)).toEqual([]);
  await page.locator('[data-cancel]').click();
  await expect(page.locator('[data-schedule-description]')).toBeHidden();
  await expect(banner(page)).toHaveAttribute('data-state','on');
  await expect(page.locator('[data-schedule-title]')).toHaveText('Scheduled playback is enabled');
  await expect(toggle(page)).toBeHidden();
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(true);
  expect(await page.evaluate(()=>window.requests)).toEqual([]);
  await page.locator('[data-edit]').click();
  await expect(toggle(page)).toHaveText('Disable schedule');
});

test('Undo enable restores the original off state without making a save request',async ({page})=>{
  await page.locator('[data-edit]').click();
  await toggle(page).click();
  await expect(banner(page)).toHaveAttribute('data-state','pending-on');
  await toggle(page).click();
  await expect(banner(page)).toHaveAttribute('data-state','off');
  await expect(toggle(page)).toHaveText('Enable schedule');
  await expect(page.locator('[data-save]')).toBeDisabled();
  expect(await page.evaluate(()=>window.requests)).toEqual([]);
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(false);
});

test('all seven day rules can be edited and saved while the overall schedule stays off',async ({page})=>{
  await page.locator('[data-edit]').click();
  await expect(banner(page)).toHaveAttribute('data-state','off');
  for (const [index,day] of DAYS.entries()) {
    const start=page.locator(`[data-day="${day}"][data-kind="start"]`);
    const minutes=page.locator(`[data-day="${day}"][data-kind="minutes"]`);
    await expect(start).toBeEnabled();
    await expect(minutes).toBeEnabled();
    await start.fill(`17:${String(index+10).padStart(2,'0')}`);
    await minutes.fill(String(index+20));
  }
  expect(await page.evaluate(()=>window.requests)).toEqual([]);
  expect(await page.evaluate(()=>window.payload.config.days.mon.start)).toBe('18:00');
  await page.locator('[data-save]').click();
  const message=await page.evaluate(()=>window.requests[0].message);
  expect(message.action).toBe('save');
  expect(message.config.enabled).toBe(false);
  for (const [index,day] of DAYS.entries()) {
    expect(message.config.days[day]).toMatchObject({start:`17:${String(index+10).padStart(2,'0')}`,minutes:index+20});
  }
  await page.evaluate(()=>window.ack());
  await expect(banner(page)).toHaveAttribute('data-state','off');
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(false);
});

test('Chinese pending schedule copy fits and language changes preserve the local choice',async ({page})=>{
  await page.evaluate(()=>{window.hassLanguage='zh-Hans';window.update();});
  await expect(page.locator('[data-schedule-title]')).toHaveText('熏听已停用');
  await expect(page.locator('[data-schedule-description]')).toBeHidden();
  await expect(page.locator('[data-schedule-description]')).toHaveText('当前不会自动播放。仍可使用“立即播放”。');
  await page.locator('[data-edit]').click();
  await expect(page.locator('[data-schedule-description]')).toBeVisible();
  await expect(toggle(page)).toHaveText('启用熏听');
  await toggle(page).click();
  await expect(banner(page)).toHaveAttribute('data-state','pending-on');
  await expect(page.locator('[data-schedule-title]')).toHaveText('熏听待启用');
  await expect(page.locator('[data-schedule-description]')).toHaveText('保存计划后启用熏听。仍可使用“立即播放”。');
  await expect(toggle(page)).toHaveText('撤销启用');
  await assertFits(page);
  await page.evaluate(()=>{window.hassLanguage='en';window.update();});
  await expect(banner(page)).toHaveAttribute('data-state','pending-on');
  await expect(toggle(page)).toHaveText('Undo enable');
  expect(await page.evaluate(()=>window.payload.config.enabled)).toBe(false);
  expect(await page.evaluate(()=>window.requests)).toEqual([]);
});
