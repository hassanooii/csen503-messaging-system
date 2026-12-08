Setup: full server (login, SQLite storage, WebSocket), 20 messages per client, 100 characters each (v1 encrypted format), ring pattern, one message every 0.1s per client, all on one laptop.

| Clients | Sent | Delivered | Lost | Avg delay (ms) | Median (ms) | 95th percentile (ms) | Delivered per second |
|---|---|---|---|---|---|---|---|
| 5 | 100 | 100 | 0 | 311.3 | 202.4 | 1162.8 | 35.1 |
| 10 | 200 | 188 | 12 | 1240.4 | 704.5 | 2999.6 | 36.2 |
| 25 | 500 | 272 | 228 | 1856.1 | 1702.5 | 5216.6 | 38.6 |
| 50 | 1000 | 288 | 712 | 2183.8 | 2032.4 | 5343.6 | 36.1 |
| 100 | 2000 | 326 | 1674 | 2271.5 | 2205.5 | 4409.4 | 46.4 |
| 200 | 4000 | 251 | 3749 | 2769.9 | 2669.2 | 6172.1 | 31.6 |