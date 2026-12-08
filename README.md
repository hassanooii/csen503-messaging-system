# CSEN 503: Real-Time Client-Server Messaging System

A chat app: one laptop is the server, each team member's phone is a client (mobile web page) on the same Wi-Fi.

[Team design and performance report (PDF)](docs/CSEN503-Team-Report.pdf)

## Team and ownership
| Member | Part | Files |
|---|---|---|
| Mohamed | Server core: routing, no loss, no duplicates, stats, closed sockets | `server/core.py` |
| Bassem | Protocol A (WebSocket + JSON) and Protocol B (HTTP polling) | `server/protocols/` |
| Hassan | Phone UI, Wi-Fi setup, repo, README, report merge | `client/index.html`, `app.js`, `style.css` |
| Mamdouh | SQLite, login, history, offline sync, E2E encryption | `server/storage.py`, `client/crypto.js` |

## Run it
1. Run `python -m pip install -r requirements.txt`.
2. To test on the laptop, run `python -m uvicorn server.core:app --host 127.0.0.1 --port 8000` and open `http://localhost:8000`.
3. Find the laptop IP (`ipconfig` on Windows, look for the IPv4 address of the Wi-Fi adapter).
4. For encrypted chat on phones (same Wi-Fi or hotspot), serve the site over trusted HTTPS and open the HTTPS address on each phone.
5. Create an account, log in, pick a user, and set the same shared key on both devices. The dropdown at the top switches Protocol A / B. See [Mamdouh's walkthrough](docs/mamdouh_walkthrough.md) for the key setup.
6. Open `/stats` on the same server address to see live metrics.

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
- Messages are drawn with `textContent`, so Arabic, quotes, braces and `\n` appear exactly as typed.
- Encryption hooks: `E2E.encrypt` before sending, `E2E.decrypt` after receiving (`client/crypto.js`).

## Tests
Run `python -m unittest -v tests.test_integrated_chat tests.test_mamdouh_features` and `node --test tests/test_mamdouh_crypto.mjs`. The Python tests require `httpx`. Open `/netprobe.html` on the server address for Hassan's network test.

With the local server running, `python -m tests.test_protocols localhost:8000 100` compares the two protocols with 100 messages each. The benchmark creates test accounts, so run it against a test database.
