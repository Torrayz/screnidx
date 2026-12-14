import { chromium } from 'playwright';

const browser = await chromium.launch({ headless: true });
const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
const errors = [];
page.on('pageerror', error => errors.push(`pageerror: ${error.message}`));
page.on('console', message => { if (message.type() === 'error') errors.push(`console: ${message.text()}`); });

const baseUrl = process.env.NQ_BROWSER_URL || 'http://127.0.0.1:5174/';
await page.goto(baseUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });
await page.waitForSelector('.mobile-bottom-nav, #auth-form', { timeout: 90000 });
if (await page.locator('#auth-form').count()) {
  await page.locator('#auth-user').fill('e2e-owner');
  await page.locator('#auth-pass').fill('browser-test-password-123');
  await page.locator('#auth-form button[type="submit"]').click();
  await page.waitForSelector('.mobile-bottom-nav', { timeout: 90000 });
}
await page.waitForSelector('#loading-overlay', { state: 'detached', timeout: 90000 });
await page.locator('.overview-shell').waitFor();
for (const width of [360, 390]) {
  await page.setViewportSize({width, height:844});
  await page.locator('.mobile-bottom-nav [data-page="discover"]').click();
  await page.locator('.watchlist-item').first().click();
  await page.locator('#stock-header').waitFor();
  await page.locator('.asset-context').waitFor();
  await page.locator('.tab-btn[data-tab="entry"]').scrollIntoViewIfNeeded();
  await page.locator('.tab-btn[data-tab="entry"]').click();
  await page.locator('.tab-btn.active[data-tab="entry"]').waitFor();
  await page.locator('#tab-content').waitFor();
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) throw new Error(`Horizontal overflow at ${width}px`);
  await page.goBack();
  await page.locator('#watchlist').waitFor();
  await page.locator('.mobile-bottom-nav [data-page="overview"]').click();
}
await page.locator('.mobile-bottom-nav [data-page=trading]').click();
await page.waitForSelector('.terminal-fields', { timeout: 30000 });

const result = await page.locator('#paper-price').evaluate(element => {
  const style = getComputedStyle(element);
  return {
    value: element.value,
    color: style.color,
    fill: style.webkitTextFillColor,
    background: style.backgroundColor,
    visibility: style.visibility,
    display: style.display,
  };
});
const labels = await page.locator('.terminal-fields label').allTextContents();
const navVisible = await page.locator('.mobile-bottom-nav [data-page=wallet]').isVisible();

if (!result.value) throw new Error('Price input has no rendered value');
if (result.color === 'rgb(0, 0, 0)' || result.fill === 'rgb(0, 0, 0)') throw new Error(`Form text is black: ${JSON.stringify(result)}`);
if (result.visibility === 'hidden' || result.display === 'none') throw new Error(`Form input is not visible: ${JSON.stringify(result)}`);
if (!labels.some(label => label.includes('Tipe order'))) throw new Error(`Order fields missing: ${labels.join(' | ')}`);
if (!navVisible) throw new Error('Wallet navigation is not visible');
await page.locator('#paper-submit').click();
await page.getByRole('dialog').getByText('1 lot / 100 lembar').waitFor();
await page.getByRole('button', {name:'Batalkan', exact:true}).click();
await page.locator('#paper-order-type').selectOption('limit');
await page.locator('#paper-price').fill('1');
await page.locator('#paper-submit').click();
await page.getByRole('dialog').getByRole('button',{name:'Konfirmasi order'}).click();
await page.getByText('Limit order tersimpan. Status: pending.').waitFor();
await page.locator('.cancel-order').first().click();

await page.locator('.mobile-bottom-nav [data-page=wallet]').click();
await page.waitForSelector('.wallet-shell', { timeout: 30000 });
const walletTitle = await page.locator('.wallet-shell h1').textContent();
if (!walletTitle?.includes('Dompet')) throw new Error('Wallet workspace did not render');

if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) throw new Error('Dompet melampaui viewport mobile');
await page.setViewportSize({width:1440,height:1000});
await page.locator('.workspace-btn[data-page=trading]').click();
await page.locator('#paper-submit').waitFor();
console.log(JSON.stringify({ form: result, labels, walletTitle, errors }, null, 2));
if (errors.length) process.exitCode = 1;
await browser.close();
