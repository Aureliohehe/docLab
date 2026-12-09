"""Local Chat Completions test service. Never imported by the running application."""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import sleep


class ModelHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200 if self.path == "/health" else 404)
        self.end_headers()

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        if self.headers.get("Authorization") != "Bearer doclab-test-only":
            self.send_error(401)
            return
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if payload["model"] != "doclab-test-model" or payload["stream"] is not True:
            self.send_error(400)
            return
        data = json.loads(payload["messages"][-1]["content"])
        sources = data["sources"]
        self.server.calls.append(data)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        second_citation = " [S2]" if data["mode"] == "question" and len(sources) > 1 else ""
        for piece in ("证据包含：", sources[0]["content"], " [S", f"1]{second_citation} [S99]"):
            self.wfile.write(("data: " + json.dumps({
                "choices": [{"delta": {"content": piece}}]
            }, ensure_ascii=False) + "\r\n\r\n").encode())
            self.wfile.flush()
            sleep(0.02)
        if "disconnect" not in data["question"]:
            self.wfile.write(b"data: [DONE]\r\n\r\n")


def model_server(port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), ModelHandler)
    server.calls = []
    return server


if __name__ == "__main__":
    with model_server(int(sys.argv[1])) as server:
        server.serve_forever()
