import http.client
import json
from urllib.parse import urlsplit


class Local:
    def __init__(self, endpoint, model, timeout):
        url = urlsplit(endpoint)
        if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "::1", "localhost")
                or url.username is not None or url.query or url.fragment or url.port == 0):
            raise ValueError("use an HTTP loopback base URL, e.g. http://127.0.0.1:5001/v1")
        self.host = "127.0.0.1" if url.hostname == "localhost" else url.hostname
        self.port = url.port
        self.path = url.path.rstrip("/") + "/chat/completions"
        self.model = model
        self.timeout = timeout

    def __call__(self, messages, tools):
        body = dict(model=self.model, messages=messages, temperature=0, max_tokens=128)
        if tools:
            body["tools"] = [
                {"type": "function", "function": {
                    "name": name, "description": f"Read the {name} archive",
                    "parameters": {"type": "object", "properties": {},
                                   "additionalProperties": False}
                }} for name in tools
            ]
        conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            conn.request("POST", self.path, json.dumps(body),
                         {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise OSError(f"HTTP {response.status}")
            data = response.read(1048577)
            if len(data) > 1048576:
                raise OSError("response exceeds 1 MiB")
            msg = json.loads(data)["choices"][0]["message"]
            if msg["role"] != "assistant" or not (
                    isinstance(msg.get("content"), str) or msg.get("tool_calls")):
                raise ValueError
            return {k: msg[k] for k in ("role", "content", "tool_calls") if k in msg}
        except TimeoutError:
            raise OSError("endpoint timed out") from None
        except (ValueError, KeyError, TypeError, IndexError, RecursionError,
                http.client.HTTPException):
            raise OSError("invalid chat response") from None
        finally:
            conn.close()
