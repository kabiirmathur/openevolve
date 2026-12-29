"""A real openevolve run with a stand-in model. The third proposal reaches the target score."""

import http.server, json, os, pathlib, subprocess, sys, tempfile, threading

calls = 0


class Model(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        global calls
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        calls += 1
        text = f"```python\n# EVOLVE-BLOCK-START\ndef f():\n    return {calls}\n# EVOLVE-BLOCK-END\n```"
        message = {"role": "assistant", "content": text}
        body = json.dumps(
            {
                "id": "x",
                "object": "chat.completion",
                "created": 1,
                "model": "m",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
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
for artifact in ("'case 7'", "{7}", "{7} if score else 'ok'"):
    calls = 0
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "p.py").write_text("# EVOLVE-BLOCK-START\ndef f():\n    return 0\n# EVOLVE-BLOCK-END\n")
    (d / "e.py").write_text(
        "import runpy\nfrom openevolve.evaluation_result import EvaluationResult\ndef evaluate(path):\n"
        "    score = runpy.run_path(path)['f']() / 100\n"
        f"    return EvaluationResult(metrics={{'combined_score': score}}, artifacts={{'failed': {artifact}}})\n"
    )
    (d / "c.yaml").write_text(
        "checkpoint_interval: 2\ndiff_based_evolution: false\nllm:\n"
        f"  api_base: http://127.0.0.1:{server.server_port}/v1\n  primary_model: m\n  retries: 0\n"
        "database:\n  num_islands: 1\nevaluator:\n  parallel_evaluations: 1\n  cascade_evaluation: false\n"
        "evolution_trace:\n  enabled: true\n"
    )
    command = [sys.executable, "-m", "openevolve.cli", str(d / "p.py"), str(d / "e.py")]
    command += ["--config", str(d / "c.yaml"), "--iterations", "10", "--target-score", "0.03"]
    env = {**os.environ, "OPENAI_API_KEY": "x"}
    r = subprocess.run(
        command + ["--output", str(d / "out")], capture_output=True, text=True, timeout=300, env=env
    )
    log = r.stdout + r.stderr
    traces = [p for p in (d / "out").rglob("*trace*.jsonl")]
    print(f"\n=== artifact {artifact}: exit {r.returncode}, {calls} model calls")
    print("trace lines:", [len(p.read_text().splitlines()) for p in traces])
    print("best/ written:", (d / "out/best/best_program_info.json").exists())
    wanted = [l for l in log.splitlines() if "serializable" in l or "Target score" in l]
    for line in dict.fromkeys(l.split(" - ")[-1][:170] for l in wanted):
        print("  log:", line)
