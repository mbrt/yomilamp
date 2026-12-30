"""A stand-in for the Claude API, behind the real SDK."""
import json
import re

import anthropic
import httpx2

TIME = "2026-12-22T18:00:00Z"


class Stub:
    def __init__(self):
        self.batches, self.deleted, self.names, self.ended = {}, [], [], True
        self.answer = lambda n, text: {"id": n, "translation": f"EN {text}", "notes": []}
        self.edit = lambda key, result: result  # change the result of a request
        self.fail = lambda method, path: None  # return a response or raise an error
        self.after = lambda method, path: None  # the same, after the request had its effect

    def client(self):
        return anthropic.Anthropic(api_key="test", max_retries=0, http_client=httpx2.Client(transport=httpx2.MockTransport(self.handle)))

    def handle(self, request):
        path, body = request.url.path, json.loads(request.content or b"null")
        early = self.fail(request.method, path)
        if early:
            return early
        response = self.respond(request.method, path, body)
        return self.after(request.method, path) or response

    def respond(self, method, path, body):
        if path == "/v1/messages":
            self.names.append(body)
            if "German book" in body["messages"][0]["content"]:
                return httpx2.Response(200, json=self.message({"names": [{"english": "Leni", "german": "Leni"}]}))
            return httpx2.Response(200, json=self.message({"names": [{"english": "Kaneda", "japanese": "金田"}, {"english": "x", "japanese": "無関係"}]}))
        if path == "/v1/messages/batches" and method == "POST":
            key = f"msgbatch_{len(self.batches) + 1}"
            self.batches[key] = body["requests"]
            return httpx2.Response(200, json=self.batch(key))
        if path == "/v1/messages/batches":
            return httpx2.Response(200, json={"data": [self.batch(k) for k in reversed(self.batches)], "has_more": False, "first_id": None, "last_id": None})
        key = path.split("/")[4]
        if method == "DELETE":
            self.deleted.append(key)
            return httpx2.Response(200, json={"id": key, "type": "message_batch_deleted"})
        if path.endswith("/results"):
            lines = [json.dumps({"custom_id": r["custom_id"], "result": self.edit(r["custom_id"], self.result(r))}) for r in reversed(self.batches[key])]
            return httpx2.Response(200, content="\n".join(lines).encode())
        return httpx2.Response(200, json=self.batch(key))

    def result(self, request):
        text = request["params"]["messages"][0]["content"]
        inside = re.search(r"<sentences>\n(.*)\n</sentences>", text, re.S)[1]
        found = [re.match(r"(\d+)\. (.*)", line).groups() for line in inside.split("\n")]
        return {"type": "succeeded", "message": self.message({"sentences": [self.answer(int(n), t) for n, t in found]})}

    def message(self, answer, stop="end_turn"):
        return {"id": "msg", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": stop, "stop_sequence": None,
                "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": json.dumps(answer, ensure_ascii=False)}],
                "usage": {"input_tokens": 1000, "output_tokens": 500}}

    def batch(self, key):
        n = len(self.batches[key])
        return {"id": key, "type": "message_batch", "processing_status": "ended" if self.ended else "in_progress",
                "request_counts": {"processing": 0 if self.ended else n, "succeeded": n if self.ended else 0, "errored": 0, "canceled": 0, "expired": 0},
                "created_at": "2099-01-01T00:00:00Z", "expires_at": "2099-01-02T00:00:00Z", "ended_at": TIME if self.ended else None,
                "archived_at": None, "cancel_initiated_at": None, "results_url": f"https://api.anthropic.com/v1/messages/batches/{key}/results" if self.ended else None}
