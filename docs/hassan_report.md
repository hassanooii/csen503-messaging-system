## Phone interface and network setup (Hassan)

The network measurements below come from the original phone probe. For current phone access over trusted HTTPS and the updated chat-key controls, see the [demo walkthrough](mamdouh_walkthrough.md).

**Network setup**
- The laptop binds to `0.0.0.0:8000` with TLS. Phones on the same Wi-Fi or hotspot open `https://<laptop-ip>:8000`. Laptop-only development may use `http://localhost:8000`.
- The Windows firewall must allow inbound TCP 8000 on the demo network. For mkcert, each phone must trust the local CA before it opens the app. Check that the page loads without a certificate warning, then sign in and set the conversation key in the browser.
- Hotspot client isolation checked before the demo (all phones reach the server).

**Interface**
- Mobile-first single page: login/register, conversation bar, one chat log per user, connection dot.
- Protocol switch (A: WebSocket, B: HTTP polling) swaps one transport class.
- Duplicates ignored by message id; every received message acked; unsent messages kept in an outbox.
- WebSocket reconnects with backoff and on the browser's `online` event. HTTP polling resumes on its regular polling loop. Missed messages arrive without a refresh.
- Login uses an HttpOnly session cookie issued by the server. The browser keeps the last selected chat, encrypted outbox entries, and shared keys in `localStorage`.
- The **Chat key** dialog imports the shared key used by `E2E.encrypt` and `E2E.decrypt`. Encrypted messages appear locked until the browser has the key.
- Known limits: no group chat; encryption needs HTTPS on phones; clearing browser data loses the key.

**Performance test: network conditions** (`client/netprobe.html`)
- Setup: 1 phone, GET /, 50 samples per position, same hotspot. Request and response byte sizes were not recorded by the probe.

| Position | Distance / walls | Avg (ms) | p95 (ms) | Failed |
|---|---|---|---|---|
| Near | 1 m, line of sight | 15.1 | 17.8 | 0 |
| Far | ~8 m, 2 walls | 93.4 | 154.5 | 1 |

- Mean RTT rose about 6.2× (15.1 ms to 93.4 ms), and p95 rose from 17.8 ms to 154.5 ms. One far sample failed. The probe did not record packet-level retransmissions, so it cannot confirm the cause.
