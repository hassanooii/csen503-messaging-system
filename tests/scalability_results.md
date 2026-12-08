Setup: WebSocket, 20 messages per client, 100 characters each, ring pattern, one message every 0.1s per client, all on one laptop.

| Clients | Sent | Delivered | Lost | Avg delay (ms) | Median (ms) | 95th percentile (ms) | Delivered per second |
|---|---|---|---|---|---|---|---|
| 5 | 100 | 100 | 0 | 1.1 | 1.1 | 1.8 | 47.6 |
| 10 | 200 | 200 | 0 | 1.5 | 1.4 | 2.1 | 94.8 |
| 25 | 500 | 500 | 0 | 3.2 | 3.3 | 4.3 | 236.3 |
| 50 | 1000 | 1000 | 0 | 6.1 | 5.5 | 8.7 | 480.2 |
| 100 | 2000 | 2000 | 0 | 12.2 | 11.2 | 18.4 | 952.1 |
| 200 | 4000 | 4000 | 0 | 20.4 | 20.6 | 31.4 | 1873.4 |