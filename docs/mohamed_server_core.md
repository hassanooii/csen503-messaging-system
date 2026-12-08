# Server core and reliability (Mohamed)

This is an earlier implementation record. For the current multi-connection design, SQLite identity checks, and measured results, see the [README](../README.md), [scalability run](../tests/scalability_results.md), and [team report](CSEN503-Team-Report.pdf).

## Design
- **Stack:** Python 3, FastAPI, run by Uvicorn. The server runs on a laptop and listens on 0.0.0.0:8000, so phones on the same Wi-Fi can connect.
- **Client table:** the dictionary `clients` maps each username to its open connection. Three functions are offered to the team: `register_client`, `remove_client`, `send_to`. The protocol files call them and keep no client lists of their own.
- **Routing:** the server reads the `to` field, looks the recipient up in the table and writes the message into that connection. Messages use the shared JSON format: `id`, `from`, `to`, `text`, `time`.
- **Concurrency:** asyncio non-blocking I/O. One process serves all connections, and a silent client never blocks the others.

## Reliability
- **Closed sockets:** each client has its own handler with try/except/finally. A failure ends only that client's loop, and `finally` always removes its table entry. An entry is removed only if the table still holds that same connection, so an old connection cannot delete a user who has reconnected.
- **Silent drops (airplane mode):** a vanished phone sends no close signal, so the TCP connection stays half-open. WebSocket ping/pong heartbeats (ping every 3 s, timeout 3 s) remove a dead client within about 6 to 10 s.
- **No loss:** every message is saved as pending before delivery. A background job resends it every 2 s until the receiver sends `{"type": "ack", "id": ...}`. Pending messages for an offline user are delivered the moment they reconnect.
- **No duplicates:** the server remembers processed message ids (up to 100,000, oldest forgotten first). A repeated id is not routed again but is acknowledged again, so the sender can stop retrying.
- **Bad input:** a message that is not valid JSON, or lacks `id` or `to`, gets an error reply and the connection stays open.

## Statistics
- `/stats` is a live page that polls `/stats/data` once per second.
- It shows active connections, online users, total messages, messages per second (averaged over 5 s), messages waiting for an ack, duplicates ignored and uptime.

## Performance: scalability
- **Setup:** N fake clients in a ring over WebSocket, 20 messages per client of 100 characters, one message every 0.1 s per client, bots and server on one laptop. Delay is measured from just before sending to receipt by the recipient. Script: `tests/scalability.py`.

| Clients | Sent | Delivered | Lost | Avg delay (ms) | Median (ms) | 95th pct (ms) | Delivered/s |
|---|---|---|---|---|---|---|---|
| 5 | 100 | 100 | 0 | 1.1 | 1.1 | 1.8 | 47.6 |
| 10 | 200 | 200 | 0 | 1.5 | 1.4 | 2.1 | 94.8 |
| 25 | 500 | 500 | 0 | 3.2 | 3.3 | 4.3 | 236.3 |
| 50 | 1000 | 1000 | 0 | 6.1 | 5.5 | 8.7 | 480.2 |
| 100 | 2000 | 2000 | 0 | 12.2 | 11.2 | 18.4 | 952.1 |
| 200 | 4000 | 4000 | 0 | 20.4 | 20.6 | 31.4 | 1873.4 |

- **Delay:** the average rose from 1.1 ms (5 clients) to 20.4 ms (200 clients). More clients means more messages reach one Python process at the same time, so each waits slightly longer. Even the 95th percentile stayed near 31 ms.
- **Loss:** 0 of 8,000 messages were lost, which shows acks and resending work under load.
- **Throughput:** at 200 clients the offered load was about 2,000 messages per second and 1,873 per second were delivered, so the server kept up.

## Known limits
- Pending messages, remembered ids and statistics live in memory and are lost if the server restarts (Mamdouh's database covers history).
- The bots share the laptop with the server and there is no Wi-Fi in the path, so the test measures the server software, not the network.
- Each size was run once with 20 messages per client. Results vary a little between runs (the 50-client average was 8.7 ms in one run and 6.1 ms in another), and the server's limit was not reached at 200 clients.
- A message to a name that never connects stays pending forever.
