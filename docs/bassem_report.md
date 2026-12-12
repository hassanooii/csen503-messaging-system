# Application protocols (Bassem)

- Protocol A uses WebSocket. On the HTTPS server the browser connects to `wss://<laptop-ip>:8000/ws/<username>` with its session cookie. The server pushes chat frames and confirms accepted sends with an acknowledgment.
- Protocol B uses authenticated HTTP requests. It sends messages to `/http/send`, checks `/http/poll/<username>` about once a second, and posts receipts to `/http/ack/<username>`.

## Original protocol benchmark

| Protocol | Delivered | Mean (ms) | Maximum (ms) | Delivered/s |
|---|---:|---:|---:|---:|
| WebSocket | 100 | 1.1 | 2.2 | 33.0 |
| HTTP polling | 100 | 616.8 | 1107.4 | 18.8 |

The original run in commit `724c557` used loopback and unauthenticated test clients. The team PDF shows a separate run on the assembled app with authenticated clients, recorded in [protocol_results.json](../tests/protocol_results.json).
