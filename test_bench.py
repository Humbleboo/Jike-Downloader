import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from bench import benchmark, sample, InvalidDownload


class Server(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *args):
        pass

    def do_GET(self):
        first, last = map(int, self.headers["Range"][6:].split("-"))
        self.send_response(200 if self.path == "/ignore" else 206)
        if self.path != "/" or last == first:
            self.send_header("Connection", "close")
        self.send_header("Content-Range", f"bytes {first}-{last}/16777216")
        self.send_header("ETag", "test")
        self.send_header("Content-Length", str(0 if self.path == "/short" else last-first+1))
        self.end_headers()
        left = last-first+1
        if self.path == "/short":
            return
        while left:
            count = min(8192, left)
            time.sleep(count/524288)
            self.wfile.write(bytes(count))
            left -= count


class BenchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class LocalServer(ThreadingHTTPServer):
            request_queue_size = 32
        cls.server = LocalServer(("127.0.0.1", 0), Server)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_invalid(self):
        for path in ["/short", "/ignore"]:
            with self.assertRaises(InvalidDownload):
                sample(self.url+path, {}, 0, 0)
        with self.assertRaises(InvalidDownload):
            sample(self.url, {}, 0, 0, tag="other")

    def test_local_only(self):
        report = benchmark(self.url, {}, 524288)
        self.assertEqual(len(report["rounds"]), 8)
        self.assertEqual(report["summary"][1]["ratio"], 1)


if __name__ == "__main__":
    unittest.main()
