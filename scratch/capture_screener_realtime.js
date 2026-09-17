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

    // Wait 2 seconds for initial screener matrix to populate
    await new Promise(r => setTimeout(r, 2000));

    // Screenshot of screener matrix card
    const screenerEl = await page.$('#screener-matrix-card');
    if (screenerEl) {
        await screenerEl.screenshot({ path: '/Users/alindyasaputra/.gemini/antigravity-ide/brain/8fcc6368-e49f-447e-b94e-507fd4e72c9e/brave_screener_realtime_live.png' });
        console.log('Saved screener realtime live screenshot');
    }

    // Switch to pullback
    await page.evaluate(async () => {
        changeScreenerUniverse('pullback');
    });

    await new Promise(r => setTimeout(r, 3000));
    if (screenerEl) {
        await screenerEl.screenshot({ path: '/Users/alindyasaputra/.gemini/antigravity-ide/brain/8fcc6368-e49f-447e-b94e-507fd4e72c9e/brave_screener_pullback_realtime.png' });
        console.log('Saved pullback realtime screenshot');
    }

    await browser.close();
    console.log('Finished capturing realtime screener');
})();
