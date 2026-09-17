const { spawn } = require('child_process');
const http = require('http');

// Let's verify preset=pullback works
http.get('http://127.0.0.1:8318/api/screener/matrix?preset=pullback', (res) => {
    let data = '';
    res.on('data', chunk => data += chunk);
    res.on('end', () => {
        const json = JSON.parse(data);
        console.log('Pullback items found:', json.results.length);
        json.results.forEach(r => {
            console.log(`- ${r.ticker}: ${r.action} (${r.phase}, price=${r.price}, chg=${r.change_pct}%)`);
        });
    });
});
