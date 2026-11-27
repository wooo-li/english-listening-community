import {test, expect} from '@playwright/test';

// No AudioContext, media or service is created. A deterministic context records
// the same public Web Audio source start/stop calls as the pinned SDK scheduler.
async function clockFixture(page) {
  await page.goto('/tests/ui/fixture.html');
  await page.evaluate(async () => {
    const {RenderedAudioClock} = await import('/listening/static/receiver-render-clock.js');
    window.context = {
      currentTime:0, outputLatency:0, state:'running',
      createBufferSource() {
        return {buffer:{duration:1},playbackRate:{value:1},start(){},stop(){}};
      },
    };
    window.clock = new RenderedAudioClock(window.context);
    window.schedule = ({when=0,length=1,offset=0,duration,rate=1}={}) => {
      const source = window.context.createBufferSource();
      source.buffer = {duration:length}; source.playbackRate.value = rate;
      source.start(when, offset, duration); return source;
    };
    window.readAt = time => { window.context.currentTime=time; return window.clock.read(); };
  });
}

test('render accounting waits for source output rather than decoded or future scheduled chunks', async ({page}) => {
  await clockFixture(page);
  const result = await page.evaluate(() => {
    window.schedule({when:0,length:4}); // No permit: never credited.
    window.clock.begin('permit-a'); window.context.outputLatency=.2;
    window.schedule({when:5,length:2});
    return [window.readAt(1),window.readAt(5.1),window.readAt(5.7),window.readAt(8),window.readAt(9)];
  });
  expect(result[0]).toBe(0); expect(result[1]).toBe(0);
  expect(result[2]).toBeCloseTo(.5,6); expect(result[3]).toBeCloseTo(2,6); expect(result[4]).toBeCloseTo(2,6);
});

test('overlapping output sources count elapsed listening once', async ({page}) => {
  await clockFixture(page);
  const result = await page.evaluate(() => {
    window.clock.begin('permit-a');
    window.schedule({when:2,length:3});window.schedule({when:3,length:3});
    return [window.readAt(3),window.readAt(4),window.readAt(6),window.readAt(7)];
  });
  expect(result).toEqual([1,2,4,4]);
});

test('source stop and suspended audio time preserve the last rendered checkpoint', async ({page}) => {
  await clockFixture(page);
  const result = await page.evaluate(() => {
    window.clock.begin('permit-a');
    const source=window.schedule({when:1,length:10});
    const first=window.readAt(2.5);source.stop();
    window.context.state='suspended';
    const suspended=window.clock.read();
    const afterStop=window.readAt(10);
    return [first,suspended,afterStop];
  });
  expect(result).toEqual([1.5,1.5,1.5]);
});

test('a new permit drops stale source schedules and resets only its render total', async ({page}) => {
  await clockFixture(page);
  const result = await page.evaluate(() => {
    window.clock.begin('old');const old=window.schedule({when:1,length:20});
    const previous=window.readAt(3);window.clock.end();
    const ended=window.readAt(4);window.clock.begin('fresh');
    const beforeNew=window.readAt(10);old.stop();
    window.schedule({when:11,length:1});
    return [previous,ended,beforeNew,window.readAt(11.5),window.readAt(12.5)];
  });
  expect(result).toEqual([2,2,0,.5,1]);
});

test('render duration respects source offset, requested duration and playback rate', async ({page}) => {
  await clockFixture(page);
  const result = await page.evaluate(() => {
    window.clock.begin('permit-a');
    window.schedule({when:1,length:10,offset:2,duration:4,rate:2});
    window.schedule({when:5,length:3,offset:2,duration:10,rate:.5});
    return [window.readAt(4),window.readAt(8)];
  });
  expect(result).toEqual([2,4]);
});

test('output latency never credits a future source and repeated reads do not add time', async ({page}) => {
  await clockFixture(page);
  const result = await page.evaluate(() => {
    window.context.outputLatency=.15;window.clock.begin('permit-a');
    window.schedule({when:1,length:1});
    const values=[window.readAt(1.1),window.readAt(1.65),window.clock.read(),window.clock.read()];
    window.clock.end();return [...values,window.readAt(3)];
  });
  expect(result[0]).toBe(0);
  for(const value of result.slice(1))expect(value).toBeCloseTo(.5,6);
});
