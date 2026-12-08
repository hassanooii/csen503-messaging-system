"""Bassem's test: WebSocket vs HTTP polling. Needs a running server.
  pip install httpx websockets
  python tests/test_protocols.py [host:port] [N] [output.json]
Sender and receiver run on this machine, so one clock measures latency."""
import asyncio
import base64
import json
import os
import statistics
import sys
import time
import uuid
from pathlib import Path

import httpx, websockets

BASE = "127.0.0.1:8000"
N = 100
OUTPUT = Path("tests/protocol_results.json")
RUN = uuid.uuid4().hex[:8]
SENT_AT = {}
GAP, POLL = 0.02, 1.0   # send gap; HTTP poll interval (spec: ~1 s)


def mk(frm, to):
    # The benchmark measures transport using a fixed payload size. The crypto test
    # separately checks that real ciphertext decrypts correctly.
    nonce = base64.b64encode(os.urandom(12)).decode()
    body = base64.b64encode(os.urandom(144)).decode()
    message_id = str(uuid.uuid4())
    SENT_AT[message_id] = time.perf_counter()
    return {"type": "chat", "id": message_id, "from": frm, "to": to,
            "text": f"v1.{nonce}.{body}", "time": int(time.time())}


async def login(client, name):
    credentials = {"username": name, "password": uuid.uuid4().hex}
    (await client.post("/api/register", json=credentials)).raise_for_status()
    (await client.post("/api/login", json=credentials)).raise_for_status()


def ws_connect(name, client):
    request = client.build_request("GET", f"/ws/{name}")
    return websockets.connect(f"ws://{BASE}/ws/{name}", additional_headers={"Cookie": request.headers["Cookie"]})


async def run_ws():
    lat, seen = [], set()
    sender_name, receiver_name = f"ws_a_{RUN}", f"ws_b_{RUN}"
    async with (httpx.AsyncClient(base_url=f"http://{BASE}") as sender_client,
                httpx.AsyncClient(base_url=f"http://{BASE}") as receiver_client):
        await login(sender_client, sender_name)
        await login(receiver_client, receiver_name)
        async with ws_connect(receiver_name, receiver_client) as b, ws_connect(sender_name, sender_client) as a:
            async def sender():
                for _ in range(N):
                    message = mk(sender_name, receiver_name)
                    await a.send(json.dumps(message))
                    accepted = json.loads(await asyncio.wait_for(a.recv(), 10))
                    if accepted != {"type": "ack", "id": message["id"]}:
                        raise RuntimeError(accepted)
                    await asyncio.sleep(GAP)

            t0 = time.monotonic()
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(sender())
                while len(seen) < N:
                    m = json.loads(await asyncio.wait_for(b.recv(), 10))
                    if m["id"] not in seen:
                        seen.add(m["id"])
                        lat.append(time.perf_counter() - SENT_AT[m["id"]])
                    await b.send(json.dumps({"type": "ack", "id": m["id"]}))
                total = time.monotonic() - t0
            await a.send("not json")
            err = json.loads(await a.recv())
    return lat, total, err


async def run_http():
    lat, seen = [], set()
    sender_name, receiver_name = f"http_a_{RUN}", f"http_b_{RUN}"
    async with (httpx.AsyncClient(base_url=f"http://{BASE}") as a,
                httpx.AsyncClient(base_url=f"http://{BASE}") as b):
        await login(a, sender_name)
        await login(b, receiver_name)
        poll_path = f"/http/poll/{receiver_name}"
        ack_path = f"/http/ack/{receiver_name}"
        (await b.get(poll_path)).raise_for_status()

        async def sender():
            for _ in range(N):
                (await a.post("/http/send", json=mk(sender_name, receiver_name))).raise_for_status()
                await asyncio.sleep(GAP)

        t0 = time.monotonic()
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(sender())
            while len(seen) < N and time.monotonic() - t0 < 60:
                messages = (await b.get(poll_path)).raise_for_status().json()["messages"]
                received_at = time.perf_counter()
                for m in messages:
                    if m["id"] not in seen:
                        seen.add(m["id"])
                        lat.append(received_at - SENT_AT[m["id"]])
                    (await b.post(ack_path, json={"type": "ack", "id": m["id"]})).raise_for_status()
                if len(seen) < N:
                    await asyncio.sleep(POLL)
            total = time.monotonic() - t0
        if len(seen) != N:
            raise RuntimeError(f"HTTP delivered {len(seen)} of {N} messages")
        err = (await a.post("/http/send", json={"id": "x"})).json()
    return lat, total, err


def stats(name, lat, total):
    return {"protocol": name, "delivered": len(lat),
            "avg_ms": round(statistics.mean(lat) * 1000, 1),
            "max_ms": round(max(lat) * 1000, 1),
            "msgs_per_sec": round(len(lat) / total, 1)}


async def main():
    res = []
    for name, fn in (("WebSocket", run_ws), ("HTTP polling", run_http)):
        lat, total, err = await fn()
        res.append(stats(name, lat, total)); print(res[-1], "| error sample:", err)
    OUTPUT.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        BASE = sys.argv[1]
    if len(sys.argv) > 2:
        N = int(sys.argv[2])
    if len(sys.argv) > 3:
        OUTPUT = Path(sys.argv[3])
    asyncio.run(main())
