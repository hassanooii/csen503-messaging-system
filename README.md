# CSEN 503: Real-Time Client-Server Messaging System

A chat app: one laptop is the server, each team member's phone is a client (mobile web page) on the same Wi-Fi.

[Team design and performance report (PDF)](docs/CSEN503-Team-Report.pdf)

To regenerate the PDF from the repository root, run `python -m pip install reportlab==5.1.3` and then `python docs/build_report.py`. The generator reads recorded results. It does not run benchmarks.

## Team and ownership
| Member | Part | Files |
|---|---|---|
| Mohamed | Server core: routing, no loss, no duplicates, stats, closed sockets | `server/core.py` |
| Bassem | Protocol A (WebSocket + JSON) and Protocol B (HTTP polling) | `server/protocols/` |
| Hassan | Phone UI, Wi-Fi setup, repo, README, report merge | `client/index.html`, `app.js`, `style.css` |
| Mamdouh | SQLite, login, history, offline sync, E2E encryption | `server/storage.py`, `client/crypto.js` |

## Run on the laptop only

From the folder containing `requirements.txt`, run:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn server.core:app --host 127.0.0.1 --port 8000
```

On the laptop, open `http://localhost:8000`.

## Run for phones on Wi-Fi

1. Join the same Wi-Fi or hotspot on the laptop and phones. On Windows, use `ipconfig` to find the laptop’s Wi-Fi IPv4 address.
2. Prepare a certificate that covers the address the phones will open. Follow the [HTTPS walkthrough](docs/mamdouh_walkthrough.md#set-up-https-and-keys-before-the-phone-demo) to get the certificate and key paths. Run the HTTPS command with `--host 0.0.0.0` so the server listens on the LAN.
3. Open `https://<laptop-wi-fi-ip>:8000/stats` on each phone to confirm reachability (tap Proceed once on the certificate warning). Then open the same address without `/stats`, sign in, set the same conversation key on both devices, and test each protocol.

On Windows, allow inbound TCP port 8000 on the Private profile for the demo network. Verify each phone can open `https://<laptop-ip>:8000/stats` (tap Proceed once on the certificate warning). If the page is unreachable, check that the devices share the same hotspot and that client isolation is disabled. The [HTTPS walkthrough](docs/mamdouh_walkthrough.md) shows the certificate and Uvicorn options.

## Message format (shared contract)
```
Chat: {"type":"chat","id":"unique-id","from":"user","to":"user","text":"...","time":1234567890}
Ack : {"type":"ack","id":"unique-id"}
```
`text` is ciphertext once encryption is on. `time` is Unix seconds.

## Endpoints
| Endpoint | Used for |
|---|---|
| `POST /api/register`, `POST /api/login` | body `{username,password}` returns `{ok:true}` or `{ok:false,error}` (Mamdouh) |
| `GET /api/session`, `POST /api/logout` | restore or end the browser session |
| `GET /api/users` | list of usernames for signed-in clients |
| `GET /api/history/{user}` | all messages to or from the user (Mamdouh) |
| `WS /ws/{user}` | Protocol A uses the session cookie and pushes missed messages on connect. The sender receives an ack after the message is saved. |
| `POST /http/send`, `POST /http/ack/{user}`, `GET /http/poll/{user}` | Protocol B uses the session cookie and returns `{"messages":[...]}` from a poll. |
| `GET /stats` | live metrics (Mohamed) |

## Client design (Hassan)
- `app.js` has one tiny transport interface (`start / send / close`), so the protocol switch only swaps a class.
- Duplicates: every message id is kept in a `seen` set; a repeated id is ignored but still acked.
- Unsent messages wait in a browser outbox during a disconnect. The sender removes the entry after the server confirms that SQLite accepted it.
- If the server rejects a message, use **Retry** to resend the original ID or **Discard** to remove the failed entry. Later messages in that conversation wait behind the failed one. Other conversations can continue.
- Messages are drawn with `textContent`, so Arabic, quotes, braces and `\n` appear exactly as typed.
- Encryption hooks: `E2E.encrypt` before sending, `E2E.decrypt` after receiving (`client/crypto.js`).
- Each active session can receive messages. A receipt confirms delivery for the recipient account. Devices that come online later can retrieve the full history.
- The browser stores conversation keys and encrypted outbox entries in localStorage. Scripts running on the same origin can access them. This classroom app uses manual key sharing. Keep keys private, and use a trusted origin and browser.

## Tests
After installing `requirements.txt`, run `python -m unittest discover -s tests -p "test_*.py" -v` and `node --test tests/test_*.mjs`. Open `/netprobe.html` on the server address for Hassan's network test.

With the local server running, `python -m tests.test_protocols localhost:8000 100` compares the two protocols with 100 messages each. The benchmark creates test accounts, so run it against a test database.
