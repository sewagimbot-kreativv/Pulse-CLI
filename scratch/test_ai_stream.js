const http = require('http');

const data = JSON.stringify({
    message: "/dow BBCA"
});

const req = http.request({
    hostname: '127.0.0.1',
    port: 8318,
    path: '/api/command/stream',
    method: 'POST',
    headers: {
        'Content-Type': 'application/json',
        'Content-Length': data.length
    }
}, (res) => {
    let output = '';
    res.on('data', chunk => output += chunk);
    res.on('end', () => {
        console.log('AI Stream received successfully! Length:', output.length);
        console.log('Sample content:\n', output.substring(0, 300));
    });
});

req.write(data);
req.end();
