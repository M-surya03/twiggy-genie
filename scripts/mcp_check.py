import json

import httpx

BASE = "https://twiggy-genie-7wtb.onrender.com"

profile = json.load(open("token.json", encoding="utf-8"))
token_response = httpx.post(f"{BASE}/api/eval/token", json=profile, timeout=30)
token_response.raise_for_status()
token = token_response.json()["token"]

init = json.load(open("init.json", encoding="utf-8"))
headers = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/json, text/event-stream",
}

first = httpx.post(f"{BASE}/mcp", json=init, headers=headers, timeout=30)
print("First call status:", first.status_code)
print("Redirect to:", first.headers.get("location"))

mcp_response = httpx.post(
    f"{BASE}/mcp/",
    json=init,
    headers=headers,
    timeout=30,
    follow_redirects=True,
)
print("MCP status:", mcp_response.status_code)
print(mcp_response.text[:500])