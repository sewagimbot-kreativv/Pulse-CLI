
const puppeteer = require('puppeteer-core');
(async () => {
    const browser = await puppeteer.launch({
        executablePath: '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser',
        headless: true
    });
    const page = await browser.newPage();
    page.on('console', msg => console.log('PAGE LOG:', msg.text()));
    page.on('pageerror', err => console.log('PAGE ERROR:', err.message));
    await page.goto('http://localhost:8318/?ticker=IHSG', { waitUntil: 'networkidle0' });
    console.log('Page loaded successfully');
    
    // Check initial theme
    const t1 = await page.evaluate(() => document.documentElement.getAttribute('data-theme'));
    console.log('Initial theme:', t1);

    // Click theme toggle
    await page.click('#sidebar-theme-toggle');
    const t2 = await page.evaluate(() => document.documentElement.getAttribute('data-theme'));
    console.log('Theme after 1st click:', t2);

    await page.click('#sidebar-theme-toggle');
    const t3 = await page.evaluate(() => document.documentElement.getAttribute('data-theme'));
    console.log('Theme after 2nd click:', t3);

    // Test switchNav('assistant')
    await page.evaluate(() => switchNav('assistant'));
    console.log('switchNav assistant executed');

    // Test switchNav('screener')
    await page.evaluate(() => switchNav('screener'));
    console.log('switchNav screener executed');

    await browser.close();
})();
