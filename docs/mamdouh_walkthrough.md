# Mamdouh’s walkthrough

## Follow one message

1. **Open the database.** In `server/storage.py`, start with `init_db()`. Find the three tables and say what one row represents in each. Then explain why we use `IF NOT EXISTS`.
2. **Save a message and read history.** Trace Alice sending `msg-1` to Bob through `save_message()`. Map the five values to the five SQL placeholders. Then read `get_history("bob")` and explain why it puts Bob's username into two placeholders.
3. **Register and log in.** Read `register_user()` and `verify_password()` together. Find the line that makes the salt and the line that reuses it. Next, trace `login_user()` and `session_user()`. The browser holds the random token in a cookie. SQLite holds its hash and uses it to find the account. In `server/auth.py`, find the check that stops Alice from asking for Bob's history.
4. **Replay a missed message.** Read `get_missed_messages()` and `mark_delivered()`. Pretend Bob is offline when Alice sends a message. Then find the exact SQL condition that changes after his phone sends an acknowledgment. The receipt means his phone got the message. It may still need the key to read it.
5. **Follow the encrypted text.** In `client/app.js`, read `sendText()` and `addIncoming()`. Then read `encrypt()` and `decrypt()` in `client/crypto.js`. The shared key is the secret. The nonce is a random value that can travel with the ciphertext. Keep the same conversation key to read older messages.
6. **Rehearse the evaluation.** Explain the database, login, replay, and encryption steps using one message. Give the two benchmark means and explain that the benchmark ran through local HTTP on one laptop.

## Run the assembled server locally

From the repo root, install the team's dependencies and run the team app.

```powershell
python -m pip install -r requirements.txt
python -m uvicorn server.core:app --host 127.0.0.1 --port 8000
```

Open **http://localhost:8000** in two separate browser profiles, or in one normal window and one private window. Register Alice and Bob with separate usernames. Sign in and select the other person.

## Set up HTTPS and keys before the phone demo

Phone browsers need an HTTPS address for Web Crypto. A phone opening the laptop’s plain HTTP address sees a message directing it to HTTPS. Use one stable address throughout rehearsal and grading, since browsers keep sessions and saved chat keys separately for each address.

1. If the team has an HTTPS hostname and certificate that the phones already trust, use that hostname. For a LAN rehearsal with team-owned phones, [mkcert](https://github.com/FiloSottile/mkcert#mobile-devices) can generate a certificate for the laptop’s Wi-Fi IP. On the tested phone, tapping Advanced then Proceed on the certificate warning was enough for Web Crypto and the WebSocket to work, so no certificate is installed on the phone. If a phone's browser refuses to continue after the warning, use the fallback below after checking with the TA.
2. For the mkcert option, run the following from the repo root after installing mkcert. Use the laptop's Wi-Fi IPv4 address from `ipconfig`. The certificate and private key stay outside the repo. Keep the server key and the CA key on the laptop.

   ```powershell
   $lanIp = Read-Host 'Laptop Wi-Fi IPv4 address'
   $tlsDir = Join-Path $env:LOCALAPPDATA 'csen503-demo-tls'
   New-Item -ItemType Directory -Force $tlsDir | Out-Null
   $cert = Join-Path $tlsDir 'server.pem'
   $key = Join-Path $tlsDir 'server-key.pem'
   mkcert -cert-file $cert -key-file $key $lanIp localhost 127.0.0.1
   python -m uvicorn server.core:app --host 0.0.0.0 --port 8000 --ssl-certfile $cert --ssl-keyfile $key --ws-ping-interval 4 --ws-ping-timeout 4
   ```

   Fallback, only if a phone refuses to continue after the warning and the TA approves: `mkcert -CAROOT` prints the folder containing the public CA certificate, `rootCA.pem`. Install only that public CA certificate on the test phones. On iOS, manually installed roots also need full trust enabled in [Certificate Trust Settings](https://support.apple.com/en-us/102390). On Android, follow the phone’s instructions to install a user CA and check trust in the browser used for the demo. Open `https://<laptop-ip>:8000/stats` without a certificate warning before testing chat. If the Wi-Fi IP changes, issue a certificate for the new address. Use `tests.mamdouh_demo:app` to rehearse against the standalone demo.
3. Before the timed demo, open the same conversation on both phones. Alice selects **Chat key → Generate → Copy → Save key**. Share the copied key privately with Bob. Bob opens **Chat key**, pastes it, and presses **Save key**. Repeat for each pair shown in the demo. Keep using the same key for each pair to read its history.
4. Send one message in both directions. Then take Bob offline, send a new message from Alice, and bring Bob back online with his chat page still open. Confirm that it appears once without a refresh. Repeat for both protocols after the team server is integrated.

The team app stores its data in `server/chat.db`. The standalone demo stores data in `server/mamdouh-demo.db`.

```powershell
python -m pip install httpx
python -m unittest -v tests.test_integrated_chat tests.test_mamdouh_features
node --test tests/test_mamdouh_crypto.mjs
node tests/benchmark_mamdouh_encryption.mjs
```

## Team integration

- **Mohamed:** Set `app.state.db_path = storage.DB_PATH`, run `storage.init_db(app.state.db_path)` in the FastAPI startup lifespan, and include `server.auth.router` before mounting the static files. Call `save_message(message, db_path)` before trying live delivery. Its Boolean return value tells you whether SQLite added the ID. It raises `ValueError` for an invalid encrypted envelope. For a concurrent or asynchronous core, run SQLite calls in a worker thread.
- **Bassem:** The same-origin browser sends its session cookie on HTTP and WebSocket requests. Use `server.auth.require_user` for HTTP and `storage.session_user(websocket.cookies.get(SESSION_COOKIE), db_path)` for WebSockets. Check the WebSocket origin. Use the authenticated account to check the message sender and to record acknowledgments. Push `get_missed_messages(username, db_path)` on WebSocket reconnect and return it on HTTP poll. Only `mark_delivered(username, id, db_path)` clears a pending receipt. Keep the chat JSON fields intact because the browser checks the ID, sender, recipient, and time during decryption.
- **Hassan:** Keep the existing chat format and routes. The page restores the account from `/api/session` and lets each conversation import its shared key. Serve the UI and API from the same origin.
- `tests/mamdouh_demo.py` exercises these hooks with development transports. The team production routing, retry scheduling, and statistics are still owned by Mohamed and Bassem.
