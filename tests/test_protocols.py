"""Bassem's test: WebSocket vs HTTP polling. Needs a running server.
  pip install httpx websockets
  python tests/test_protocols.py [host:port] [N]
Sender and receiver run on this machine, so one clock measures latency."""
import asyncio, json, statistics, sys, time, uuid
import httpx, websockets

BASE = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1:8000"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 100
GAP, POLL = 0.02, 1.0   # send gap; HTTP poll interval (spec: ~1 s)


def mk(i, frm, to):
    return {"id": str(uuid.uuid4()), "from": frm, "to": to, "text": f"hello {i}", "time": time.time()}


async def run_ws():
    lat, seen = [], set()
    async with websockets.connect(f"ws://{BASE}/ws/ws_b") as b, \
               websockets.connect(f"ws://{BASE}/ws/ws_a") as a:
        async def sender():
            for i in range(N):
                await a.send(json.dumps(mk(i, "ws_a", "ws_b"))); await asyncio.sleep(GAP)
        t0 = time.time(); task = asyncio.create_task(sender())
        while len(seen) < N:
            m = json.loads(await asyncio.wait_for(b.recv(), 10))
            await b.send(json.dumps({"type": "ack", "id": m["id"]}))
            if m["id"] not in seen:
                seen.add(m["id"]); lat.append(time.time() - m["time"])
        total = time.time() - t0; await task
        await a.send("not json"); err = json.loads(await a.recv())   # error handling check
    return lat, total, err


async def run_http():
    lat, seen = [], set()
    async with httpx.AsyncClient(base_url=f"http://{BASE}/http") as c:
        await c.get("/poll/http_b")                                  # register receiver
        async def sender():
            for i in range(N):
                await c.post("/send", json=mk(i, "http_a", "http_b")); await asyncio.sleep(GAP)
        t0 = time.time(); task = asyncio.create_task(sender())
        while len(seen) < N and time.time() - t0 < 60:
            for m in (await c.get("/poll/http_b")).json()["messages"]:
                await c.post("/ack/http_b", json={"type": "ack", "id": m["id"]})
                if m["id"] not in seen:
                    seen.add(m["id"]); lat.append(time.time() - m["time"])
            await asyncio.sleep(POLL)
        total = time.time() - t0; await task
        err = (await c.post("/send", json={"id": "x"})).json()      # error handling check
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
    json.dump(res, open("tests/protocol_results.json", "w"), indent=2)

asyncio.run(main())
