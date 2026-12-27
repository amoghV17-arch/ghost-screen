from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading


class LocalStateServer:
    def __init__(self, port=8765):
        self.covered = True
        state = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != '/state':
                    self.send_error(404)
                    return
                payload = b'{"covered":true}' if state.covered else b'{"covered":false}'
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format, *args):
                pass

        self.server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self):
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
