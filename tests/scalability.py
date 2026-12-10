# tests/scalability.py
# Scalability test: N fake clients chat in a ring; we measure delay and speed.
# The bots register and log in like real users, and send text in the encrypted
# "v1.<nonce>.<ciphertext>" format that the server accepts.
# Run from the repo's main folder:   python tests/scalability.py
# Optional address:                  python tests/scalability.py 192.168.1.5:8000
import asyncio
import base64
import json
import os
import random
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import websockets

HOST = sys.argv[1] if len(sys.argv) > 1 else "localhost:8000"
HTTP_URL = f"http://{HOST}"
WS_URL = f"ws://{HOST}"
CLIENT_COUNTS = [5, 10, 25, 50, 100, 200]   # how many fake clients in each run
MESSAGES_PER_CLIENT = 20          # messages each client sends
SEND_EVERY = 0.1                  # seconds between one client's messages
PLAINTEXT_SIZE = 100              # message size in characters (before encryption)
MAX_WAIT = 15                     # seconds to wait for late messages
PASSWORD = "benchmark-pass-1"     # all bots share this password
PREFIX = "bench"                  # bot usernames: bench_000, bench_001, ...


def fake_encrypted_text():
    """Text in the server's v1 envelope: v1.<12-byte nonce, base64>.<ciphertext, base64>.
    AES-GCM adds a 16-byte tag, so the ciphertext is PLAINTEXT_SIZE + 16 bytes.
    The bytes are random: the server only checks the shape, never decrypts."""
    nonce = base64.b64encode(os.urandom(12)).decode()
    body = base64.b64encode(os.urandom(PLAINTEXT_SIZE + 16)).decode()
    return f"v1.{nonce}.{body}"


def post_json(path, payload):
    """Blocking POST that returns (status, Set-Cookie header). Run it in a thread."""
    request = urllib.request.Request(
        HTTP_URL + path, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.headers.get("Set-Cookie")
    except urllib.error.HTTPError as error:
        return error.code, None


def register_and_login(name):
    """Create the account if it does not exist, log in, return the session cookie."""
    credentials = {"username": name, "password": PASSWORD}
    post_json("/api/register", credentials)            # 409 (already exists) is fine
    status, cookie = post_json("/api/login", credentials)
    if status != 200 or not cookie:
        raise RuntimeError(f"login failed for {name} (status {status})")
    return cookie.split(";")[0]                        # "chat_session=<token>"


async def prepare_accounts(count):
    """Register and log in all bots once. Limited parallelism: password hashing is slow."""
    names = [f"{PREFIX}_{i:03d}" for i in range(count)]
    gate = asyncio.Semaphore(8)
    cookies = {}

    async def one(name):
        async with gate:
            cookies[name] = await asyncio.to_thread(register_and_login, name)

    print(f"Creating and logging in {count} bot accounts (done once, takes a while) ...")
    await asyncio.gather(*(one(name) for name in names))
    return names, cookies


async def open_socket(name, cookie):
    """Connect with the session cookie (works on old and new websockets versions)."""
    url = f"{WS_URL}/ws/{name}"
    try:
        return await websockets.connect(url, additional_headers={"Cookie": cookie})
    except TypeError:
        return await websockets.connect(url, extra_headers={"Cookie": cookie})


async def run_test(n, all_names, cookies):
    names = all_names[:n]
    sockets = {}
    send_times = {}      # message id -> time it was sent
    received = set()     # ids that arrived at their recipient
    latencies = []       # delay of each message, in milliseconds
    errors = []          # error messages sent back by the server
    tasks = []
    last_receive = [time.perf_counter()]

    async def listen(ws):
        """Receive messages, acknowledge them, and record the delay."""
        try:
            async for raw in ws:
                m = json.loads(raw)
                if m.get("type") == "error":
                    errors.append(m)
                    continue
                if m.get("type") == "ack":
                    continue                              # not a chat message
                await ws.send(json.dumps({"type": "ack", "id": m["id"]}))
                if m["id"] in received or m["id"] not in send_times:
                    continue                              # a resend, or a leftover
                now = time.perf_counter()
                received.add(m["id"])
                latencies.append((now - send_times[m["id"]]) * 1000)
                last_receive[0] = now
        except Exception:
            pass

    async def connect(name):
        ws = await open_socket(name, cookies[name])
        sockets[name] = ws
        tasks.append(asyncio.create_task(listen(ws)))

    async def sender(i):
        """Client i sends its messages to the next client in the ring."""
        name, target, ws = names[i], names[(i + 1) % n], sockets[names[i]]
        for k in range(MESSAGES_PER_CLIENT):
            msg_id = f"{name}-{k}-{random.randrange(10**9)}"
            msg = {"id": msg_id, "from": name, "to": target,
                   "text": fake_encrypted_text(), "time": int(time.time())}
            send_times[msg_id] = time.perf_counter()
            await ws.send(json.dumps(msg))
            await asyncio.sleep(SEND_EVERY)

    await asyncio.gather(*(connect(name) for name in names))
    await asyncio.sleep(1)                # let leftover messages from earlier runs drain

    start = time.perf_counter()
    await asyncio.gather(*(sender(i) for i in range(n)))

    total = n * MESSAGES_PER_CLIENT
    deadline = time.perf_counter() + MAX_WAIT
    while len(received) < total and time.perf_counter() < deadline:
        await asyncio.sleep(0.1)                          # wait for the last messages
    duration = max(last_receive[0] - start, 0.001)

    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    for ws in sockets.values():
        await ws.close()
    await asyncio.sleep(1)                                # let the server clean up

    if errors:
        print(f"   server sent {len(errors)} error(s), first: {errors[0]}")
    p95 = statistics.quantiles(latencies, n=20)[18] if len(latencies) >= 2 else 0
    return {
        "clients": n,
        "sent": total,
        "delivered": len(received),
        "not_observed": total - len(received),
        "avg_ms": round(statistics.mean(latencies), 1) if latencies else 0,
        "median_ms": round(statistics.median(latencies), 1) if latencies else 0,
        "p95_ms": round(p95, 1),
        "per_second": round(len(received) / duration, 1),
    }


async def main():
    names, cookies = await prepare_accounts(max(CLIENT_COUNTS))
    rows = []
    for n in CLIENT_COUNTS:
        print(f"Running with {n} clients ...")
        row = await run_test(n, names, cookies)
        print("  ", row)
        rows.append(row)

    lines = [
        f"Setup: full server (login, SQLite storage, WebSocket), {MESSAGES_PER_CLIENT} messages "
        f"per client, {PLAINTEXT_SIZE} characters each (v1 encrypted format), ring pattern, "
        f"one message every {SEND_EVERY}s per client, all on one laptop.",
        "",
        "| Clients | Sent | Delivered | Not observed by cutoff | Avg delay (ms) | Median (ms) | 95th percentile (ms) | Delivered per second |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(f"| {r['clients']} | {r['sent']} | {r['delivered']} | {r['not_observed']} | "
                     f"{r['avg_ms']} | {r['median_ms']} | {r['p95_ms']} | {r['per_second']} |")
    text = "\n".join(lines)
    print("\n" + text)
    Path(__file__).with_name("scalability_results.md").write_text(text, encoding="utf-8")
    print("\nSaved to tests/scalability_results.md")


if __name__ == "__main__":
    asyncio.run(main())
