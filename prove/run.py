"""A real openevolve run with a stand-in model. Every third proposal is broken."""

import http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time

ERRORS = {
    "exception": "{'combined_score': 0.0, 'error': e}",
    "text": "{'combined_score': 0.0, 'error': str(e)}",
}
SCORES = {"float": "score", "torch": "__import__('torch').tensor(score)"}
calls = 0


class Model(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        global calls
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        calls += 1
        value = "1 / 0" if calls % 3 == 0 else str(calls)
        text = f"```python\n# EVOLVE-BLOCK-START\ndef f():\n    return {value}\n# EVOLVE-BLOCK-END\n```"
        body = json.dumps(
            {
                "id": "x",
                "object": "chat.completion",
                "created": 1,
                "model": "m",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": text},
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


server = http.server.HTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=server.serve_forever, daemon=True).start()
for error, score in (("text", "float"), ("exception", "float"), ("text", "torch")):
    calls = 0
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "p.py").write_text("# EVOLVE-BLOCK-START\ndef f():\n    return 0\n# EVOLVE-BLOCK-END\n")
    (d / "e.py").write_text(
        "import runpy\ndef evaluate(path):\n    try:\n        score = float(runpy.run_path(path)['f']()) / 100\n"
        f"        return {{'combined_score': {SCORES[score]}}}\n    except Exception as e:\n        return {ERRORS[error]}\n"
    )
    (d / "c.yaml").write_text(
        f"checkpoint_interval: 2\ndiff_based_evolution: false\nllm:\n  api_base: http://127.0.0.1:{server.server_port}/v1\n  primary_model: m\n"
        "  retries: 0\ndatabase:\n  num_islands: 1\nevaluator:\n  parallel_evaluations: 1\n  cascade_evaluation: false\n"
    )
    t = time.time()
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "openevolve.cli",
            str(d / "p.py"),
            str(d / "e.py"),
            "--config",
            str(d / "c.yaml"),
            "--iterations",
            "10",
            "--output",
            str(d / "out"),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        env={**os.environ, "OPENAI_API_KEY": "x"},
    )
    log = r.stdout + r.stderr
    info = d / "out/best/best_program_info.json"
    cps = sorted(
        (int(p.name.split("_")[1]) for p in (d / "out/checkpoints").glob("checkpoint_*"))
        if (d / "out/checkpoints").exists()
        else []
    )
    whole = [c for c in cps if (d / f"out/checkpoints/checkpoint_{c}/metadata.json").exists()]
    print(
        f"\n=== error as {error}, score as {score}: exit {r.returncode}, {calls} model calls, {time.time()-t:.0f}s"
    )
    print("checkpoint folders", cps, "with metadata", whole)
    print("best/:", json.loads(info.read_text())["metrics"] if info.exists() else "NOT WRITTEN")
    for line in dict.fromkeys(
        l.split(" - ")[-1][:170] for l in log.splitlines() if "serializable" in l
    ):
        print("  log:", line)
