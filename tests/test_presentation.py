import gzip
import http.client
import threading
import unittest
from mfgbench.presentation import local_server, render_page
from mfgbench.audit import require_equal
from mfgbench.jsonio import load_json
from mfgbench.story import transcript


class BrowserBoundary(unittest.TestCase):
    def test_offline_page(self):
        body = render_page()
        self.assertIn("<title>Manufacturing", body)
        self.assertIn("Rail, Ø", body)
        self.assertIn("class Observer", body)
        self.assertNotIn("<script src", body)

    def test_live_delivery_loses_reply_only_after_commit(self):
        with local_server(0) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.04})
            thread.start()
            try:
                host, port = server.server_address

                def post(index, adapter="json+gzip", origin=None):
                    url = "/event/" + "3" * 32 + "/" + str(index) + "/" + adapter
                    conn = http.client.HTTPConnection(host, port, timeout=15)
                    try:
                        conn.request(
                            "POST", url, headers={"Origin": origin or f"http://{host}:{port}"}
                        )
                        r = conn.getresponse()
                        return r.status, dict(r.getheaders()), r.read()
                    finally:
                        conn.close()

                self.assertEqual(post(0, origin="http://else.invalid")[0], 403)
                self.assertEqual(post(1)[0], 409)
                self.assertEqual(post(0, "serde")[0], 404)
                for index, data in enumerate(transcript()):
                    if index == 4:
                        with self.assertRaises(
                            (http.client.RemoteDisconnected, ConnectionResetError)
                        ):
                            post(index)
                        continue
                    status, headers, body = post(index)
                    self.assertEqual(status, 200)
                    self.assertEqual(int(headers["X-Effects"]), data["effects"])
                    require_equal(data["frame"], load_json(gzip.decompress(body)))
                self.assertFalse(server.sessions)
            finally:
                server.shutdown()
                thread.join(5)
