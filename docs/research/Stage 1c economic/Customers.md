# V2 customer accounts

[Definitions](Reproduction.md) · [Pooled results](../../../runs/archive/research/Stage%201c%20economic/customer_groups.csv) · [Individual blocks](../../../runs/archive/research/Stage%201c%20economic/customer_blocks.csv)

Each row covers 512 markets. Every target holder counts, including customers who abstained. The trader column describes the separate signal trader. The customer information columns refer to each customer's own estimate. Deltas between these subgroups are descriptive.

Read each account as private benefit less execution cost and taker fees, plus revaluation, less inventory cost. Execution is measured against true value at the start of the step. Revaluation captures subsequent price moves. Components and surplus are rounded separately.

## Challenge

Ticks per customer

| Trader | Rule | Benefit | Execution | Fees | Revaluation | Before inventory | Inventory cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 521 | 439 | 128 | 11 | -34 | 582 | -617 | -876 |
| low | A_natural | 625 | 463 | 156 | 5 | 12 | 684 | -673 | -1,197 |
| high | A_natural | 625 | 482 | 156 | 6 | -6 | 676 | -682 | -1,199 |
| idle | A_matched | 503 | 94 | 127 | -22 | 259 | 625 | -366 | -1,041 |
| low | A_matched | 534 | 173 | 136 | -29 | 195 | 647 | -451 | -1,054 |
| high | A_matched | 535 | 191 | 137 | -28 | 179 | 641 | -462 | -1,058 |
| idle | D_natural | 451 | 97 | 107 | 6 | 252 | 163 | 90 | -322 |
| low | D_natural | 545 | 201 | 131 | -6 | 208 | 169 | 38 | -462 |
| high | D_natural | 542 | 228 | 130 | 5 | 189 | 159 | 29 | -474 |
| idle | D_matched | 441 | -89 | 108 | -11 | 410 | 180 | 230 | -377 |
| low | D_matched | 490 | 83 | 122 | -7 | 278 | 175 | 104 | -430 |
| high | D_matched | 494 | 107 | 122 | -8 | 257 | 166 | 92 | -450 |

Participation and break-even benefit. Required benefit is the average ticks per filled lot needed to offset observed costs at fixed trades. A positive median can coexist with a negative mean.

| Trader | Rule | Holders | Served | Completion | Lost | P10 | Median | P90 | Earned/lot | Required/lot |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 1,265 | 87.2% | 64.7% | 59.6% | -2,757 | -295 | 1,064 | 32.4 | 70.7 |
| low | A_natural | 1,265 | 89.6% | 78.9% | 59.7% | -2,893 | -328 | 1,013 | 31.9 | 66.1 |
| high | A_natural | 1,265 | 89.6% | 79.1% | 60.3% | -2,866 | -362 | 991 | 31.8 | 66.5 |
| idle | A_matched | 1,265 | 83.8% | 79.5% | 52.9% | -2,480 | -138 | 1,405 | 31.6 | 54.6 |
| low | A_matched | 1,265 | 84.5% | 85.4% | 53.8% | -2,468 | -158 | 1,089 | 31.3 | 57.7 |
| high | A_matched | 1,265 | 84.6% | 85.5% | 54.4% | -2,459 | -168 | 1,053 | 31.2 | 58.2 |
| idle | D_natural | 1,265 | 83.6% | 54.3% | 46.6% | -1,081 | 0 | 1,313 | 33.4 | 26.7 |
| low | D_natural | 1,265 | 87.7% | 66.2% | 45.5% | -946 | 0 | 1,106 | 33.1 | 30.8 |
| high | D_natural | 1,265 | 87.7% | 65.5% | 46.4% | -960 | 0 | 1,027 | 33.3 | 31.4 |
| idle | D_matched | 1,265 | 82.1% | 67.8% | 41.3% | -834 | 0 | 1,654 | 32.5 | 15.5 |
| low | D_matched | 1,265 | 83.9% | 76.2% | 39.1% | -803 | 0 | 1,143 | 32.1 | 25.3 |
| high | D_matched | 1,265 | 84.0% | 76.6% | 38.7% | -795 | 0 | 1,129 | 32.3 | 26.3 |

Mean surplus per target holder by customer information and by benefit tier. Each classification separately covers all target holders.

| Trader | Rule | No signal | Low | High | 12 ticks | 24 ticks | 32 ticks | 48 ticks |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | -557 | -960 | -81 | -458 | -359 | -895 | -743 |
| low | A_natural | -451 | -1,224 | -77 | -611 | -514 | -931 | -636 |
| high | A_natural | -458 | -1,230 | -95 | -612 | -544 | -927 | -645 |
| idle | A_matched | 105 | -1,031 | -66 | -435 | -254 | -387 | -384 |
| low | A_matched | 2 | -1,123 | -103 | -479 | -378 | -569 | -381 |
| high | A_matched | -14 | -1,140 | -89 | -482 | -392 | -580 | -395 |
| idle | D_natural | 16 | 134 | 157 | 32 | 51 | -30 | 292 |
| low | D_natural | -140 | 146 | 202 | 34 | -49 | -123 | 275 |
| high | D_natural | -143 | 117 | 219 | 28 | -60 | -122 | 256 |
| idle | D_matched | 411 | 69 | 164 | 68 | 7 | 256 | 564 |
| low | D_matched | 70 | 94 | 192 | 62 | -50 | 22 | 362 |
| high | D_matched | 62 | 64 | 207 | 54 | -73 | 10 | 357 |

## Development

Ticks per customer

| Trader | Rule | Benefit | Execution | Fees | Revaluation | Before inventory | Inventory cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 529 | 408 | 131 | -17 | -27 | 612 | -640 | -928 |
| low | A_natural | 625 | 402 | 157 | -10 | 55 | 696 | -641 | -1,200 |
| high | A_natural | 621 | 420 | 156 | -11 | 35 | 683 | -649 | -1,196 |
| idle | A_matched | 493 | 147 | 123 | -36 | 186 | 591 | -405 | -1,039 |
| low | A_matched | 524 | 188 | 133 | -29 | 174 | 624 | -450 | -1,026 |
| high | A_matched | 523 | 196 | 133 | -30 | 164 | 616 | -452 | -1,021 |
| idle | D_natural | 460 | 77 | 111 | -39 | 233 | 173 | 60 | -345 |
| low | D_natural | 554 | 174 | 135 | -20 | 226 | 178 | 48 | -465 |
| high | D_natural | 548 | 200 | 133 | -19 | 196 | 167 | 30 | -476 |
| idle | D_matched | 446 | -49 | 110 | -34 | 352 | 182 | 170 | -393 |
| low | D_matched | 492 | 75 | 122 | -17 | 278 | 177 | 101 | -420 |
| high | D_matched | 492 | 97 | 121 | -17 | 256 | 167 | 89 | -426 |

Participation and break-even benefit. Required benefit is the average ticks per filled lot needed to offset observed costs at fixed trades. A positive median can coexist with a negative mean.

| Trader | Rule | Holders | Served | Completion | Lost | P10 | Median | P90 | Earned/lot | Required/lot |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 1,321 | 88.0% | 67.4% | 59.7% | -2,757 | -287 | 1,093 | 32.2 | 71.2 |
| low | A_natural | 1,321 | 89.8% | 80.7% | 59.7% | -2,689 | -296 | 932 | 31.8 | 64.4 |
| high | A_natural | 1,321 | 89.9% | 80.1% | 60.0% | -2,675 | -294 | 906 | 31.8 | 65.0 |
| idle | A_matched | 1,321 | 83.4% | 79.0% | 53.1% | -2,328 | -91 | 1,326 | 32.0 | 58.2 |
| low | A_matched | 1,321 | 83.8% | 85.5% | 52.1% | -2,330 | -83 | 1,003 | 31.5 | 58.4 |
| high | A_matched | 1,321 | 83.8% | 85.1% | 52.5% | -2,322 | -82 | 1,015 | 31.5 | 58.7 |
| idle | D_natural | 1,321 | 85.5% | 57.2% | 46.1% | -1,085 | 0 | 1,326 | 33.0 | 28.7 |
| low | D_natural | 1,321 | 88.7% | 69.5% | 44.2% | -899 | 0 | 1,087 | 32.7 | 29.9 |
| high | D_natural | 1,321 | 88.9% | 68.4% | 44.8% | -887 | 0 | 1,006 | 32.9 | 31.1 |
| idle | D_matched | 1,321 | 82.1% | 70.2% | 40.4% | -854 | 0 | 1,397 | 32.6 | 20.2 |
| low | D_matched | 1,321 | 83.3% | 78.4% | 39.5% | -722 | 0 | 1,012 | 32.2 | 25.6 |
| high | D_matched | 1,321 | 83.4% | 78.0% | 39.7% | -761 | 0 | 996 | 32.3 | 26.5 |

Mean surplus per target holder by customer information and by benefit tier. Each classification separately covers all target holders.

| Trader | Rule | No signal | Low | High | 12 ticks | 24 ticks | 32 ticks | 48 ticks |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | -557 | -934 | -234 | -490 | -543 | -813 | -714 |
| low | A_natural | -350 | -1,141 | -237 | -566 | -700 | -734 | -568 |
| high | A_natural | -352 | -1,158 | -237 | -572 | -719 | -727 | -580 |
| idle | A_matched | -16 | -948 | -107 | -448 | -358 | -388 | -426 |
| low | A_matched | -42 | -1,039 | -98 | -487 | -482 | -483 | -348 |
| high | A_matched | -39 | -1,046 | -102 | -493 | -482 | -491 | -343 |
| idle | D_natural | 10 | 148 | -16 | -55 | -45 | -21 | 355 |
| low | D_natural | -82 | 177 | 50 | -48 | -98 | -23 | 357 |
| high | D_natural | -82 | 140 | 30 | -65 | -115 | -43 | 336 |
| idle | D_matched | 277 | 106 | 93 | -27 | -3 | 213 | 495 |
| low | D_matched | 66 | 121 | 130 | -22 | -38 | 83 | 379 |
| high | D_matched | 65 | 97 | 117 | -38 | -51 | 56 | 383 |
