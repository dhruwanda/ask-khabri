"""A loopback model endpoint for exercising LangChain's real HTTP and tool schemas."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from uuid import uuid4


def calls(*operations):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": uuid4().hex, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
        for name, args in operations
    ]}


def answer(text="Done."):
    return {"role": "assistant", "content": text}


class TestGateway:
    def __init__(self):
        self.queue = []
        self.requests = []
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                gateway.requests.append(body)
                if self.path != "/v1/chat/completions" or not gateway.queue:
                    self.send_error(400, "Unexpected model call")
                    return
                message = gateway.queue.pop(0)
                response = {"id": uuid4().hex, "object": "chat.completion", "created": 1, "model": body["model"],
                            "choices": [{"index": 0, "message": message,
                                         "finish_reason": "tool_calls" if "tool_calls" in message else "stop"}],
                            "usage": {"prompt_tokens": 8, "completion_tokens": 5, "total_tokens": 13}}
                encoded = json.dumps(response).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

