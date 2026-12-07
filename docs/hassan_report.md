## Phone interface and network setup (Hassan)

**Network setup**
- Laptop runs the server on `0.0.0.0:8000`; phones join the same Wi-Fi/hotspot and open `http://<laptop-ip>:8000`.
- No config on phones: only a URL. Windows firewall rule allows TCP 8000.
- Hotspot client isolation checked before the demo (all phones reach the server).

**Interface**
- Mobile-first single page: login/register, conversation bar, one chat log per user, connection dot.
- Protocol switch (A: WebSocket, B: HTTP polling) swaps one transport class.
- Duplicates ignored by message id; every received message acked; unsent messages kept in an outbox.
- Auto reconnect with backoff and on `online` event, so missed messages arrive without refresh.
- Known limits: no group chat; login state is not kept after a page reload.

**Performance test: network conditions** (`tests/netprobe.html`)
- Setup: 1 phone, GET /api/users, 50 samples per position, same router, message size ~100 bytes.

| Position | Distance / walls | Avg (ms) | p95 (ms) | Failed |
|---|---|---|---|---|
| Near | 1 m, line of sight | | | |
| Far | ___ m, ___ walls | | | |

- Explanation: (fill in after measuring: weaker signal means retransmissions at the Wi-Fi layer, so higher and more variable delay.)
