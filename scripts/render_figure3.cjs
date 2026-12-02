// Render our local SVG only. No network access, package changes or model execution.
const path = require('path');
const {pathToFileURL} = require('url');
const {chromium} = require(path.join(process.argv[2], 'playwright'));
(async () => {
  const root = path.resolve(__dirname, '..');
  const dir = path.join(root, 'docs/figures/figure-3');
  const browser = await chromium.launch({executablePath: 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', headless: true});
  try {
    const page = await browser.newPage({viewport: {width: 1500, height: 1300}, deviceScaleFactor: 2});
    await page.route('**/*', route => route.request().url().startsWith('file:') ? route.continue() : route.abort());
    await page.goto(pathToFileURL(path.join(dir, 'figure-3-ppo-learning.html')).href);
    await page.evaluate(() => document.fonts.ready);
    const qa = await page.evaluate(() => {
      const frame = document.querySelector('svg').getBoundingClientRect();
      return {fontsReady: document.fonts.status,
        overflow: [...document.querySelectorAll('svg text')].filter(t => {const b = t.getBoundingClientRect(); return b.left < frame.left - 0.5 || b.top < frame.top - 0.5 || b.right > frame.right + 0.5 || b.bottom > frame.bottom + 0.5;}).map(t => t.textContent)};
    });
    if (qa.overflow.length) throw new Error(JSON.stringify(qa));
    await page.locator('svg').screenshot({path: path.join(dir, 'figure-3-ppo-learning.png')});
    await page.pdf({path: path.join(root, 'output/pdf/figure-3-ppo-learning.pdf'), width: '178mm', height: '152.571mm', margin: {top: 0, right: 0, bottom: 0, left: 0}, printBackground: true, preferCSSPageSize: true});
    process.stdout.write(JSON.stringify(qa));
  } finally { await browser.close(); }
})().catch(e => {process.stderr.write(String(e)); process.exitCode = 1;});
