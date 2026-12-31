"""End-to-end check of a running deployment: python scripts/smoke.py http://host/api/v1
Creates a throwaway account, uploads the sample, runs it, then deletes the file. Stdlib only."""
import json
import secrets
import sys
import time
import urllib.parse
import urllib.request


def call(base, path, token="", body=None, method=None, content_type="application/json"):
    headers = {"Content-Type": content_type} if body else {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(base + path, data=body, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read() or "null")


def main(base):
    name, password = f"smoke-{secrets.token_hex(4)}", secrets.token_hex(16)
    call(base, "/auth/register",
         body=json.dumps({"username": name, "password": password}).encode())
    form = urllib.parse.urlencode({"username": name, "password": password}).encode()
    token = call(base, "/auth/login", body=form,
                 content_type="application/x-www-form-urlencoded")["access_token"]
    with open("data/sample.csv", "rb") as f:
        part = (b'--b\r\nContent-Disposition: form-data; name="file"; filename="sample.csv"\r\n'
                b"Content-Type: text/csv\r\n\r\n" + f.read() + b"\r\n--b--\r\n")
    data = call(base, "/datasets", token, part,
                content_type="multipart/form-data; boundary=b")
    run = call(base, f"/datasets/{data['id']}/runs", token, b"{}")
    for _ in range(60):
        if run["status"] not in ("queued", "running"):
            break
        time.sleep(2)
        run = call(base, f"/runs/{run['id']}", token)
    assert run["status"] == "done", f"run ended as {run['status']}: {run['error']}"
    call(base, f"/datasets/{data['id']}", token, method="DELETE")
    print("smoke test passed: upload, analysis and deletion")


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
