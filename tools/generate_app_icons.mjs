// SPDX-License-Identifier: Apache-2.0
// Render the original vector artwork with the existing Playwright development dependency.
import {readFile, mkdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {chromium} from '@playwright/test';

const directory = new URL('../listening/static/icons/', import.meta.url);
await mkdir(directory, {recursive:true});
const svg = await readFile(new URL('favicon.svg', directory), 'utf8');
const browser = await chromium.launch(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
  ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH} : {});
try {
  const page = await browser.newPage({deviceScaleFactor:1});
  for (const [name, size, square] of [
    ['favicon-16.png', 16, false], ['favicon-32.png', 32, false],
    ['apple-touch-icon.png', 180, true], ['icon-192.png', 192, true],
    ['icon-512.png', 512, true],
  ]) {
    await page.setViewportSize({width:size,height:size});
    const artwork = square ? svg.replace('rx="112"', 'rx="0"') : svg;
    await page.setContent(`<style>html,body{margin:0;width:100%;height:100%}svg{display:block;width:100%;height:100%}</style>${artwork}`);
    await page.screenshot({path:fileURLToPath(new URL(name,directory)),omitBackground:!square});
  }
} finally {
  await browser.close();
}
