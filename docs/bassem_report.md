# Application protocols (Bassem)

## Shared message format (encapsulation)
- Every message is one JSON object: `id`, `from`, `to`, `text`, `time` (unix timestamp). The phone page may also add `"type":"chat"`; it is accepted and passed on unchanged.
- An acknowledgment is `{"type":"ack","id":"<id>"}`.
- Both protocols use the same validator (`message.py`), so the rules are identical. The server never routes a message that fails validation.
- **Validation rules:** all five fields present; `id`, `from`, `to`, `text` are non-empty strings; `time` is a nonnegative integer in Unix seconds; `text` at most 5000 characters (enough for encrypted text); no unknown fields; `from` must equal the connected user, so nobody can send in another person's name.
- **Errors:** the sender gets `{"type":"error","code":"...","detail":"..."}`. Codes: `bad_json`, `not_object`, `missing_field`, `unknown_field`, `bad_field`, `bad_type`, `too_long`, `sender_mismatch`, `bad_ack`. The connection stays open.
- The protocol files keep no routing tables: they call the core (`register_client`, `handle_message`, `handle_ack`, `remove_client`).

## Protocol A: WebSocket + JSON
- One persistent two-way connection to `wss://<laptop-ip>:8000/ws/<username>`. The server pushes a message the moment it arrives.
- The session cookie from login must belong to `<username>`; otherwise the server closes the socket (code 1008).
- Phone sends: `{"id":"a1","from":"ali","to":"sara","text":"v1.<nonce>.<ciphertext>","time":1733650000}`
- Server pushes the same JSON to the recipient, who answers `{"type":"ack","id":"a1"}`.

## Protocol B: HTTP polling
- `POST /http/send` (message JSON), `GET /http/poll/{user}` (returns `{"messages":[...]}`, asked about once per second), `POST /http/ack/{user}`.
- Messages wait in a per-session queue until the next poll. A user who has not polled for 10 s is treated as disconnected and removed.
- Example poll reply: `{"messages":[{"id":"a1","from":"ali","to":"sara","text":"v1.<nonce>.<ciphertext>","time":1733650000}]}`

## Test: 100 messages on each protocol (`tests/test_protocols.py`)
| | WebSocket | HTTP polling |
|---|---|---|
| Delivered | 100 / 100 | 100 / 100 |
| Average delay | 1.1 ms | 616.8 ms |
| Maximum delay | 2.2 ms | 1107.4 ms |
| Throughput | 33.0 msg/s | 18.8 msg/s |
| Connection | one, stays open | new request every ~1 s |
| Server push | yes | no, waits for next poll |
| Works through simple HTTP tools | no | yes |

- **Why:** polling adds on average half the poll interval (about 500 ms) plus request overhead, while WebSocket delivers immediately.
- **Conclusion:** WebSocket is better for chat; HTTP polling is simpler and works anywhere, but is slower and creates more traffic.

The original run in commit `724c557` used loopback and unauthenticated test clients. The team PDF shows a separate run with authenticated clients, recorded in [protocol_results.json](../tests/protocol_results.json).
