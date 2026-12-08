# tests/scalability.py
# Scalability test: N fake clients chat in a ring; we measure delay and speed.
# Run from the repo's main folder:  python tests/scalability.py
import asyncio
import json
import random
import statistics
import sys
import time
from pathlib import Path

import websockets

URL = sys.argv[1] if len(sys.argv) > 1 else "ws://localhost:8000"
CLIENT_COUNTS = [5, 10, 25, 50, 100, 200]   # how many fake clients in each run
MESSAGES_PER_CLIENT = 20          # messages each client sends
SEND_EVERY = 0.1                  # seconds between one client's messages
TEXT = "x" * 100                  # message size: 100 characters
MAX_WAIT = 15                     # seconds to wait for late messages


async def run_test(n):
    tag = f"{random.randrange(16**5):05x}"           # makes names unique per run
    names = [f"bot{i}_{tag}" for i in range(n)]
    sockets = {}
    send_times = {}      # message id -> time it was sent
    received = set()     # ids that arrived at their recipient
    latencies = []       # delay of each message, in milliseconds
    tasks = []
    last_receive = [time.perf_counter()]

    async def listen(ws):
        """Receive messages, acknowledge them, and record the delay."""
        try:
            async for raw in ws:
                m = json.loads(raw)
                if m.get("type"):
                    continue                          # ignore server acks/errors
                await ws.send(json.dumps({"type": "ack", "id": m["id"]}))
                if m["id"] in received or m["id"] not in send_times:
                    continue                          # a resend we already counted
                now = time.perf_counter()
                received.add(m["id"])
                latencies.append((now - send_times[m["id"]]) * 1000)
                last_receive[0] = now
        except Exception:
            pass

    async def connect(name):
        ws = await websockets.connect(f"{URL}/ws/{name}")
        sockets[name] = ws
        tasks.append(asyncio.create_task(listen(ws)))

    async def sender(i):
        """Client i sends its messages to the next client in the ring."""
        name, target, ws = names[i], names[(i + 1) % n], sockets[names[i]]
        for k in range(MESSAGES_PER_CLIENT):
            msg_id = f"{name}-{k}-{random.randrange(10**9)}"
            msg = {"id": msg_id, "from": name, "to": target,
                   "text": TEXT, "time": int(time.time() * 1000)}
            send_times[msg_id] = time.perf_counter()
            await ws.send(json.dumps(msg))
            await asyncio.sleep(SEND_EVERY)

    await asyncio.gather(*(connect(name) for name in names))

    start = time.perf_counter()
    await asyncio.gather(*(sender(i) for i in range(n)))

    total = n * MESSAGES_PER_CLIENT
    deadline = time.perf_counter() + MAX_WAIT
    while len(received) < total and time.perf_counter() < deadline:
        await asyncio.sleep(0.1)                      # wait for the last messages
    duration = max(last_receive[0] - start, 0.001)

    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    for ws in sockets.values():
        await ws.close()
    await asyncio.sleep(1)                            # let the server clean up

    p95 = statistics.quantiles(latencies, n=20)[18] if len(latencies) >= 2 else 0
    return {
        "clients": n,
        "sent": total,
        "delivered": len(received),
        "lost": total - len(received),
        "avg_ms": round(statistics.mean(latencies), 1) if latencies else 0,
        "median_ms": round(statistics.median(latencies), 1) if latencies else 0,
        "p95_ms": round(p95, 1),
        "per_second": round(len(received) / duration, 1),
    }


async def main():
    rows = []
    for n in CLIENT_COUNTS:
        print(f"Running with {n} clients ...")
        row = await run_test(n)
        print("  ", row)
        rows.append(row)

    lines = [
        f"Setup: WebSocket, {MESSAGES_PER_CLIENT} messages per client, "
        f"{len(TEXT)} characters each, ring pattern, "
        f"one message every {SEND_EVERY}s per client, all on one laptop.",
        "",
        "| Clients | Sent | Delivered | Lost | Avg delay (ms) | Median (ms) | 95th percentile (ms) | Delivered per second |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| {r['clients']} | {r['sent']} | {r['delivered']} | {r['lost']} | "
                     f"{r['avg_ms']} | {r['median_ms']} | {r['p95_ms']} | {r['per_second']} |")
    text = "\n".join(lines)
    print("\n" + text)
    Path(__file__).with_name("scalability_results.md").write_text(text, encoding="utf-8")
    print("\nSaved to tests/scalability_results.md")


asyncio.run(main())