# Server core and reliability (Mohamed)

- FastAPI serves WebSocket, HTTP polling, and the stats page. The core stores active callbacks per account and removes the callback associated with a closed connection.
- SQLite stores messages and acknowledgment state. Identical retries reuse the same ID. The core retries pending deliveries every two seconds and reloads them from storage when the recipient reconnects.
- The live stats page reads /stats/data once a second.

## Scalability

The WebSocket benchmark ran authenticated bots in a ring on the same laptop as the server. Each bot sent 20 messages, spaced 0.1 s apart, with a 116-byte synthetic ciphertext body.

| Clients | Received/sent | Cutoff misses | Mean (ms) | p95 (ms) |
|---|---|---|---|---|
| 5 | 100/100 | 0 | 52.1 | 84.1 |
| 10 | 200/200 | 0 | 232.4 | 858.2 |
| 25 | 500/500 | 0 | 1517.2 | 4049.2 |
| 50 | 999/1000 | 1 | 3323.2 | 8670.4 |
| 100 | 1888/2000 | 112 | 5895.9 | 13771.2 |
| 200 | 2742/4000 | 1258 | 8141.0 | 14875.0 |

Delay and cutoff misses increased with client count. The benchmark did not profile the bottleneck. A cutoff miss means delivery was not observed within the test window.
