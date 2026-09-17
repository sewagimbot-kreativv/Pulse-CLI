const { spawn } = require('child_process');
const http = require('http');

// Simple fetch to verify server is up
http.get('http://127.0.0.1:8318/api/screener/matrix?preset=watchlist', (res) => {
    let data = '';
    res.on('data', chunk => data += chunk);
    res.on('end', () => {
        console.log('Screener watchlist:', data.substring(0, 120));
    });
});
