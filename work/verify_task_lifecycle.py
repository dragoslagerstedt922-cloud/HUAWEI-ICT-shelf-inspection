"""HTTP acceptance test using an isolated database; never modifies server tasks."""
import concurrent.futures
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as temp:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {**os.environ, "SHELF_RESTOCK_DB": str(Path(temp) / "tasks.sqlite3"),
               "SHELF_RESTOCK_API_KEY": "local-lifecycle-test-only"}
        process = subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
                                   cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = f"http://127.0.0.1:{port}"

        def call(path, method="GET", body=None, auth=True):
            headers = {"Content-Type": "application/json"}
            if auth:
                headers["X-Restock-Key"] = env["SHELF_RESTOCK_API_KEY"]
            req = urllib.request.Request(base + path, method=method, headers=headers,
                                         data=json.dumps(body).encode() if body is not None else None)
            try:
                with urllib.request.urlopen(req, timeout=10) as response:
                    return response.status, json.load(response)
            except urllib.error.HTTPError as error:
                return error.code, json.load(error)

        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("Test API did not start")
                try:
                    if call("/health")[0] == 200:
                        break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.1)
            else:
                raise RuntimeError("Test API startup timed out")
            checked = []

            def expect(name, result, code):
                assert result[0] == code, (name, result)
                checked.append(name)
                return result[1]

            expect("empty database", call("/restock/tasks"), 200)
            payload = dict(request_id="lifecycle-test", shelf_id=1, product="coca-cola",
                           counted_on_shelf=2, available_in_backroom=5, confirmed=True)
            task = expect("legacy JSON create", call("/restock/tasks", "POST", payload), 201)
            task_id = task["task_id"]
            path = "/restock/tasks/" + task_id
            completion = dict(confirmed=True, completed_quantity=2, note="test")
            for method, route, body in [("GET", "/restock/tasks", None), ("GET", path, None),
                                         ("POST", path + "/complete", completion),
                                         ("POST", path + "/complete/query?confirmed=true&completed_quantity=2", None)]:
                expect("auth " + route, call(route, method, body, auth=False), 401)
            before = expect("read pending", call(path), 200)
            assert before["status"] == "pending"
            expect("unknown task", call("/restock/tasks/" + "0" * 32), 404)
            expect("invalid task ID", call("/restock/tasks/not-an-id"), 422)
            for name, values, code in [
                ("not confirmed", {**completion, "confirmed": False}, 400),
                ("partial completion", {**completion, "completed_quantity": 1}, 409),
                ("excess completion", {**completion, "completed_quantity": 3}, 409),
                ("negative quantity", {**completion, "completed_quantity": -1}, 422),
                ("strict confirmation", {**completion, "confirmed": "true"}, 422),
                ("strict quantity", {**completion, "completed_quantity": "2"}, 422),
            ]:
                expect(name, call(path + "/complete", "POST", values), code)
            assert call(path)[1] == before
            expect("query rejects false", call(path + "/complete/query?confirmed=False&completed_quantity=2", "POST"), 400)
            expect("query rejects yes", call(path + "/complete/query?confirmed=yes&completed_quantity=2", "POST"), 422)
            expect("query rejects decimal", call(path + "/complete/query?confirmed=true&completed_quantity=2.0", "POST"), 422)
            completed = expect("query completion", call(path + "/complete/query?" + urllib.parse.urlencode(
                {"confirmed": "True", "completed_quantity": 2, "note": "test"}), "POST"), 200)
            assert completed["status"] == "completed" and completed["inventory_deducted"] is False
            assert completed["reinspection_status"] == "not_performed" and completed["completed_at"]
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                replies = list(pool.map(lambda _: call(path + "/complete", "POST", completion), range(4)))
            assert all(code == 200 and result == completed for code, result in replies)
            checked.append("concurrent idempotent completion")
            expect("immutable completion", call(path + "/complete", "POST", {**completion, "note": "changed"}), 409)
            retry = expect("create retry preserves completion", call("/restock/tasks", "POST", payload), 200)
            assert retry == completed
            expect("create ID collision", call("/restock/tasks", "POST", {**payload, "counted_on_shelf": 1}), 409)
            assert call("/restock/tasks?status=pending")[1]["total"] == 0
            listing = call("/restock/tasks?status=completed&limit=1")[1]
            assert listing["total"] == 1 and listing["tasks"] == [completed]
            assert call("/restock/tasks?offset=1")[1]["tasks"] == []
            checked.append("list filtering and pagination")
            expect("bounded list", call("/restock/tasks?limit=101"), 422)
            expect("invalid list status", call("/restock/tasks?status=cancelled"), 422)
            print(json.dumps({"passed": len(checked), "checks": checked, "production_tasks_modified": False}, indent=2))
        finally:
            process.terminate()
            process.wait(timeout=15)


if __name__ == "__main__":
    main()
