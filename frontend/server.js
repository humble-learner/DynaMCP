const http = require('http');
const fs = require('fs');
const path = require('path');
const url = require('url');

const PORT = 8003;
const HOST = '0.0.0.0'; // Listen on all network interfaces

const server = http.createServer((req, res) => {
  // Parse request path
  const parsedUrl = url.parse(req.url);
  let pathname = parsedUrl.pathname;

  // Default homepage
  if (pathname === '/') {
    pathname = '/home.html';
  }

  // Build file path
  const filePath = path.join(__dirname, pathname);

  // Define MIME types
  const mimeTypes = {
    '.html': 'text/html',
    '.css': 'text/css',
    '.js': 'application/javascript',
    '.json': 'application/json',
    '.png': 'image/png',
    '.jpg': 'image/jpg',
    '.gif': 'image/gif',
    '.svg': 'image/svg+xml',
    '.ico': 'image/x-icon'
  };

  // Get file extension
  const extname = path.extname(filePath).toLowerCase();
  const contentType = mimeTypes[extname] || 'application/octet-stream';

  // Read and return file
  fs.readFile(filePath, (err, content) => {
    if (err) {
      if (err.code === 'ENOENT') {
        // File not found
        res.writeHead(404, { 'Content-Type': 'text/html' });
        res.end('<h1>404 Not Found</h1>');
      } else {
        // Server error
        res.writeHead(500);
        res.end(`Server Error: ${err.code}`);
      }
    } else {
      // File read successfully
      res.writeHead(200, { 'Content-Type': contentType });
      res.end(content, 'utf-8');
    }
  });
});

server.listen(PORT, HOST, () => {
});

// Handle shutdown events
process.on('SIGTERM', () => {
  server.close(() => {
  });
});

process.on('SIGINT', () => {
  server.close(() => {
  });
});
