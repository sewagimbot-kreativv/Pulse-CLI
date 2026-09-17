const puppeteer = require('puppeteer-core');

(async () => {
    try {
        const browser = await puppeteer.launch({
            executablePath: '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser',
            headless: true,
            args: ['--no-sandbox', '--disable-setuid-sandbox']
        });
        const page = await browser.newPage();
        await page.setViewport({ width: 1440, height: 2800 });

        page.on('console', msg => console.log('PAGE LOG:', msg.text()));
        page.on('pageerror', err => console.log('PAGE ERROR:', err.message));

        console.log('Navigating to http://localhost:8318/?ticker=BBCA ...');
        await page.goto('http://localhost:8318/?ticker=BBCA', { waitUntil: 'networkidle2', timeout: 30000 });
        await new Promise(r => setTimeout(r, 4000));

        const dataBBCA = await page.evaluate(() => {
            return {
                bento1_title: document.getElementById('hero-thesis-title')?.innerText,
                bento1_sub: document.getElementById('hero-thesis-sub')?.innerText,
                bento1_conf: document.getElementById('radial-confidence-val')?.innerText,
                bento2_dow: document.getElementById('bar-dow-val')?.innerText,
                bento2_flow: document.getElementById('bar-flow-val')?.innerText,
                bento2_kalman: document.getElementById('bar-kalman-val')?.innerText,
                bento3_rr: document.getElementById('bento-rr-ratio')?.innerText,
                bento3_sup: document.getElementById('hero-lvl-support')?.innerText,
                bento3_piv: document.getElementById('hero-lvl-pivot')?.innerText,
                bento3_res: document.getElementById('hero-lvl-resistance')?.innerText,
                bento3_inv: document.getElementById('hero-lvl-invalidation')?.innerText,
                bento3_action: document.getElementById('bento-action-pill')?.innerText,
                donut_vol: document.getElementById('broker-donut-total-vol')?.innerText,
                pct_foreign: document.getElementById('pct-foreign')?.innerText,
                pct_domestic: document.getElementById('pct-domestic')?.innerText,
                pct_retail: document.getElementById('pct-retail')?.innerText,
                treemap_count: document.getElementById('broker-treemap-tiles')?.children.length,
                vol_profile_count: document.getElementById('vol-profile-rows')?.children.length,
                screener_rows: document.getElementById('screener-matrix-tbody')?.children.length,
                screener_width: document.getElementById('screener-matrix-card')?.offsetWidth,
                assistant_width: document.getElementById('ai-assistant-card')?.offsetWidth
            };
        });

        console.log('BBCA Evaluation:', JSON.stringify(dataBBCA, null, 2));

        await page.screenshot({ path: '/Users/alindyasaputra/.gemini/antigravity-ide/brain/8fcc6368-e49f-447e-b94e-507fd4e72c9e/verify_bbca_fixed.png', fullPage: true });
        console.log('Saved verify_bbca_fixed.png');

        // Now test TLKM
        console.log('Testing TLKM switch...');
        await page.evaluate(() => {
            loadStockData('TLKM', '3mo');
            loadBrokerSummary('TLKM');
        });
        await new Promise(r => setTimeout(r, 4000));

        const dataTLKM = await page.evaluate(() => {
            return {
                ticker: document.getElementById('symbol-display')?.innerText,
                bento1_title: document.getElementById('hero-thesis-title')?.innerText,
                bento1_conf: document.getElementById('radial-confidence-val')?.innerText,
                bento3_piv: document.getElementById('hero-lvl-pivot')?.innerText,
                donut_vol: document.getElementById('broker-donut-total-vol')?.innerText,
                treemap_count: document.getElementById('broker-treemap-tiles')?.children.length,
                vol_profile_count: document.getElementById('vol-profile-rows')?.children.length
            };
        });

        console.log('TLKM Evaluation:', JSON.stringify(dataTLKM, null, 2));
        await page.screenshot({ path: '/Users/alindyasaputra/.gemini/antigravity-ide/brain/8fcc6368-e49f-447e-b94e-507fd4e72c9e/verify_tlkm_fixed.png', fullPage: true });
        console.log('Saved verify_tlkm_fixed.png');

        await browser.close();
        console.log('Verification completed successfully!');
    } catch (e) {
        console.error('Error during verification:', e);
    }
})();
