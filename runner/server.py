"""The code runner: the only program of CF Coach that may start Docker containers.

    python runner/server.py

Whoever controls Docker controls the computer. So this program is separate from the backend, which
strangers can reach. It has one address, no database, no secrets and no extra packages. It answers
the backend only: on the server it is in a private network, elsewhere on 127.0.0.1.

It never writes the code to a log.
"""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from sandbox import SandboxBusy, SandboxError, TooLarge, run_code

HOST = os.environ.get("RUNNER_HOST", "127.0.0.1")
PORT = 8001
MAX_BODY_BYTES = 1_000_000


class Handler(BaseHTTPRequestHandler):
    timeout = 10  # seconds to wait for a slow sender

    def do_GET(self) -> None:  # noqa: N802  (the name is given by Python)
        self.answer(200, {"status": "ok"})  # "are you there?"

    def do_POST(self) -> None:  # noqa: N802
        # A website cannot send this type to another address without asking first, and we never
        # agree. So no page in your browser can use the runner on your own computer.
        if self.headers.get("Content-Type") != "application/json":
            return self.answer(415, {"message": "Send JSON."})
        try:
            size = int(self.headers.get("Content-Length", ""))
            if not 0 <= size <= MAX_BODY_BYTES:
                return self.answer(413, {"message": "The request is too large."})
            request = json.loads(self.rfile.read(size))
            code, program_input = request["code"], request["input"]
            if not isinstance(code, str) or not isinstance(program_input, str):
                raise TypeError
        except (ValueError, KeyError, TypeError, RecursionError):
            return self.answer(422, {"message": "Expected code and input."})

        try:
            self.answer(200, run_code(code, program_input))
        except TooLarge as error:
            self.answer(413, {"message": str(error)})
        except SandboxBusy as error:
            self.answer(429, {"message": str(error)})
        except SandboxError as error:
            self.answer(503, {"message": str(error)})

    def answer(self, status: int, body: dict | bytes) -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_request(self, code="-", size="-") -> None:
        pass  # one line for every run would only fill the log


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"The code runner listens on {HOST}:{PORT}. Stop it with Ctrl+C.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
