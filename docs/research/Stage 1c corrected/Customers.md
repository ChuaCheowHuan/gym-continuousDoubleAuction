# V2 customer accounts

[Definitions](Reproduction.md) · [Pooled results](../../../runs/archive/research/Stage%201c%20corrected/customer_groups.csv) · [Individual blocks](../../../runs/archive/research/Stage%201c%20corrected/customer_blocks.csv)

Each row covers 512 markets. Every target holder counts, including customers who abstained. The trader column describes the separate signal trader. The customer information columns refer to each customer's own estimate. Deltas between these subgroups are descriptive.

Read each account as private benefit less execution cost and taker fees, plus revaluation, less inventory cost. Execution is measured against true value at the start of the step. Revaluation captures subsequent price moves. Components and surplus are rounded separately.

## Challenge

Ticks per customer

| Trader | Rule | Benefit | Execution | Fees | Revaluation | Before inventory | Inventory cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A | 503 | 66 | 129 | 27 | 335 | 744 | -409 | -1,250 |
| low | A | 502 | 204 | 129 | 31 | 200 | 690 | -490 | -1,293 |
| high | A | 500 | 212 | 128 | 31 | 191 | 680 | -489 | -1,282 |
| idle | B | 516 | 89 | 133 | 27 | 321 | 748 | -427 | -1,210 |
| low | B | 546 | 243 | 141 | 37 | 199 | 726 | -527 | -1,219 |
| high | B | 542 | 252 | 140 | 41 | 191 | 718 | -527 | -1,217 |
| idle | C | 514 | 431 | 132 | 19 | -30 | 635 | -665 | -1,071 |
| low | C | 596 | 401 | 154 | 37 | 77 | 704 | -626 | -1,274 |
| high | C | 592 | 416 | 153 | 31 | 54 | 696 | -641 | -1,289 |
| idle | D | 520 | 429 | 133 | 16 | -26 | 638 | -664 | -1,009 |
| low | D | 617 | 426 | 160 | 43 | 73 | 719 | -646 | -1,220 |
| high | D | 613 | 441 | 159 | 38 | 51 | 712 | -662 | -1,219 |

Participation and break-even benefit. Required benefit is the average ticks per filled lot needed to offset observed costs at fixed trades. A positive median can coexist with a negative mean.

| Trader | Rule | Holders | Served | Completion | Lost | P10 | Median | P90 | Earned/lot | Required/lot |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A | 1,295 | 84.0% | 65.2% | 52.0% | -2,757 | -84 | 1,572 | 31.2 | 56.6 |
| low | A | 1,295 | 83.7% | 65.3% | 51.3% | -2,813 | -50 | 1,313 | 31.1 | 61.4 |
| high | A | 1,295 | 83.4% | 64.9% | 51.0% | -2,791 | -33 | 1,313 | 31.2 | 61.7 |
| idle | B | 1,295 | 87.1% | 67.1% | 54.1% | -2,805 | -137 | 1,633 | 31.1 | 56.9 |
| low | B | 1,295 | 89.7% | 71.6% | 56.9% | -2,847 | -205 | 1,351 | 30.9 | 60.7 |
| high | B | 1,295 | 89.1% | 70.9% | 56.4% | -2,853 | -198 | 1,314 | 31.0 | 61.1 |
| idle | C | 1,295 | 87.8% | 66.8% | 59.8% | -3,079 | -293 | 1,245 | 31.1 | 71.4 |
| low | C | 1,295 | 91.1% | 78.3% | 60.2% | -2,985 | -302 | 1,205 | 30.8 | 63.2 |
| high | C | 1,295 | 90.8% | 77.7% | 61.5% | -2,989 | -291 | 1,141 | 30.8 | 64.2 |
| idle | D | 1,295 | 87.8% | 67.7% | 59.7% | -3,136 | -273 | 1,279 | 31.1 | 70.8 |
| low | D | 1,295 | 90.6% | 81.4% | 60.4% | -2,966 | -322 | 1,143 | 30.7 | 62.8 |
| high | D | 1,295 | 90.8% | 80.8% | 61.2% | -2,948 | -306 | 1,129 | 30.7 | 63.8 |

Mean surplus per target holder by customer information and by benefit tier. Each classification separately covers all target holders.

| Trader | Rule | No signal | Low | High | 12 ticks | 24 ticks | 32 ticks | 48 ticks |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A | -77 | -925 | 52 | -490 | -392 | -337 | -413 |
| low | A | -265 | -941 | 38 | -506 | -447 | -520 | -490 |
| high | A | -259 | -939 | 27 | -504 | -454 | -505 | -496 |
| idle | B | -100 | -944 | 46 | -502 | -402 | -334 | -466 |
| low | B | -296 | -995 | 27 | -532 | -560 | -489 | -525 |
| high | B | -292 | -997 | 23 | -539 | -548 | -497 | -523 |
| idle | C | -685 | -966 | 17 | -515 | -546 | -679 | -947 |
| low | C | -388 | -1,130 | -11 | -577 | -654 | -610 | -667 |
| high | C | -406 | -1,150 | -9 | -611 | -676 | -599 | -681 |
| idle | D | -665 | -979 | 9 | -510 | -513 | -691 | -973 |
| low | D | -412 | -1,157 | -7 | -608 | -682 | -601 | -696 |
| high | D | -424 | -1,177 | -20 | -631 | -695 | -612 | -711 |

## Development

Ticks per customer

| Trader | Rule | Benefit | Execution | Fees | Revaluation | Before inventory | Inventory cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A | 515 | 101 | 131 | -10 | 273 | 742 | -469 | -1,248 |
| low | A | 518 | 222 | 132 | -9 | 155 | 677 | -521 | -1,268 |
| high | A | 521 | 236 | 132 | -2 | 151 | 672 | -521 | -1,248 |
| idle | B | 524 | 131 | 133 | -9 | 251 | 739 | -488 | -1,191 |
| low | B | 559 | 263 | 144 | -5 | 148 | 708 | -560 | -1,216 |
| high | B | 561 | 277 | 144 | -1 | 140 | 701 | -561 | -1,211 |
| idle | C | 521 | 519 | 131 | -8 | -137 | 607 | -744 | -1,013 |
| low | C | 607 | 446 | 156 | 4 | 9 | 691 | -682 | -1,284 |
| high | C | 604 | 456 | 155 | 1 | -6 | 681 | -688 | -1,291 |
| idle | D | 523 | 506 | 132 | -8 | -123 | 605 | -728 | -951 |
| low | D | 620 | 470 | 160 | 2 | -9 | 697 | -706 | -1,234 |
| high | D | 619 | 484 | 159 | 2 | -22 | 692 | -714 | -1,240 |

Participation and break-even benefit. Required benefit is the average ticks per filled lot needed to offset observed costs at fixed trades. A positive median can coexist with a negative mean.

| Trader | Rule | Holders | Served | Completion | Lost | P10 | Median | P90 | Earned/lot | Required/lot |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A | 1,329 | 85.6% | 65.4% | 55.8% | -2,469 | -157 | 1,365 | 31.6 | 60.4 |
| low | A | 1,329 | 85.8% | 65.9% | 54.4% | -2,469 | -132 | 1,076 | 31.6 | 63.3 |
| high | A | 1,329 | 85.9% | 66.1% | 54.9% | -2,473 | -128 | 1,092 | 31.6 | 63.3 |
| idle | B | 1,329 | 88.9% | 66.8% | 57.3% | -2,509 | -204 | 1,361 | 31.5 | 60.9 |
| low | B | 1,329 | 91.1% | 71.7% | 58.8% | -2,602 | -251 | 1,115 | 31.3 | 62.7 |
| high | B | 1,329 | 90.7% | 71.9% | 58.8% | -2,533 | -246 | 1,075 | 31.3 | 62.7 |
| idle | C | 1,329 | 88.7% | 65.7% | 62.0% | -2,976 | -322 | 889 | 31.8 | 77.3 |
| low | C | 1,329 | 91.6% | 77.9% | 62.9% | -2,782 | -351 | 857 | 31.3 | 66.4 |
| high | C | 1,329 | 91.6% | 77.4% | 62.9% | -2,741 | -343 | 844 | 31.3 | 67.0 |
| idle | D | 1,329 | 88.6% | 66.1% | 61.6% | -2,978 | -323 | 916 | 31.8 | 76.0 |
| low | D | 1,329 | 91.5% | 79.8% | 63.9% | -2,799 | -375 | 845 | 31.2 | 66.7 |
| high | D | 1,329 | 91.3% | 79.5% | 64.0% | -2,853 | -398 | 805 | 31.3 | 67.3 |

Mean surplus per target holder by customer information and by benefit tier. Each classification separately covers all target holders.

| Trader | Rule | No signal | Low | High | 12 ticks | 24 ticks | 32 ticks | 48 ticks |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A | -165 | -956 | -52 | -509 | -469 | -531 | -363 |
| low | A | -296 | -967 | -55 | -556 | -473 | -579 | -476 |
| high | A | -305 | -963 | -43 | -546 | -483 | -577 | -477 |
| idle | B | -198 | -972 | -52 | -521 | -488 | -542 | -398 |
| low | B | -327 | -1,033 | -54 | -599 | -551 | -592 | -498 |
| high | B | -334 | -1,034 | -44 | -591 | -554 | -592 | -506 |
| idle | C | -856 | -1,014 | -55 | -519 | -550 | -938 | -967 |
| low | C | -462 | -1,199 | -70 | -648 | -693 | -717 | -667 |
| high | C | -474 | -1,203 | -69 | -665 | -689 | -730 | -664 |
| idle | D | -816 | -1,010 | -51 | -508 | -513 | -906 | -982 |
| low | D | -483 | -1,236 | -74 | -653 | -731 | -753 | -681 |
| high | D | -497 | -1,247 | -66 | -657 | -750 | -751 | -692 |
