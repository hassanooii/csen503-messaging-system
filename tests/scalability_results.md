Setup: full server (login, SQLite storage, WebSocket), 20 messages per client, 100 characters each (v1 encrypted format), ring pattern, one message every 0.1s per client, all on one laptop.

| Clients | Sent | Delivered | Not observed by cutoff | Avg delay (ms) | Median (ms) | 95th percentile (ms) | Delivered per second |
|---|---|---|---|---|---|---|---|
| 5 | 100 | 100 | 0 | 52.1 | 49.4 | 84.1 | 48.7 |
| 10 | 200 | 200 | 0 | 232.4 | 115.7 | 858.2 | 73.5 |
| 25 | 500 | 500 | 0 | 1517.2 | 1055.7 | 4049.2 | 83.0 |
| 50 | 1000 | 999 | 1 | 3323.2 | 2481.4 | 8670.4 | 84.8 |
| 100 | 2000 | 1888 | 112 | 5895.9 | 5313.6 | 13771.2 | 110.0 |
| 200 | 4000 | 2742 | 1258 | 8141.0 | 8026.5 | 14875.0 | 160.3 |