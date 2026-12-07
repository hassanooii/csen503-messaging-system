# Mamdouh’s walkthrough

## Follow one message

1. **Open the database.** In `server/storage.py`, start with `init_db()`. Find the three tables and say what one row represents in each. Then explain why we use `IF NOT EXISTS`.
2. **Save a message and read history.** Trace Alice sending `msg-1` to Bob through `save_message()`. Map the five values to the five SQL placeholders. Then read `get_history("bob")` and explain why it puts Bob's username into two placeholders.
3. **Register and log in.** Read `register_user()` and `verify_password()` together. Find the line that makes the salt and the line that reuses it. Next, trace `login_user()` and `session_user()`. The browser holds the random token in a cookie. SQLite holds its hash and uses it to find the account. In `server/auth.py`, find the check that stops Alice from asking for Bob's history.
4. **Replay a missed message.** Read `get_missed_messages()` and `mark_delivered()`. Pretend Bob is offline when Alice sends a message. Then find the exact SQL condition that changes after his phone sends an acknowledgment. The receipt means his phone got the message. It may still need the key to read it.
5. **Follow the encrypted text.** In `client/app.js`, read `sendText()` and `addIncoming()`. Then read `encrypt()` and `decrypt()` in `client/crypto.js`. The shared key is the secret. The nonce is a random value that can travel with the ciphertext. Keep the same conversation key to read older messages.
6. **Rehearse the evaluation.** Explain the database, login, replay, and encryption steps using one message. Give the two benchmark means and explain that the benchmark ran through local HTTP on one laptop.

## Run the local demo

From the repo root, install the team's dependencies and run the demo.

```powershell
python -m pip install -r requirements.txt
python -m uvicorn tests.mamdouh_demo:app --host 127.0.0.1 --port 8000
```

Open **http://localhost:8000** in two separate browser profiles, or in one normal window and one private window. Register Alice and Bob with separate usernames. Sign in and select the other person. On one device, use **Set or copy chat key** to generate a key, copy it, and confirm it. Paste the same key into that conversation on the other device. For a phone on the Wi-Fi network, serve the page over trusted HTTPS so browser encryption is available. Use the same key on a new device to unlock the saved conversation. Share keys privately with the chat partner.

Once both sessions are set up, close Bob's window, send a message from Alice, and reopen Bob's window. Check that the message appears once. Switch the protocol dropdown and repeat. The demo stores data in `server/mamdouh-demo.db`.

```powershell
python -m pip install httpx
python -m unittest -v tests.test_mamdouh_features
node --test tests/test_mamdouh_crypto.mjs
node tests/benchmark_mamdouh_encryption.mjs
```

## Team integration

- **Mohamed:** Set `app.state.db_path = storage.DB_PATH`, run `storage.init_db(app.state.db_path)` in the FastAPI startup lifespan, and include `server.auth.router` before mounting the static files. Call `save_message(message, db_path)` before trying live delivery. Its Boolean return value tells you whether SQLite added the ID. It raises `ValueError` for an invalid encrypted envelope. For a concurrent or asynchronous core, run SQLite calls in a worker thread.
- **Bassem:** The same-origin browser sends its session cookie on HTTP and WebSocket requests. Use `server.auth.require_user` for HTTP and `storage.session_user(websocket.cookies.get(SESSION_COOKIE), db_path)` for WebSockets. Check the WebSocket origin. Use the authenticated account to check the message sender and to record acknowledgments. Push `get_missed_messages(username, db_path)` on WebSocket reconnect and return it on HTTP poll. Only `mark_delivered(username, id, db_path)` clears a pending receipt. Keep the chat JSON fields intact because the browser checks the ID, sender, recipient, and time during decryption.
- **Hassan:** Keep the existing chat format and routes. The page restores the account from `/api/session` and lets each conversation import its shared key. Serve the UI and API from the same origin.
- `tests/mamdouh_demo.py` exercises these hooks with development transports. The team production routing, retry scheduling, and statistics are still owned by Mohamed and Bassem.
