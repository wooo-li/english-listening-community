import {defineConfig} from '@playwright/test';

const port = Number(process.env.UI_TEST_PORT || 8765);
const chromeLaunch = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH
  ? {executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH} : {};
export default defineConfig({
  testDir: './tests/ui',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  workers: process.env.CI ? 2 : undefined,
  reporter: [['list'], ['html', {open: 'never'}]],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    browserName: 'chromium',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {name: 'desktop-light', use: {launchOptions:chromeLaunch, viewport: {width: 1280, height: 1000}, colorScheme: 'light'}},
    {name: 'mobile-light', use: {launchOptions:chromeLaunch, viewport: {width: 390, height: 844}, colorScheme: 'light'}},
    {name: 'desktop-dark', use: {launchOptions:chromeLaunch, viewport: {width: 1280, height: 1000}, colorScheme: 'dark'}},
    {name: 'firefox-desktop-light', use: {browserName:'firefox', viewport: {width:1280,height:1000}, colorScheme:'light'}},
    {name: 'firefox-mobile-light', use: {browserName:'firefox', viewport: {width:390,height:844}, colorScheme:'light'}},
    {name: 'firefox-desktop-dark', use: {browserName:'firefox', viewport: {width:1280,height:1000}, colorScheme:'dark'}},
  ],
  webServer: {
    command: `python3 -m http.server ${port} --bind 127.0.0.1`,
    url: `http://127.0.0.1:${port}/tests/ui/fixture.html`,
    reuseExistingServer: false,
  },
});
