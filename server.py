#!/usr/bin/env python3
"""Master Dashboard server with Cloudflare Access management API."""

import json
import os
import sys
from http.server import HTTPServer, SimpleHTTPRequestHandler
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

# ── Config ──
ACCOUNT_ID = "8840dab2c6c1d1809a64841bb601fa15"
CF_TOKEN_PATH = "/Users/pandaclaw/.openclaw/credentials/cloudflare-access-token"
POLICY_EMAIL = "hi@vonwong.com"
SESSION_DURATION = "24h"

ALL_SUBDOMAINS = [
    "dashboard.vonwongdaily.com",
    "master.vonwongdaily.com",
    "sipm.vonwongdaily.com",
    "movement.vonwongdaily.com",
    "plastics.vonwongdaily.com",
    "whatsapp.vonwongdaily.com",
    "research.vonwongdaily.com",
]
ALWAYS_PROTECTED = ["dashboard.vonwongdaily.com", "master.vonwongdaily.com", "research.vonwongdaily.com"]

PORT = 4244
BIND = "127.0.0.1"
SERVE_DIR = os.path.dirname(os.path.abspath(__file__))

# Read CF token
try:
    with open(CF_TOKEN_PATH, "r") as f:
        CF_TOKEN = f.read().strip()
    print(f"[init] Loaded Cloudflare token ({len(CF_TOKEN)} chars)")
except Exception as e:
    print(f"[WARN] Could not read CF token: {e}")
    CF_TOKEN = ""

CF_BASE = f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT_ID}/access"


def cf_request(method, path, body=None):
    """Make a Cloudflare API request."""
    url = f"{CF_BASE}{path}"
    data = json.dumps(body).encode() if body else None
    req = Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {CF_TOKEN}")
    req.add_header("Content-Type", "application/json")
    try:
        with urlopen(req) as resp:
            return json.loads(resp.read().decode())
    except HTTPError as e:
        error_body = e.read().decode()
        try:
            return json.loads(error_body)
        except Exception:
            return {"success": False, "errors": [{"message": error_body}]}


def get_access_status():
    """Get protected/unprotected subdomain lists."""
    result = cf_request("GET", "/apps")
    if not result.get("success"):
        return {"error": result.get("errors", [{"message": "Unknown error"}])[0].get("message", "Unknown error")}

    apps = result.get("result", [])
    protected = set()
    for app in apps:
        domain = app.get("domain", "")
        if domain in ALL_SUBDOMAINS:
            protected.add(domain)
        # Also check self_hosted_domains list
        for shd in app.get("self_hosted_domains", []):
            if shd in ALL_SUBDOMAINS:
                protected.add(shd)

    unprotected = [d for d in ALL_SUBDOMAINS if d not in protected]
    return {"protected": sorted(protected), "unprotected": sorted(unprotected)}


def protect_domain(domain):
    """Create Access app + email policy for a domain."""
    if domain not in ALL_SUBDOMAINS:
        return {"success": False, "error": f"Unknown domain: {domain}"}

    # Create the Access application
    app_body = {
        "name": f"Protect {domain}",
        "domain": domain,
        "type": "self_hosted",
        "session_duration": SESSION_DURATION,
        "auto_redirect_to_identity": True,
    }
    app_result = cf_request("POST", "/apps", app_body)
    if not app_result.get("success"):
        err = app_result.get("errors", [{}])
        msg = err[0].get("message", "Failed to create app") if err else "Failed to create app"
        return {"success": False, "error": msg}

    app_id = app_result["result"]["id"]

    # Create the policy: allow only POLICY_EMAIL
    policy_body = {
        "name": "Benjamin only",
        "decision": "allow",
        "include": [
            {"email": {"email": POLICY_EMAIL}}
        ],
        "precedence": 1,
    }
    pol_result = cf_request("POST", f"/apps/{app_id}/policies", policy_body)
    if not pol_result.get("success"):
        err = pol_result.get("errors", [{}])
        msg = err[0].get("message", "Failed to create policy") if err else "Failed to create policy"
        # App was created but policy failed — still report app
        return {"success": True, "domain": domain, "appId": app_id, "warning": f"Policy creation issue: {msg}"}

    return {"success": True, "domain": domain, "appId": app_id}


def remove_protection(domain):
    """Remove Access app for a domain."""
    if domain in ALWAYS_PROTECTED:
        return {"success": False, "error": f"Cannot remove protection from {domain} — always protected"}
    if domain not in ALL_SUBDOMAINS:
        return {"success": False, "error": f"Unknown domain: {domain}"}

    # Find the app
    result = cf_request("GET", "/apps")
    if not result.get("success"):
        return {"success": False, "error": "Failed to list apps"}

    app_id = None
    for app in result.get("result", []):
        if app.get("domain") == domain:
            app_id = app["id"]
            break
        for shd in app.get("self_hosted_domains", []):
            if shd == domain:
                app_id = app["id"]
                break
        if app_id:
            break

    if not app_id:
        return {"success": False, "error": f"No Access app found for {domain}"}

    del_result = cf_request("DELETE", f"/apps/{app_id}")
    if not del_result.get("success"):
        err = del_result.get("errors", [{}])
        msg = err[0].get("message", "Failed to delete app") if err else "Failed to delete app"
        return {"success": False, "error": msg}

    return {"success": True, "domain": domain}


class DashboardHandler(SimpleHTTPRequestHandler):
    """Custom handler for API + static files."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=SERVE_DIR, **kwargs)

    def do_GET(self):
        if self.path == "/api/access/status":
            self._json_response(get_access_status())
        elif self.path == "/api/tasks":
            self._serve_tasks()
        elif self.path == "/":
            self.path = "/index.html"
            super().do_GET()
        else:
            super().do_GET()

    def _serve_tasks(self):
        tasks_path = os.path.join(SERVE_DIR, "tasks.json")
        try:
            with open(tasks_path, "r") as f:
                data = json.loads(f.read())
            self._json_response(data)
        except Exception as e:
            self._json_response({"error": str(e)}, 500)

    def do_POST(self):
        if self.path == "/api/access/protect":
            body = self._read_body()
            if not body or "domain" not in body:
                self._json_response({"success": False, "error": "Missing 'domain' in body"}, 400)
                return
            self._json_response(protect_domain(body["domain"]))

        elif self.path == "/api/access/remove":
            body = self._read_body()
            if not body or "domain" not in body:
                self._json_response({"success": False, "error": "Missing 'domain' in body"}, 400)
                return
            self._json_response(remove_protection(body["domain"]))
        else:
            self._json_response({"error": "Not found"}, 404)

    def _read_body(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length)
            return json.loads(raw.decode())
        except Exception:
            return None

    def _json_response(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        sys.stderr.write(f"[{self.log_date_time_string()}] {format % args}\n")


if __name__ == "__main__":
    server = HTTPServer((BIND, PORT), DashboardHandler)
    print(f"[server] Master Dashboard running on http://{BIND}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[server] Shutting down")
        server.shutdown()
