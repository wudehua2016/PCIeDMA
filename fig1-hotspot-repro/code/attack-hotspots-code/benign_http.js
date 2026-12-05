const http = require('http');
const fs = require('fs');
const buf = fs.readFileSync('/tmp/opencode/httpdir/big.bin');
http.createServer((req, res) => {
  res.writeHead(200, { 'Content-Length': buf.length });
  res.end(buf);
}).listen(18081, '127.0.0.1');
