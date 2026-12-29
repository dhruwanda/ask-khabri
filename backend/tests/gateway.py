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


def responses_body(model, message):
    """The same answer in the shape of OpenAI's Responses API, with a reasoning item first."""
    output = [{"type": "reasoning", "id": "rs_" + uuid4().hex, "summary": [], "encrypted_content": "sealed"}]
    if message.get("pages_read"):
        output.append({"type": "web_search_call", "id": "ws_" + uuid4().hex, "status": "completed",
                       "action": {"type": "search", "query": "q",
                                  "sources": [{"type": "url", "url": url} for url in message["pages_read"]]}})
    if message["content"]:
        output.append({"type": "message", "id": "msg_" + uuid4().hex, "role": "assistant", "status": "completed",
                       "content": [{"type": "output_text", "text": message["content"], "annotations": []}]})
    for call in message.get("tool_calls", []):
        output.append({"type": "function_call", "id": "fc_" + uuid4().hex, "call_id": call["id"],
                       "status": "completed", **call["function"]})
    return {"id": "resp_" + uuid4().hex, "object": "response", "created_at": 1, "model": model, "status": "completed",
            "output": output, "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
            "usage": {"input_tokens": 8, "output_tokens": 5, "total_tokens": 13,
                      "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 2}}}


class TestGateway:
    def __init__(self):
        self.queue = []
        self.requests = []
        self.paths = []
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                gateway.requests.append(body)
                gateway.paths.append(self.path)
                if self.path not in ("/v1/chat/completions", "/v1/responses") or not gateway.queue:
                    self.send_error(400, "Unexpected model call")
                    return
                message = gateway.queue.pop(0)
                if self.path == "/v1/responses":
                    self.reply(responses_body(body["model"], message))
                    return
                response = {"id": uuid4().hex, "object": "chat.completion", "created": 1, "model": body["model"],
                            "choices": [{"index": 0, "message": message,
                                         "finish_reason": "tool_calls" if "tool_calls" in message else "stop"}],
                            "usage": {"prompt_tokens": 8, "completion_tokens": 5, "total_tokens": 13}}
                self.reply(response)

            def reply(self, response):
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

