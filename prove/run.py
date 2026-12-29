"""A real openevolve run with a stand-in model. Every third proposal raises or scores NaN."""

import http.server, json, os, pathlib, subprocess, sys, tempfile, threading

calls, BROKEN = 0, "1"


class Model(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        global calls
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        calls += 1
        value = BROKEN if calls % 3 == 0 else calls
        text = f"```python\n# EVOLVE-BLOCK-START\ndef f():\n    return {value}\n# EVOLVE-BLOCK-END\n```"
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


def evaluate(path, name, opponents):
    import runpy

    return {"combined_score": runpy.run_path(path)["f"]() / 100}


if __name__ == "__main__":
    import yaml
    from openevolve import Population, run_coevolution
    from openevolve.config import Config

    for BROKEN in ("4", "1 / 0", "float('nan')"):
        calls = 0
        d = pathlib.Path(tempfile.mkdtemp())
        populations = {}
        for name in ("blue", "red"):
            path = d / f"{name}.py"
            path.write_text("# EVOLVE-BLOCK-START\ndef f():\n    return 0\n# EVOLVE-BLOCK-END\n")
            config = Config.from_dict(
                {
                    "diff_based_evolution": False,
                    "llm": {
                        "api_base": f"http://127.0.0.1:{server.server_port}/v1",
                        "api_key": "x",
                        "primary_model": "m",
                        "retries": 0,
                    },
                    "database": {"num_islands": 1},
                    "evaluator": {
                        "parallel_evaluations": 1,
                        "cascade_evaluation": False,
                        "max_retries": 0,
                    },
                }
            )
            populations[name] = Population(str(path), config)
        try:
            result = run_coevolution(
                populations,
                evaluate,
                output_dir=str(d / "out"),
                evaluation_id="v1",
                rounds=3,
                iterations_per_phase=4,
            )
            text = f"{result.completed_phases} of 6 phases"
        except Exception as e:
            done = json.loads((d / "out/coevolution.json").read_text())["completed_phases"]
            text = f"{done} of 6 phases, then {type(e).__name__}: {str(e)[:120]}"
        print(f"=== every third program returns {BROKEN}: {text}, {calls} model calls", flush=True)
