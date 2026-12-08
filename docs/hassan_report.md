## Phone interface and network setup (Hassan)

The network measurements below come from the original phone probe. For current phone access over trusted HTTPS and the updated chat-key controls, see the [demo walkthrough](mamdouh_walkthrough.md).

**Network setup**
- Laptop runs the server on `0.0.0.0:8000`; phones join the same Wi-Fi/hotspot and open `http://<laptop-ip>:8000`.
- No config on phones: only a URL. Windows firewall rule allows TCP 8000.
- Hotspot client isolation checked before the demo (all phones reach the server).

**Interface**
- Mobile-first single page: login/register, conversation bar, one chat log per user, connection dot.
- Protocol switch (A: WebSocket, B: HTTP polling) swaps one transport class.
- Duplicates ignored by message id; every received message acked; unsent messages kept in an outbox.
- Auto reconnect with backoff and on `online` event (reloading history on reconnect), so missed messages arrive without refresh.
- Login uses an HTTP-only session cookie issued by the server; the page only remembers the last open chat in `localStorage`.
- Encryption: the page calls `E2E.encrypt/decrypt`. A "Set or copy chat key" button imports the shared key, stored in `localStorage`; without the key messages show as locked.
- Known limits: no group chat; encryption needs HTTPS on phones; clearing browser data loses the key.

**Performance test: network conditions** (`client/netprobe.html`)
- Setup: 1 phone, GET /, 50 samples per position, same hotspot, message size ~100 bytes.

| Position | Distance / walls | Avg (ms) | p95 (ms) | Failed |
|---|---|---|---|---|
| Near | 1 m, line of sight | 15.1 | 17.8 | 0 |
| Far | ~8 m, 2 walls | 93.4 | 154.5 | 1 |

- Explanation: Weaker Wi-Fi signal through distance and walls causes link-layer packet loss and retransmissions, increasing average RTT by ~6× (15.1 ms to 93.4 ms), raising tail latency (p95 from 17.8 ms to 154.5 ms), and causing 1 failed sample.
