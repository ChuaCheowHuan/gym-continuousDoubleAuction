# V2 customer accounts

[Definitions](Reproduction.md) · [Pooled results](../../../runs/archive/research/Stage%201c%20customer/customer_groups.csv) · [Individual blocks](../../../runs/archive/research/Stage%201c%20customer/customer_blocks.csv)

Each row covers 512 markets. Every target holder counts, including customers who abstained. The trader column describes the separate signal trader. The customer information columns refer to each customer's own estimate. Deltas between these subgroups are descriptive.

Read each account as private benefit less execution cost and taker fees, plus revaluation, less inventory cost. Execution is measured against true value at the start of the step. Revaluation captures subsequent price moves. Components and surplus are rounded separately.

## Challenge

Ticks per customer

| Trader | Rule | Benefit | Execution | Fees | Revaluation | Before inventory | Inventory cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A | 548 | 435 | 138 | -43 | -67 | 659 | -726 | -1,093 |
| low | A | 648 | 454 | 164 | -35 | -5 | 743 | -748 | -1,325 |
| high | A | 645 | 462 | 163 | -37 | -18 | 733 | -751 | -1,318 |
| idle | B | 491 | 285 | 119 | -41 | 46 | 292 | -247 | -572 |
| low | B | 589 | 265 | 142 | -39 | 142 | 305 | -162 | -674 |
| high | B | 587 | 288 | 141 | -36 | 123 | 294 | -171 | -674 |
| idle | C | 523 | 246 | 133 | -46 | 99 | 549 | -451 | -948 |
| low | C | 627 | 379 | 160 | -39 | 49 | 620 | -571 | -1,181 |
| high | C | 628 | 402 | 160 | -38 | 28 | 613 | -585 | -1,186 |
| idle | D | 459 | 101 | 113 | -42 | 204 | 180 | 24 | -420 |
| low | D | 568 | 206 | 138 | -38 | 187 | 176 | 10 | -522 |
| high | D | 561 | 222 | 136 | -40 | 164 | 164 | 0 | -515 |

Participation and break-even benefit. Required benefit is the average ticks per filled lot needed to offset observed costs at fixed trades. A positive median can coexist with a negative mean.

| Trader | Rule | Holders | Served | Completion | Lost | P10 | Median | P90 | Earned/lot | Required/lot |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A | 1,302 | 88.1% | 67.7% | 62.8% | -3,030 | -421 | 1,134 | 31.9 | 74.1 |
| low | A | 1,302 | 90.9% | 80.8% | 63.4% | -2,874 | -430 | 946 | 31.6 | 68.0 |
| high | A | 1,302 | 90.8% | 80.5% | 63.8% | -2,960 | -424 | 882 | 31.5 | 68.3 |
| idle | B | 1,302 | 85.9% | 58.9% | 54.6% | -1,643 | -76 | 1,175 | 32.9 | 49.4 |
| low | B | 1,302 | 89.6% | 70.3% | 54.5% | -1,288 | -78 | 1,037 | 33.0 | 42.1 |
| high | B | 1,302 | 89.6% | 69.9% | 54.3% | -1,285 | -81 | 981 | 33.1 | 42.7 |
| idle | C | 1,302 | 87.3% | 65.4% | 59.1% | -2,448 | -252 | 1,331 | 31.5 | 58.7 |
| low | C | 1,302 | 90.7% | 78.9% | 58.8% | -2,611 | -234 | 952 | 31.3 | 59.9 |
| high | C | 1,302 | 90.6% | 79.0% | 58.8% | -2,613 | -253 | 908 | 31.3 | 60.5 |
| idle | D | 1,302 | 85.3% | 55.8% | 49.2% | -1,052 | 0 | 1,414 | 32.4 | 30.7 |
| low | D | 1,302 | 89.9% | 68.5% | 47.1% | -856 | 0 | 1,039 | 32.7 | 32.1 |
| high | D | 1,302 | 90.1% | 67.4% | 47.6% | -841 | 0 | 975 | 32.8 | 32.8 |

Mean surplus per target holder by customer information and by benefit tier. Each classification separately covers all target holders.

| Trader | Rule | No signal | Low | High | 12 ticks | 24 ticks | 32 ticks | 48 ticks |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A | -539 | -1,207 | -141 | -548 | -557 | -852 | -932 |
| low | A | -382 | -1,418 | -152 | -635 | -746 | -786 | -819 |
| high | A | -375 | -1,431 | -156 | -649 | -742 | -781 | -828 |
| idle | B | -554 | -42 | -25 | -63 | -36 | -439 | -425 |
| low | B | -338 | -52 | -23 | -73 | -148 | -223 | -198 |
| high | B | -334 | -77 | -24 | -80 | -175 | -221 | -201 |
| idle | C | 30 | -1,124 | -83 | -577 | -570 | -429 | -228 |
| low | C | -107 | -1,298 | -59 | -651 | -733 | -547 | -355 |
| high | C | -109 | -1,326 | -71 | -664 | -748 | -554 | -374 |
| idle | D | -24 | 64 | 41 | -70 | -69 | -25 | 264 |
| low | D | -106 | 92 | 84 | -80 | -148 | -1 | 272 |
| high | D | -97 | 65 | 71 | -89 | -170 | -14 | 277 |

## Development

Ticks per customer

| Trader | Rule | Benefit | Execution | Fees | Revaluation | Before inventory | Inventory cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A | 546 | 430 | 135 | 26 | 7 | 638 | -631 | -934 |
| low | A | 648 | 451 | 162 | 40 | 75 | 728 | -653 | -1,213 |
| high | A | 646 | 464 | 161 | 37 | 57 | 721 | -664 | -1,213 |
| idle | B | 499 | 322 | 120 | -0 | 56 | 299 | -242 | -495 |
| low | B | 594 | 278 | 142 | 9 | 184 | 310 | -127 | -640 |
| high | B | 592 | 305 | 141 | 13 | 159 | 301 | -142 | -639 |
| idle | C | 519 | 203 | 129 | 26 | 213 | 525 | -312 | -785 |
| low | C | 627 | 359 | 157 | 43 | 155 | 602 | -448 | -1,048 |
| high | C | 629 | 383 | 157 | 46 | 134 | 593 | -459 | -1,057 |
| idle | D | 461 | 96 | 112 | 7 | 260 | 177 | 83 | -315 |
| low | D | 563 | 189 | 136 | 19 | 258 | 176 | 82 | -442 |
| high | D | 561 | 218 | 135 | 19 | 228 | 164 | 63 | -463 |

Participation and break-even benefit. Required benefit is the average ticks per filled lot needed to offset observed costs at fixed trades. A positive median can coexist with a negative mean.

| Trader | Rule | Holders | Served | Completion | Lost | P10 | Median | P90 | Earned/lot | Required/lot |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A | 1,270 | 87.4% | 67.3% | 59.1% | -2,881 | -300 | 1,181 | 32.3 | 69.6 |
| low | A | 1,270 | 90.0% | 80.7% | 59.9% | -2,772 | -304 | 1,015 | 31.9 | 64.1 |
| high | A | 1,270 | 90.0% | 80.3% | 60.6% | -2,818 | -311 | 982 | 32.0 | 64.8 |
| idle | B | 1,270 | 86.5% | 60.1% | 51.5% | -1,748 | -29 | 1,147 | 33.0 | 49.0 |
| low | B | 1,270 | 89.4% | 70.7% | 51.9% | -1,438 | -29 | 1,101 | 33.4 | 40.6 |
| high | B | 1,270 | 89.4% | 70.1% | 52.6% | -1,431 | -36 | 1,020 | 33.6 | 41.6 |
| idle | C | 1,270 | 86.6% | 64.3% | 54.8% | -2,308 | -132 | 1,533 | 32.1 | 51.4 |
| low | C | 1,270 | 89.8% | 78.5% | 55.4% | -2,486 | -146 | 1,052 | 31.8 | 54.5 |
| high | C | 1,270 | 90.0% | 78.4% | 55.4% | -2,509 | -146 | 1,045 | 31.9 | 55.2 |
| idle | D | 1,270 | 86.0% | 55.9% | 46.1% | -1,035 | 0 | 1,396 | 32.8 | 26.9 |
| low | D | 1,270 | 89.5% | 67.7% | 45.0% | -876 | 0 | 1,123 | 33.1 | 28.3 |
| high | D | 1,270 | 89.6% | 67.2% | 45.4% | -857 | 0 | 1,069 | 33.2 | 29.5 |

Mean surplus per target holder by customer information and by benefit tier. Each classification separately covers all target holders.

| Trader | Rule | No signal | Low | High | 12 ticks | 24 ticks | 32 ticks | 48 ticks |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A | -566 | -1,037 | 1 | -485 | -367 | -726 | -924 |
| low | A | -431 | -1,250 | 26 | -575 | -531 | -724 | -774 |
| high | A | -443 | -1,258 | 13 | -585 | -548 | -724 | -788 |
| idle | B | -663 | 18 | 96 | 5 | -76 | -411 | -473 |
| low | B | -405 | 23 | 139 | 17 | -123 | -190 | -210 |
| high | B | -399 | -21 | 134 | 3 | -129 | -221 | -219 |
| idle | C | 75 | -941 | 102 | -496 | -320 | -320 | -118 |
| low | C | -100 | -1,131 | 147 | -581 | -514 | -458 | -247 |
| high | C | -116 | -1,145 | 146 | -588 | -526 | -456 | -275 |
| idle | D | -29 | 141 | 195 | 12 | -28 | 22 | 314 |
| low | D | -98 | 176 | 258 | 18 | -97 | 45 | 345 |
| high | D | -101 | 133 | 255 | 17 | -119 | 28 | 310 |
