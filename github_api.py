"""Narrow GitHub REST client and short-lived GitHub App installations.

No redirects, payload logging, persistent tokens, or retries on writes.
"""

from base64 import urlsafe_b64encode
from contextlib import contextmanager
import http.client
import json
import os
import subprocess
import tempfile
import time
from urllib.parse import urlencode


class ApiError(Exception):
    def __init__(self, status, empty_repo=False):
        super().__init__(f"GitHub returned HTTP {status}")
        self.status = status
        self.empty_repo = empty_repo


class GitHub:
    def __init__(self, token):
        self._token = token

    def request(self, method, path, body=None):
        if not path.startswith("/") or path.startswith("//") or ".." in path.split("/"):
            raise ValueError("Invalid endpoint")
        headers = {
            "Authorization": "Bearer " + self._token,
            "User-Agent": "orgProfileUpdater",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
        }
        data = None
        if body is not None:
            data = json.dumps(body, separators=(",", ":")).encode()
            headers["Content-Type"] = "application/json"
        for attempt in range(3):
            conn = http.client.HTTPSConnection("api.github.com", timeout=30)
            try:
                conn.request(method, path, body=data, headers=headers)
                response = conn.getresponse()
                raw = response.read()
                if 200 <= response.status < 300:
                    return json.loads(raw) if raw else None
                if method != "GET" or response.status not in (502, 503, 504) or attempt == 2:
                    empty = response.status == 409 and b"repository is empty" in raw.lower()
                    raise ApiError(response.status, empty)
            except (OSError, http.client.HTTPException):
                if method != "GET" or attempt == 2:
                    raise ApiError(0) from None
            finally:
                conn.close()
            time.sleep(2 ** attempt)

    def get(self, path, query=None):
        return self.request("GET", path + ("?" + urlencode(query) if query else ""))

    def pages(self, path, query=None, key=None):
        """Iterate list endpoints, verifying total_count on installation inventories."""
        total = None
        count = 0
        for page in range(1, 10001):
            result = self.get(path, {**(query or {}), "per_page": 100, "page": page})
            if key:
                if total is None:
                    total = result["total_count"]
                if type(total) is not int or result["total_count"] != total:
                    raise ValueError("Inventory changed")
                rows = result[key]
            else:
                rows = result
            if not isinstance(rows, list) or len(rows) > 100:
                raise ValueError("Invalid page")
            count += len(rows)
            yield from rows
            if len(rows) < 100 or count == total:
                if key and count != total:
                    raise ValueError("Incomplete inventory")
                return
        raise ValueError("Too many pages")


def _b64(data):
    return urlsafe_b64encode(data).rstrip(b"=")


def app_jwt(client_id, key):
    """Use the runner's OpenSSL implementation. Never put a key in the command line."""
    now = int(time.time())
    claims = json.dumps({"iss": client_id, "iat": now - 60, "exp": now + 480}).encode()
    msg = _b64(b'{"alg":"RS256","typ":"JWT"}') + b"." + _b64(claims)
    with tempfile.TemporaryFile() as pem:
        pem.write(key.strip().encode() + b"\n")
        pem.seek(0)
        fd = pem.fileno()
        signature = subprocess.run(
            ["/usr/bin/openssl", "dgst", "-sha256", "-sign", f"/proc/self/fd/{fd}"],
            pass_fds=(fd,), input=msg, capture_output=True, check=True,
            env={}, timeout=10,
        ).stdout
    return (msg + b"." + _b64(signature)).decode()


class App:
    def __init__(self, client_id, key):
        if not client_id or not key:
            raise ValueError("Missing app credentials")
        self._client_id = client_id
        self._key = key

    @classmethod
    def load(cls, role):
        return cls(os.environ.pop(role + "_CLIENT_ID"), os.environ.pop(role + "_PRIVATE_KEY"))

    @contextmanager
    def access(self, org, owner_id, *, pulls=False, write_repo=None, require_all=True):
        app = GitHub(app_jwt(self._client_id, self._key))
        install = app.get(f"/orgs/{org}/installation")
        account = install["account"]
        if (account["type"] != "Organization" or account["login"].lower() != org.lower()
                or account["id"] != owner_id or install.get("suspended_at")):
            raise ValueError("Wrong or suspended installation")
        granted = install["permissions"]
        writing = write_repo is not None
        if writing:
            if install["repository_selection"] != "selected":
                raise ValueError("Writer must be installed on the profile only")
            allowed = {"contents": "write", "metadata": "read"}
        else:
            if require_all and install["repository_selection"] != "all":
                raise ValueError("Incomplete project access")
            allowed = {"contents": "read", "metadata": "read", "pull_requests": "read"}
        if any(value != allowed.get(k) for k, value in granted.items()):
            raise ValueError("App permissions exceed scope")
        permissions = {"contents": "write" if writing else "read"}
        if pulls and not writing:
            permissions["pull_requests"] = "read"
        body = {"permissions": permissions}
        if writing:
            body["repository_ids"] = [write_repo]
        issued = app.request("POST", f"/app/installations/{install['id']}/access_tokens", body)
        client = GitHub(issued["token"])
        try:
            if any(issued["permissions"].get(k) != v for k, v in permissions.items()):
                raise ValueError("Missing installation permissions")
            if writing:
                repos = list(client.pages("/installation/repositories", key="repositories"))
                if (len(repos) != 1 or repos[0]["id"] != write_repo
                        or repos[0]["full_name"].lower() != f"{org.lower()}/.github"
                        or repos[0]["visibility"] != "public"):
                    raise ValueError("Invalid publishing scope")
            yield client
        finally:
            client.request("DELETE", "/installation/token")
