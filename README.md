# CSEN 503: Real-Time Client-Server Messaging System

A chat app: one laptop is the server, each team member's phone is a client (mobile web page) on the same Wi-Fi.

## Team and ownership
| Member | Part | Files |
|---|---|---|
| Mohamed | Server core: routing, no loss, no duplicates, stats, closed sockets | `server/core.py` |
| Bassem | Protocol A (WebSocket + JSON) and Protocol B (HTTP polling) | `server/protocols/` |
| Hassan | Phone UI, Wi-Fi setup, repo, README, report merge | `client/index.html`, `app.js`, `style.css` |
| Mamdouh | SQLite, login, history, offline sync, E2E encryption | `server/storage.py`, `client/crypto.js` |

## Run it
1. Install: `pip install -r requirements.txt`
2. Start the server on the laptop: `uvicorn server.core:app --host 0.0.0.0 --port 8000`
   (for a local demo while the team server is under development, use `uvicorn tests.mamdouh_demo:app --host 127.0.0.1 --port 8000` and open `http://localhost:8000`).
3. Find the laptop IP (`ipconfig` on Windows, look for the IPv4 address of the Wi-Fi adapter).
4. For encrypted chat on phones (same Wi-Fi or hotspot), serve the site over trusted HTTPS and open the HTTPS address on each phone.
5. Create an account, log in, pick a user, and set the same shared key on both devices. The dropdown at the top switches Protocol A / B. See [Mamdouh's walkthrough](docs/mamdouh_walkthrough.md) for the key setup.
6. Server metrics: `http://<laptop-ip>:8000/stats`.

## Message format (shared contract)
```
Chat: {"type":"chat","id":"unique-id","from":"user","to":"user","text":"...","time":1234567890}
Ack : {"type":"ack","id":"unique-id"}
```
`text` is ciphertext once encryption is on. `time` is Unix seconds.

## Endpoints the client expects (agree with Bassem, Mohamed, Mamdouh)
| Endpoint | Used for |
|---|---|
| `POST /api/register`, `POST /api/login` | body `{username,password}` returns `{ok:true}` or `{ok:false,error}` (Mamdouh) |
| `GET /api/users` | list of usernames |
| `GET /api/history/{user}` | all messages to or from the user (Mamdouh) |
| `WS /ws/{user}` | Protocol A: JSON messages both ways; server pushes missed messages on connect |
| `POST /send`, `POST /ack`, `GET /poll/{user}` | Protocol B: send, ack, and poll returning a JSON array of messages |
| `GET /stats` | live metrics (Mohamed) |

## Client design (Hassan)
- `app.js` has one tiny transport interface (`start / send / close`), so the protocol switch only swaps a class.
- Duplicates: every message id is kept in a `seen` set; a repeated id is ignored but still acked.
- No loss on the phone side: unsent messages wait in an outbox and flush when the connection returns.
- Messages are drawn with `textContent`, so Arabic, quotes, braces and `\n` appear exactly as typed.
- Encryption hooks: `E2E.encrypt` before sending, `E2E.decrypt` after receiving (`client/crypto.js`).

## Tests
Each person keeps their test in `tests/`. Hassan: `tests/netprobe.html` (open `http://<ip>:8000/tests/netprobe.html`).
