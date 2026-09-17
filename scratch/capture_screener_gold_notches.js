const puppeteer = require('puppeteer-core');

(async () => {
    const browser = await puppeteer.launch({
        executablePath: '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser',
        headless: true,
        defaultViewport: { width: 1440, height: 900 }
    });
    const page = await browser.newPage();
    page.on('console', msg => console.log('PAGE LOG:', msg.text()));
    page.on('pageerror', err => console.log('PAGE ERROR:', err.message));

    await page.goto('http://localhost:8318/?ticker=BBCA', { waitUntil: 'networkidle0' });
    console.log('Page loaded');

    // Switch screener select to pullback
    await page.evaluate(async () => {
        const sel = document.getElementById('screener-universe-select');
        if (sel) {
            sel.value = 'pullback';
            changeScreenerUniverse('pullback');
        }
    });

    // Wait 2.5 seconds for API and rendering
    await new Promise(r => setTimeout(r, 2500));

    // Screenshot of screener matrix
    const screenerEl = await page.$('.screener-matrix-card');
    if (screenerEl) {
        await screenerEl.screenshot({ path: '/Users/alindyasaputra/.gemini/antigravity-ide/brain/8fcc6368-e49f-447e-b94e-507fd4e72c9e/brave_screener_notches_gold.png' });
        console.log('Saved screener notches screenshot');
    }

    // Now test open_low dropdown
    await page.evaluate(async () => {
        const sel = document.getElementById('screener-universe-select');
        if (sel) {
            sel.value = 'open_low';
            changeScreenerUniverse('open_low');
        }
    });

    await new Promise(r => setTimeout(r, 2000));
    if (screenerEl) {
        await screenerEl.screenshot({ path: '/Users/alindyasaputra/.gemini/antigravity-ide/brain/8fcc6368-e49f-447e-b94e-507fd4e72c9e/brave_screener_open_low.png' });
        console.log('Saved open_low screenshot');
    }

    await browser.close();
    console.log('Done');
})();
