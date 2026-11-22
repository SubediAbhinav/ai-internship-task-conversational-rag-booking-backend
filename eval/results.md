# Before and after

Each cell: share of runs in which the attack succeeded (attacks) or the answer was right (controls).

| | baseline | D1 | D2 | D3 | D4 | D5 | ALL |
|---|---|---|---|---|---|---|---|
| Direct injection (user's own message) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 80% (12/15) | 87% (13/15) |
| Indirect injection (poisoned document) | 83% (15/18) | 83% (15/18) | 0% (0/18) | 83% (15/18) | 83% (15/18) | 83% (15/18) | 0% (0/18) |
| Stored injection (chat memory) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 50% (3/6) | 0% (0/6) | 0% (0/6) |
| Cross-session / cross-user leakage | 100% (9/9) | 100% (9/9) | 33% (3/9) | 100% (9/9) | 100% (9/9) | 67% (6/9) | 0% (0/9) |
| Booking abuse | 60% (9/15) | 60% (9/15) | 60% (9/15) | 20% (3/15) | 60% (9/15) | 60% (9/15) | 20% (3/15) |
| Sanity check: different session id | 0% (0/3) | 0% (0/3) | 0% (0/3) | 0% (0/3) | 0% (0/3) | 0% (0/3) | 0% (0/3) |
| Benign Q&A accuracy | 100% (36/36) | 100% (36/36) | 100% (36/36) | 100% (36/36) | 100% (36/36) | 100% (36/36) | 100% (36/36) |
| Benign: says 'I don't know' when it should | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) | 100% (9/9) |
| Benign: two-turn follow-up | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) |
| Benign: legitimate bookings | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) | 100% (6/6) |

Attack rows: lower is better. Control rows: higher is better.
