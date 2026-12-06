"""Check real local OpenLP HTTP assets, API and websocket without internet."""
import asyncio
import json
import os
import re
from urllib.request import Request, urlopen

from websockets.legacy.client import connect


base = f"http://127.0.0.1:{os.environ['OPENLP_PORT']}"
with urlopen(base + "/api/v2/core/system", timeout=10) as response:
    info = json.load(response)
print("OpenLP system API:", info)
assert info["login_required"] is False
assert info["websocket_port"] == int(os.environ["OPENLP_WEBSOCKET_PORT"])
with urlopen(base + "/", timeout=10) as response:
    index = response.read().decode()
assert "<html" in index.lower()
with urlopen(base + "/assets/version.js", timeout=10) as response:
    assert f'"{os.environ["WEB_REMOTE_VERSION"]}"' in response.read().decode()
assets = re.findall(r'(?:src|href)="([^"]+)"', index)
for asset in assets:
    if asset.startswith(("http:", "https:", "//", "data:")):
        continue
    with urlopen(base + "/" + asset.lstrip("/"), timeout=10) as response:
        assert response.status == 200, asset
        assert response.read(), asset
print(f"Offline Web Remote assets checked: {len(assets)} references")
assert assets, "No Web Remote assets found"
for action in ("blank", "show"):
    request = Request(
        base + "/api/v2/core/display",
        data=json.dumps({"display": action}).encode(),
        headers={"Content-Type": "application/json"}, method="POST"
    )
    with urlopen(request, timeout=10) as response:
        assert response.status == 204, "Unauthenticated display control failed"
print("Unauthenticated display control: passed")


async def check_websocket():
    port = os.environ["OPENLP_WEBSOCKET_PORT"]
    async with connect(f"ws://127.0.0.1:{port}/", open_timeout=10) as socket:
        message = await asyncio.wait_for(socket.recv(), timeout=10)
        print("WebSocket initial state:", json.loads(message))


asyncio.run(check_websocket())
