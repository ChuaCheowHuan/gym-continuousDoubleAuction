# Informed participation and demand-flow scorecards

[Interpretation](Reproduction.md) | [Full summary](../../../runs/archive/research/Stage%201c%20informed/summary.csv) | [Paired changes](../../../runs/archive/research/Stage%201c%20informed/differences.csv)

A is the existing filtered signal trader (idle rows are off). B considers waiting, C allows for modeled exit cost and D combines both. Suppliers and customers are corrected D, except the A-customer controls. Each line aggregates eight blocks. All registered gate counts use unrounded values.

## Challenge / legacy

Joint and component gate counts out of eight. Idle counts are diagnostic.

| Flow / rule | Signal | Net S0 | Net S1 | U S0 | U S1 | Customer | Market | Volume | Signal | Original | Joint |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 8 | 8 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_natural | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| A_natural | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| B_natural | filtered_low | 6 | 6 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| B_natural | filtered_high | 6 | 6 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_natural | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| C_natural | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| D_natural | filtered_low | 6 | 6 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_natural | filtered_high | 6 | 6 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_minimum | idle | 8 | 8 | 1 | 2 | 8 | 8 | 8 | 8 | 1 | 1 |
| A_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| A_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| B_minimum | filtered_low | 3 | 3 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| B_minimum | filtered_high | 3 | 3 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_minimum | filtered_low | 3 | 5 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_minimum | filtered_high | 3 | 4 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_coordinated | idle | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |
| A_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| A_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| B_coordinated | filtered_low | 1 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| B_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_coordinated | filtered_low | 2 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_independent | idle | 8 | 8 | 8 | 7 | 8 | 8 | 8 | 8 | 7 | 7 |
| A_independent | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| A_independent | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| D_independent | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_independent | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_customerA | idle | 8 | 8 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_customerA | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 4 | 0 | 0 |
| A_customerA | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 4 | 0 | 0 |
| A_priorTrimmed | idle | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |

Informed participation. Direct costs combine its taker fees, corresponding maker fees and its inventory charge.

| Flow / rule | Signal | Lots | Signal / customer volume | Trade share | Turns | Reversals | Net | Risk | Taker fee | Maker fee | Direct cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_natural | filtered_low | 44.9 | 0.97 | 100.0% | 23.1 | 3.4 | 1,015 | 1,015 | 359 | 180 | 1,554 | 0 | -1,517 |
| A_natural | filtered_high | 43.9 | 0.96 | 99.8% | 22.7 | 3.3 | 1,058 | 1,016 | 352 | 176 | 1,544 | 41 | -1,465 |
| B_natural | filtered_low | 11.5 | 0.25 | 96.3% | 5.1 | 0.9 | 525 | 187 | 92 | 46 | 325 | 338 | -765 |
| B_natural | filtered_high | 11.3 | 0.25 | 96.3% | 4.9 | 0.9 | 528 | 191 | 91 | 46 | 328 | 338 | -757 |
| C_natural | filtered_low | 35.4 | 0.78 | 98.6% | 18.0 | 2.9 | 1,265 | 805 | 284 | 142 | 1,231 | 460 | -1,154 |
| C_natural | filtered_high | 34.7 | 0.77 | 98.8% | 17.7 | 2.8 | 1,266 | 793 | 278 | 139 | 1,210 | 473 | -1,085 |
| D_natural | filtered_low | 9.3 | 0.20 | 85.7% | 4.0 | 0.8 | 543 | 152 | 75 | 37 | 264 | 391 | -597 |
| D_natural | filtered_high | 9.0 | 0.20 | 85.7% | 3.9 | 0.8 | 549 | 152 | 72 | 36 | 260 | 397 | -594 |
| A_minimum | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_minimum | filtered_low | 42.4 | 0.85 | 100.0% | 21.0 | 3.7 | 519 | 438 | 338 | 169 | 945 | 81 | -840 |
| A_minimum | filtered_high | 41.1 | 0.83 | 100.0% | 20.5 | 3.5 | 579 | 457 | 329 | 165 | 951 | 122 | -802 |
| B_minimum | filtered_low | 8.7 | 0.18 | 94.1% | 3.8 | 0.9 | 321 | 23 | 69 | 35 | 127 | 298 | -316 |
| B_minimum | filtered_high | 9.1 | 0.18 | 94.9% | 3.9 | 0.9 | 325 | 26 | 72 | 36 | 135 | 299 | -328 |
| C_minimum | filtered_low | 29.6 | 0.60 | 98.0% | 14.5 | 2.7 | 679 | 282 | 236 | 118 | 636 | 397 | -530 |
| C_minimum | filtered_high | 29.4 | 0.60 | 98.8% | 14.4 | 2.7 | 739 | 293 | 235 | 117 | 646 | 446 | -507 |
| D_minimum | filtered_low | 6.2 | 0.13 | 82.4% | 2.6 | 0.6 | 319 | 13 | 49 | 25 | 87 | 306 | -223 |
| D_minimum | filtered_high | 6.6 | 0.13 | 83.0% | 2.7 | 0.6 | 317 | 15 | 52 | 26 | 93 | 302 | -233 |
| A_coordinated | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_coordinated | filtered_low | 45.6 | 1.02 | 100.0% | 22.8 | 3.8 | 583 | 569 | 364 | 182 | 1,115 | 13 | -1,018 |
| A_coordinated | filtered_high | 45.1 | 1.02 | 100.0% | 22.5 | 3.6 | 675 | 586 | 360 | 180 | 1,126 | 89 | -962 |
| B_coordinated | filtered_low | 18.3 | 0.42 | 97.7% | 7.8 | 1.6 | 528 | 201 | 145 | 73 | 419 | 327 | -740 |
| B_coordinated | filtered_high | 18.2 | 0.42 | 97.9% | 7.8 | 1.5 | 563 | 202 | 145 | 72 | 419 | 361 | -708 |
| C_coordinated | filtered_low | 31.9 | 0.72 | 99.0% | 15.9 | 2.8 | 805 | 385 | 254 | 127 | 767 | 419 | -647 |
| C_coordinated | filtered_high | 31.9 | 0.73 | 99.0% | 15.9 | 2.8 | 850 | 388 | 254 | 127 | 770 | 462 | -607 |
| D_coordinated | filtered_low | 11.9 | 0.27 | 89.6% | 5.0 | 1.0 | 544 | 130 | 94 | 47 | 271 | 415 | -494 |
| D_coordinated | filtered_high | 12.0 | 0.28 | 90.2% | 5.1 | 1.0 | 572 | 132 | 95 | 48 | 275 | 440 | -489 |
| A_independent | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_independent | filtered_low | 47.3 | 1.06 | 100.0% | 23.5 | 4.0 | 640 | 587 | 378 | 189 | 1,153 | 54 | -1,001 |
| A_independent | filtered_high | 47.3 | 1.07 | 100.0% | 23.5 | 3.9 | 700 | 608 | 378 | 189 | 1,175 | 92 | -959 |
| D_independent | filtered_low | 12.9 | 0.29 | 90.4% | 5.5 | 1.2 | 553 | 134 | 102 | 51 | 288 | 419 | -483 |
| D_independent | filtered_high | 13.0 | 0.30 | 91.4% | 5.6 | 1.2 | 595 | 147 | 103 | 52 | 301 | 449 | -496 |
| A_customerA | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_customerA | filtered_low | 44.8 | 0.90 | 100.0% | 23.8 | 3.3 | 1,229 | 1,206 | 358 | 179 | 1,743 | 23 | -1,723 |
| A_customerA | filtered_high | 44.2 | 0.89 | 99.8% | 23.4 | 3.2 | 1,266 | 1,206 | 354 | 177 | 1,736 | 60 | -1,684 |
| A_priorTrimmed | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Demand and arrivals. Quantities per market. Release steps start at zero. Fill steps start at one. Pair shares are calculated over corresponding requested buy/sell lots.

| Flow / rule | Signal | Gross | Trimmed | Net | Release step | Paired release | Paired gap | Customer lots | Executed net | Completion | Served | Fill step | Late share |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 44.0 | 21.4 | 70.3% | 99.8% | 8.3 | 0.0% |
| A_natural | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 46.2 | 23.9 | 73.9% | 99.9% | 10.1 | 0.1% |
| A_natural | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 46.0 | 23.7 | 73.5% | 99.9% | 9.6 | 0.1% |
| B_natural | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 45.9 | 23.4 | 73.3% | 99.9% | 8.9 | 0.0% |
| B_natural | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 45.8 | 23.3 | 73.2% | 99.9% | 8.7 | 0.0% |
| C_natural | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 45.5 | 23.1 | 72.7% | 99.9% | 9.2 | 0.1% |
| C_natural | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 45.4 | 23.0 | 72.5% | 99.8% | 9.0 | 0.1% |
| D_natural | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 45.4 | 22.9 | 72.5% | 99.8% | 8.6 | 0.0% |
| D_natural | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 45.3 | 22.8 | 72.3% | 99.8% | 8.5 | 0.0% |
| A_minimum | idle | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.6 | 11.3 | 79.3% | 100.0% | 8.1 | 0.0% |
| A_minimum | filtered_low | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.7 | 11.5 | 79.3% | 100.0% | 7.5 | 0.0% |
| A_minimum | filtered_high | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.6 | 11.5 | 79.2% | 100.0% | 7.5 | 0.0% |
| B_minimum | filtered_low | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.7 | 11.4 | 79.4% | 100.0% | 7.8 | 0.0% |
| B_minimum | filtered_high | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.6 | 11.3 | 79.3% | 100.0% | 7.6 | 0.0% |
| C_minimum | filtered_low | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.5 | 11.3 | 79.1% | 100.0% | 7.6 | 0.0% |
| C_minimum | filtered_high | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.5 | 11.3 | 79.0% | 100.0% | 7.5 | 0.0% |
| D_minimum | filtered_low | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.6 | 11.3 | 79.2% | 100.0% | 7.8 | 0.0% |
| D_minimum | filtered_high | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 49.6 | 11.3 | 79.2% | 100.0% | 7.9 | 0.0% |
| A_coordinated | idle | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 43.6 | 8.8 | 69.6% | 99.9% | 112.8 | 0.3% |
| A_coordinated | filtered_low | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 44.6 | 9.9 | 71.2% | 100.0% | 115.0 | 0.4% |
| A_coordinated | filtered_high | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 44.4 | 9.8 | 70.9% | 100.0% | 114.4 | 0.4% |
| B_coordinated | filtered_low | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 43.9 | 9.3 | 70.1% | 100.0% | 112.4 | 0.2% |
| B_coordinated | filtered_high | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 43.9 | 9.4 | 70.1% | 100.0% | 112.6 | 0.3% |
| C_coordinated | filtered_low | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 44.1 | 9.3 | 70.4% | 100.0% | 113.9 | 0.4% |
| C_coordinated | filtered_high | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 44.0 | 9.3 | 70.2% | 100.0% | 113.8 | 0.5% |
| D_coordinated | filtered_low | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 43.7 | 9.0 | 69.9% | 100.0% | 112.6 | 0.3% |
| D_coordinated | filtered_high | 62.6 | 0.0 | 12.9 | 128.4 | 100.0% | 0.0 | 43.7 | 9.0 | 69.7% | 100.0% | 112.4 | 0.3% |
| A_independent | idle | 62.6 | 0.0 | 12.9 | 129.1 | 0.4% | 82.2 | 43.3 | 8.7 | 69.2% | 100.0% | 113.3 | 0.3% |
| A_independent | filtered_low | 62.6 | 0.0 | 12.9 | 129.1 | 0.4% | 82.2 | 44.5 | 10.0 | 71.1% | 100.0% | 115.9 | 0.4% |
| A_independent | filtered_high | 62.6 | 0.0 | 12.9 | 129.1 | 0.4% | 82.2 | 44.2 | 9.8 | 70.7% | 100.0% | 115.4 | 0.5% |
| D_independent | filtered_low | 62.6 | 0.0 | 12.9 | 129.1 | 0.4% | 82.2 | 43.5 | 9.0 | 69.6% | 100.0% | 113.1 | 0.3% |
| D_independent | filtered_high | 62.6 | 0.0 | 12.9 | 129.1 | 0.4% | 82.2 | 43.5 | 9.0 | 69.4% | 100.0% | 113.0 | 0.3% |
| A_customerA | idle | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 46.9 | 23.3 | 74.9% | 99.8% | 6.2 | 0.0% |
| A_customerA | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 50.1 | 26.6 | 80.0% | 100.0% | 8.2 | 0.0% |
| A_customerA | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 50.0 | 26.5 | 79.9% | 100.0% | 8.0 | 0.0% |
| A_priorTrimmed | idle | 49.7 | 12.9 | 0.0 | 0.0 | 100.0% | 0.0 | 43.2 | 4.0 | 86.9% | 92.3% | 6.0 | 0.0% |

Participant and aggregate surplus in ticks. Supplier columns average each supplier separately where indexed.

| Flow / rule | Signal | Supplier 0 | Supplier 1 | Supplier net | Supplier risk | Supplier 32 | Customer | Customer 32 | Market | Market 16 | Market 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | -537 | -499 | 283 | 801 | -1,190 | 1,927 | 1,406 | 3,767 | 1,488 | 1,126 |
| A_natural | filtered_low | -1,003 | -975 | -405 | 584 | -1,348 | 1,922 | 1,378 | 2,817 | -221 | -770 |
| A_natural | filtered_high | -1,031 | -992 | -421 | 590 | -1,366 | 1,922 | 1,386 | 2,811 | -191 | -734 |
| B_natural | filtered_low | -684 | -654 | 31 | 700 | -1,406 | 1,921 | 1,354 | 3,791 | 188 | -190 |
| B_natural | filtered_high | -701 | -639 | 28 | 698 | -1,410 | 1,922 | 1,352 | 3,791 | 180 | -198 |
| C_natural | filtered_low | -1,093 | -1,073 | -473 | 610 | -1,407 | 1,909 | 1,401 | 3,054 | -41 | -468 |
| C_natural | filtered_high | -1,089 | -1,074 | -473 | 609 | -1,402 | 1,910 | 1,399 | 3,071 | 26 | -393 |
| D_natural | filtered_low | -726 | -676 | 35 | 736 | -1,475 | 1,911 | 1,365 | 3,755 | 234 | -136 |
| D_natural | filtered_high | -725 | -678 | 32 | 733 | -1,487 | 1,912 | 1,371 | 3,762 | 215 | -141 |
| A_minimum | idle | -85 | -46 | 197 | 263 | -347 | 2,098 | 1,160 | 5,095 | 2,457 | 2,205 |
| A_minimum | filtered_low | -649 | -609 | -305 | 324 | -984 | 2,101 | 1,377 | 4,057 | 1,224 | 627 |
| A_minimum | filtered_high | -692 | -632 | -327 | 335 | -1,023 | 2,100 | 1,381 | 4,030 | 1,198 | 598 |
| B_minimum | filtered_low | -277 | -228 | -8 | 244 | -433 | 2,098 | 1,113 | 5,021 | 1,917 | 1,599 |
| B_minimum | filtered_high | -291 | -229 | -13 | 247 | -437 | 2,098 | 1,110 | 5,005 | 1,889 | 1,571 |
| C_minimum | filtered_low | -635 | -592 | -313 | 301 | -873 | 2,098 | 1,340 | 4,398 | 1,510 | 1,068 |
| C_minimum | filtered_high | -662 | -630 | -342 | 304 | -912 | 2,100 | 1,338 | 4,385 | 1,454 | 1,008 |
| D_minimum | filtered_low | -279 | -225 | 4 | 256 | -452 | 2,098 | 1,113 | 5,029 | 1,961 | 1,655 |
| D_minimum | filtered_high | -278 | -231 | 1 | 255 | -449 | 2,100 | 1,110 | 5,026 | 1,949 | 1,642 |
| A_coordinated | idle | 130 | 138 | 247 | 112 | -237 | 1,534 | 853 | 4,094 | 1,858 | 1,658 |
| A_coordinated | filtered_low | -493 | -486 | -315 | 175 | -793 | 1,571 | 964 | 2,950 | 320 | -198 |
| A_coordinated | filtered_high | -535 | -532 | -348 | 185 | -846 | 1,564 | 956 | 2,922 | 270 | -264 |
| B_coordinated | filtered_low | -230 | -237 | -126 | 108 | -301 | 1,557 | 842 | 3,744 | 1,047 | 763 |
| B_coordinated | filtered_high | -240 | -245 | -136 | 107 | -307 | 1,553 | 828 | 3,749 | 1,031 | 749 |
| C_coordinated | filtered_low | -480 | -480 | -338 | 142 | -681 | 1,552 | 925 | 3,328 | 674 | 302 |
| C_coordinated | filtered_high | -506 | -499 | -358 | 145 | -710 | 1,549 | 929 | 3,320 | 666 | 294 |
| D_coordinated | filtered_low | -190 | -194 | -94 | 97 | -278 | 1,546 | 824 | 3,888 | 1,262 | 1,008 |
| D_coordinated | filtered_high | -197 | -211 | -108 | 97 | -279 | 1,545 | 821 | 3,885 | 1,254 | 1,004 |
| A_independent | idle | 94 | 95 | 207 | 113 | -281 | 1,557 | 884 | 4,071 | 1,844 | 1,646 |
| A_independent | filtered_low | -535 | -532 | -363 | 171 | -833 | 1,575 | 967 | 2,912 | 263 | -253 |
| A_independent | filtered_high | -573 | -566 | -386 | 184 | -878 | 1,570 | 970 | 2,866 | 238 | -293 |
| D_independent | filtered_low | -219 | -225 | -128 | 94 | -302 | 1,560 | 844 | 3,863 | 1,271 | 1,020 |
| D_independent | filtered_high | -244 | -244 | -145 | 98 | -321 | 1,556 | 843 | 3,840 | 1,219 | 967 |
| A_customerA | idle | -599 | -522 | 364 | 925 | -1,280 | 1,845 | 1,308 | 3,479 | 1,141 | 704 |
| A_customerA | filtered_low | -1,048 | -1,024 | -389 | 647 | -1,414 | 1,812 | 1,250 | 2,471 | -849 | -1,426 |
| A_customerA | filtered_high | -1,075 | -1,050 | -405 | 657 | -1,442 | 1,814 | 1,257 | 2,461 | -848 | -1,426 |
| A_priorTrimmed | idle | 115 | 111 | 188 | 75 | 39 | 1,474 | 648 | 3,905 | 1,883 | 1,705 |

Market accounting in ticks per episode. Net transfers cancel across seats.

| Flow / rule | Signal | Benefit | Fees | Customer risk | Supplier risk | Signal risk | Market | Market ex signal direct costs |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 8,020 | 528 | 2,123 | 1,602 | 0 | 3,767 | 3,767 |
| A_natural | filtered_low | 8,134 | 1,095 | 2,041 | 1,167 | 1,015 | 2,817 | 4,371 |
| A_natural | filtered_high | 8,124 | 1,081 | 2,036 | 1,180 | 1,016 | 2,811 | 4,355 |
| B_natural | filtered_low | 8,116 | 690 | 2,048 | 1,400 | 187 | 3,791 | 4,117 |
| B_natural | filtered_high | 8,113 | 688 | 2,047 | 1,397 | 191 | 3,791 | 4,118 |
| C_natural | filtered_low | 8,097 | 972 | 2,046 | 1,220 | 805 | 3,054 | 4,285 |
| C_natural | filtered_high | 8,092 | 963 | 2,046 | 1,219 | 793 | 3,071 | 4,281 |
| D_natural | filtered_low | 8,091 | 658 | 2,055 | 1,471 | 152 | 3,755 | 4,019 |
| D_natural | filtered_high | 8,086 | 653 | 2,053 | 1,466 | 152 | 3,762 | 4,023 |
| A_minimum | idle | 8,304 | 596 | 2,088 | 526 | 0 | 5,095 | 5,095 |
| A_minimum | filtered_low | 8,305 | 1,103 | 2,058 | 649 | 438 | 4,057 | 5,002 |
| A_minimum | filtered_high | 8,300 | 1,088 | 2,054 | 671 | 457 | 4,030 | 4,981 |
| B_minimum | filtered_low | 8,307 | 700 | 2,076 | 488 | 23 | 5,021 | 5,147 |
| B_minimum | filtered_high | 8,304 | 704 | 2,074 | 495 | 26 | 5,005 | 5,140 |
| C_minimum | filtered_low | 8,299 | 949 | 2,069 | 602 | 282 | 4,398 | 5,034 |
| C_minimum | filtered_high | 8,296 | 946 | 2,064 | 608 | 293 | 4,385 | 5,031 |
| D_minimum | filtered_low | 8,302 | 669 | 2,079 | 512 | 13 | 5,029 | 5,116 |
| D_minimum | filtered_high | 8,301 | 673 | 2,077 | 510 | 15 | 5,026 | 5,119 |
| A_coordinated | idle | 8,001 | 524 | 3,158 | 224 | 0 | 4,094 | 4,094 |
| A_coordinated | filtered_low | 8,051 | 1,082 | 3,099 | 350 | 569 | 2,950 | 4,065 |
| A_coordinated | filtered_high | 8,041 | 1,074 | 3,088 | 371 | 586 | 2,922 | 4,049 |
| B_coordinated | filtered_low | 8,018 | 746 | 3,112 | 215 | 201 | 3,744 | 4,163 |
| B_coordinated | filtered_high | 8,018 | 745 | 3,109 | 213 | 202 | 3,749 | 4,169 |
| C_coordinated | filtered_low | 8,027 | 912 | 3,118 | 284 | 385 | 3,328 | 4,095 |
| C_coordinated | filtered_high | 8,021 | 910 | 3,113 | 289 | 388 | 3,320 | 4,090 |
| D_coordinated | filtered_low | 8,009 | 667 | 3,130 | 194 | 130 | 3,888 | 4,159 |
| D_coordinated | filtered_high | 8,005 | 668 | 3,128 | 193 | 132 | 3,885 | 4,160 |
| A_independent | idle | 7,989 | 522 | 3,170 | 226 | 0 | 4,071 | 4,071 |
| A_independent | filtered_low | 8,048 | 1,102 | 3,104 | 342 | 587 | 2,912 | 4,066 |
| A_independent | filtered_high | 8,034 | 1,099 | 3,094 | 367 | 608 | 2,866 | 4,041 |
| D_independent | filtered_low | 7,999 | 677 | 3,137 | 188 | 134 | 3,863 | 4,151 |
| D_independent | filtered_high | 7,996 | 678 | 3,135 | 196 | 147 | 3,840 | 4,142 |
| A_customerA | idle | 8,166 | 563 | 2,274 | 1,850 | 0 | 3,479 | 3,479 |
| A_customerA | filtered_low | 8,326 | 1,138 | 2,216 | 1,294 | 1,206 | 2,471 | 4,214 |
| A_customerA | filtered_high | 8,321 | 1,131 | 2,210 | 1,314 | 1,206 | 2,461 | 4,197 |
| A_priorTrimmed | idle | 6,253 | 518 | 1,680 | 151 | 0 | 3,905 | 3,905 |

## Challenge / v2

Joint and component gate counts out of eight. Idle counts are diagnostic.

| Flow / rule | Signal | Net S0 | Net S1 | U S0 | U S1 | Customer | Market | Volume | Signal | Original | Joint |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 5 | 5 | 0 | 1 | 7 | 5 | 8 | 8 | 0 | 0 |
| A_natural | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 4 | 0 | 0 |
| A_natural | filtered_high | 0 | 0 | 0 | 0 | 7 | 0 | 8 | 6 | 0 | 0 |
| B_natural | filtered_low | 0 | 0 | 0 | 0 | 7 | 2 | 8 | 8 | 0 | 0 |
| B_natural | filtered_high | 0 | 0 | 0 | 0 | 7 | 1 | 8 | 8 | 0 | 0 |
| C_natural | filtered_low | 0 | 0 | 0 | 0 | 7 | 0 | 8 | 8 | 0 | 0 |
| C_natural | filtered_high | 0 | 0 | 0 | 0 | 7 | 0 | 8 | 8 | 0 | 0 |
| D_natural | filtered_low | 0 | 0 | 0 | 0 | 7 | 4 | 8 | 8 | 0 | 0 |
| D_natural | filtered_high | 0 | 0 | 0 | 0 | 7 | 4 | 8 | 8 | 0 | 0 |
| A_minimum | idle | 1 | 0 | 0 | 0 | 8 | 6 | 8 | 8 | 0 | 0 |
| A_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 5 | 0 | 0 |
| A_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 7 | 0 | 0 |
| B_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 2 | 8 | 8 | 0 | 0 |
| B_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 1 | 8 | 8 | 0 | 0 |
| C_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| C_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| D_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 4 | 8 | 8 | 0 | 0 |
| D_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 3 | 8 | 8 | 0 | 0 |
| A_coordinated | idle | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 5 | 0 | 0 |
| A_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 7 | 0 | 0 |
| B_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 5 | 8 | 8 | 0 | 0 |
| B_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 4 | 8 | 8 | 0 | 0 |
| C_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| C_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| D_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_independent | idle | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_independent | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 5 | 0 | 0 |
| A_independent | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 7 | 0 | 0 |
| D_independent | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_independent | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_customerA | idle | 8 | 8 | 4 | 5 | 0 | 0 | 8 | 8 | 0 | 0 |
| A_customerA | filtered_low | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 4 | 0 | 0 |
| A_customerA | filtered_high | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 5 | 0 | 0 |
| A_priorTrimmed | idle | 8 | 8 | 2 | 5 | 0 | 0 | 8 | 8 | 0 | 0 |

Informed participation. Direct costs combine its taker fees, corresponding maker fees and its inventory charge.

| Flow / rule | Signal | Lots | Signal / customer volume | Trade share | Turns | Reversals | Net | Risk | Taker fee | Maker fee | Direct cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_natural | filtered_low | 43.3 | 1.04 | 100.0% | 19.5 | 3.5 | 421 | 394 | 344 | 172 | 910 | 27 | -1,094 |
| A_natural | filtered_high | 43.9 | 1.08 | 100.0% | 19.9 | 3.5 | 531 | 403 | 349 | 175 | 927 | 128 | -975 |
| B_natural | filtered_low | 12.0 | 0.34 | 91.0% | 3.9 | 0.8 | 381 | 29 | 95 | 48 | 171 | 352 | -425 |
| B_natural | filtered_high | 12.7 | 0.36 | 92.6% | 4.3 | 0.8 | 403 | 36 | 100 | 50 | 186 | 367 | -388 |
| C_natural | filtered_low | 26.8 | 0.73 | 93.2% | 12.1 | 2.3 | 580 | 227 | 213 | 107 | 547 | 353 | -529 |
| C_natural | filtered_high | 27.2 | 0.75 | 94.3% | 12.2 | 2.4 | 628 | 238 | 217 | 108 | 563 | 390 | -485 |
| D_natural | filtered_low | 6.6 | 0.19 | 66.0% | 1.9 | 0.3 | 365 | 9 | 52 | 26 | 88 | 355 | -234 |
| D_natural | filtered_high | 7.2 | 0.21 | 69.1% | 2.2 | 0.4 | 382 | 11 | 57 | 28 | 96 | 371 | -239 |
| A_minimum | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_minimum | filtered_low | 40.2 | 0.85 | 100.0% | 18.4 | 3.6 | 362 | 298 | 320 | 160 | 778 | 64 | -725 |
| A_minimum | filtered_high | 40.8 | 0.88 | 100.0% | 18.9 | 3.6 | 475 | 311 | 326 | 163 | 800 | 164 | -625 |
| B_minimum | filtered_low | 11.2 | 0.27 | 90.0% | 4.0 | 0.9 | 307 | 29 | 88 | 44 | 161 | 278 | -305 |
| B_minimum | filtered_high | 12.3 | 0.29 | 91.6% | 4.5 | 1.0 | 339 | 37 | 96 | 48 | 182 | 301 | -281 |
| C_minimum | filtered_low | 22.9 | 0.52 | 89.5% | 10.4 | 2.1 | 457 | 168 | 182 | 91 | 441 | 290 | -328 |
| C_minimum | filtered_high | 23.6 | 0.54 | 92.2% | 10.8 | 2.2 | 494 | 172 | 188 | 94 | 454 | 323 | -276 |
| D_minimum | filtered_low | 5.9 | 0.14 | 61.1% | 1.9 | 0.4 | 281 | 9 | 46 | 23 | 79 | 272 | -164 |
| D_minimum | filtered_high | 6.5 | 0.16 | 63.9% | 2.1 | 0.4 | 303 | 11 | 51 | 25 | 87 | 292 | -166 |
| A_coordinated | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_coordinated | filtered_low | 39.8 | 0.85 | 100.0% | 18.4 | 3.6 | 336 | 281 | 317 | 159 | 757 | 54 | -692 |
| A_coordinated | filtered_high | 40.6 | 0.87 | 100.0% | 18.9 | 3.7 | 467 | 296 | 324 | 162 | 782 | 171 | -611 |
| B_coordinated | filtered_low | 11.6 | 0.27 | 88.9% | 4.1 | 0.9 | 276 | 37 | 90 | 45 | 173 | 239 | -289 |
| B_coordinated | filtered_high | 12.4 | 0.29 | 90.4% | 4.5 | 1.0 | 331 | 41 | 97 | 49 | 187 | 290 | -264 |
| C_coordinated | filtered_low | 21.9 | 0.50 | 89.1% | 10.1 | 2.1 | 421 | 152 | 174 | 87 | 413 | 268 | -276 |
| C_coordinated | filtered_high | 23.6 | 0.54 | 92.0% | 10.8 | 2.3 | 472 | 160 | 188 | 94 | 442 | 311 | -264 |
| D_coordinated | filtered_low | 5.6 | 0.13 | 57.2% | 1.8 | 0.4 | 265 | 13 | 43 | 22 | 78 | 252 | -132 |
| D_coordinated | filtered_high | 6.2 | 0.15 | 62.1% | 2.1 | 0.4 | 283 | 13 | 48 | 24 | 85 | 270 | -138 |
| A_independent | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_independent | filtered_low | 39.8 | 0.85 | 100.0% | 18.3 | 3.6 | 342 | 283 | 317 | 159 | 759 | 59 | -713 |
| A_independent | filtered_high | 40.7 | 0.87 | 100.0% | 18.9 | 3.7 | 465 | 295 | 325 | 163 | 783 | 170 | -609 |
| D_independent | filtered_low | 5.6 | 0.13 | 57.0% | 1.8 | 0.3 | 263 | 11 | 43 | 22 | 76 | 252 | -136 |
| D_independent | filtered_high | 6.1 | 0.15 | 61.5% | 2.0 | 0.4 | 277 | 13 | 47 | 24 | 84 | 264 | -135 |
| A_customerA | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_customerA | filtered_low | 49.4 | 0.99 | 100.0% | 22.9 | 3.3 | 802 | 746 | 393 | 197 | 1,336 | 56 | -1,756 |
| A_customerA | filtered_high | 49.0 | 0.99 | 100.0% | 22.9 | 3.2 | 915 | 764 | 391 | 195 | 1,350 | 151 | -1,681 |
| A_priorTrimmed | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Demand and arrivals. Quantities per market. Release steps start at zero. Fill steps start at one. Pair shares are calculated over corresponding requested buy/sell lots.

| Flow / rule | Signal | Gross | Trimmed | Net | Release step | Paired release | Paired gap | Customer lots | Executed net | Completion | Served | Fill step | Late share |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 34.0 | 16.2 | 54.4% | 85.8% | 356.4 | 47.0% |
| A_natural | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 41.6 | 20.7 | 66.6% | 89.1% | 363.5 | 46.3% |
| A_natural | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 40.8 | 19.9 | 65.3% | 89.1% | 365.3 | 46.7% |
| B_natural | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 35.2 | 17.2 | 56.4% | 86.5% | 359.6 | 47.9% |
| B_natural | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 35.3 | 17.0 | 56.5% | 86.8% | 361.5 | 48.2% |
| C_natural | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 36.6 | 17.2 | 58.6% | 88.0% | 354.0 | 43.4% |
| C_natural | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 36.3 | 17.0 | 58.1% | 88.1% | 354.1 | 43.8% |
| D_natural | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 34.4 | 16.5 | 55.0% | 86.4% | 357.9 | 47.5% |
| D_natural | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 34.3 | 16.3 | 54.9% | 86.3% | 357.7 | 47.4% |
| A_minimum | idle | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 41.4 | 12.3 | 66.1% | 87.9% | 358.8 | 47.3% |
| A_minimum | filtered_low | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 47.2 | 11.8 | 75.5% | 89.8% | 364.6 | 46.0% |
| A_minimum | filtered_high | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 46.5 | 11.5 | 74.4% | 89.7% | 367.8 | 46.9% |
| B_minimum | filtered_low | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 41.9 | 12.1 | 66.9% | 88.1% | 360.9 | 47.8% |
| B_minimum | filtered_high | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 41.9 | 11.9 | 67.0% | 88.0% | 362.2 | 47.7% |
| C_minimum | filtered_low | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 43.7 | 11.8 | 69.8% | 89.1% | 357.7 | 44.2% |
| C_minimum | filtered_high | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 43.7 | 11.6 | 69.8% | 89.2% | 359.1 | 45.1% |
| D_minimum | filtered_low | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 41.4 | 12.2 | 66.2% | 88.0% | 359.0 | 47.0% |
| D_minimum | filtered_high | 62.6 | 0.0 | 12.9 | 0.0 | 100.0% | 0.0 | 41.4 | 12.1 | 66.1% | 88.1% | 359.8 | 47.3% |
| A_coordinated | idle | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 41.7 | 11.8 | 66.7% | 87.5% | 388.6 | 50.4% |
| A_coordinated | filtered_low | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 47.1 | 11.5 | 75.2% | 89.8% | 389.7 | 48.9% |
| A_coordinated | filtered_high | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 46.5 | 11.4 | 74.3% | 89.5% | 392.3 | 49.9% |
| B_coordinated | filtered_low | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 42.2 | 11.8 | 67.3% | 87.6% | 389.7 | 50.8% |
| B_coordinated | filtered_high | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 42.2 | 11.5 | 67.4% | 87.6% | 390.3 | 51.0% |
| C_coordinated | filtered_low | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 43.9 | 11.3 | 70.2% | 89.1% | 386.6 | 47.5% |
| C_coordinated | filtered_high | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 44.0 | 11.3 | 70.3% | 89.1% | 387.6 | 48.2% |
| D_coordinated | filtered_low | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 41.7 | 11.7 | 66.6% | 87.6% | 388.5 | 50.1% |
| D_coordinated | filtered_high | 62.6 | 0.0 | 12.9 | 250.9 | 100.0% | 0.0 | 41.8 | 11.7 | 66.7% | 87.6% | 388.5 | 49.9% |
| A_independent | idle | 62.6 | 0.0 | 12.9 | 252.2 | 0.2% | 167.6 | 41.7 | 11.7 | 66.6% | 87.3% | 390.0 | 50.7% |
| A_independent | filtered_low | 62.6 | 0.0 | 12.9 | 252.2 | 0.2% | 167.6 | 47.1 | 11.5 | 75.2% | 89.6% | 390.7 | 49.0% |
| A_independent | filtered_high | 62.6 | 0.0 | 12.9 | 252.2 | 0.2% | 167.6 | 47.0 | 11.3 | 75.1% | 89.5% | 393.7 | 50.6% |
| D_independent | filtered_low | 62.6 | 0.0 | 12.9 | 252.2 | 0.2% | 167.6 | 41.8 | 11.3 | 66.7% | 87.3% | 390.1 | 50.6% |
| D_independent | filtered_high | 62.6 | 0.0 | 12.9 | 252.2 | 0.2% | 167.6 | 41.8 | 11.4 | 66.8% | 87.4% | 390.5 | 50.6% |
| A_customerA | idle | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 41.4 | 20.6 | 66.2% | 87.7% | 216.0 | 15.9% |
| A_customerA | filtered_low | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 49.7 | 27.5 | 79.5% | 89.7% | 241.1 | 18.6% |
| A_customerA | filtered_high | 62.6 | 0.0 | 35.1 | 0.0 | 100.0% | 0.0 | 49.5 | 27.3 | 79.2% | 89.9% | 242.2 | 18.5% |
| A_priorTrimmed | idle | 49.7 | 12.9 | 0.0 | 0.0 | 100.0% | 0.0 | 39.5 | 5.8 | 79.6% | 82.5% | 206.8 | 14.3% |

Participant and aggregate surplus in ticks. Supplier columns average each supplier separately where indexed.

| Flow / rule | Signal | Supplier 0 | Supplier 1 | Supplier net | Supplier risk | Supplier 32 | Customer | Customer 32 | Market | Market 16 | Market 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | -101 | -78 | 33 | 123 | -519 | 91 | -339 | 50 | -1,590 | -1,879 |
| A_natural | filtered_low | -559 | -537 | -343 | 205 | -879 | 75 | -445 | -880 | -3,438 | -3,955 |
| A_natural | filtered_high | -598 | -574 | -371 | 215 | -930 | 56 | -452 | -904 | -3,443 | -3,956 |
| B_natural | filtered_low | -346 | -313 | -198 | 131 | -616 | 84 | -410 | -96 | -2,322 | -2,673 |
| B_natural | filtered_high | -357 | -315 | -199 | 137 | -639 | 79 | -403 | -108 | -2,318 | -2,666 |
| C_natural | filtered_low | -522 | -502 | -336 | 177 | -843 | 48 | -392 | -551 | -2,787 | -3,185 |
| C_natural | filtered_high | -565 | -532 | -366 | 183 | -889 | 49 | -385 | -582 | -2,822 | -3,216 |
| D_natural | filtered_low | -313 | -274 | -169 | 124 | -595 | 83 | -392 | -22 | -2,070 | -2,392 |
| D_natural | filtered_high | -321 | -281 | -175 | 126 | -604 | 80 | -399 | -30 | -2,119 | -2,434 |
| A_minimum | idle | -236 | -214 | -113 | 112 | -460 | 207 | -492 | 63 | -1,857 | -2,140 |
| A_minimum | filtered_low | -581 | -560 | -366 | 205 | -884 | 122 | -537 | -771 | -3,290 | -3,826 |
| A_minimum | filtered_high | -616 | -596 | -391 | 215 | -933 | 105 | -545 | -785 | -3,295 | -3,844 |
| B_minimum | filtered_low | -434 | -404 | -293 | 126 | -615 | 192 | -502 | -85 | -2,405 | -2,781 |
| B_minimum | filtered_high | -450 | -417 | -303 | 131 | -634 | 187 | -504 | -102 | -2,417 | -2,800 |
| C_minimum | filtered_low | -533 | -518 | -355 | 171 | -794 | 126 | -499 | -448 | -2,742 | -3,154 |
| C_minimum | filtered_high | -559 | -536 | -373 | 174 | -812 | 125 | -490 | -460 | -2,711 | -3,118 |
| D_minimum | filtered_low | -400 | -381 | -274 | 117 | -571 | 200 | -497 | -12 | -2,207 | -2,538 |
| D_minimum | filtered_high | -411 | -386 | -279 | 120 | -576 | 195 | -503 | -21 | -2,235 | -2,567 |
| A_coordinated | idle | -177 | -163 | -106 | 64 | -411 | 233 | -432 | 239 | -1,602 | -1,893 |
| A_coordinated | filtered_low | -494 | -488 | -331 | 160 | -783 | 132 | -515 | -598 | -3,011 | -3,537 |
| A_coordinated | filtered_high | -549 | -542 | -372 | 173 | -863 | 117 | -524 | -628 | -3,098 | -3,638 |
| B_coordinated | filtered_low | -374 | -356 | -280 | 85 | -552 | 223 | -440 | 62 | -2,118 | -2,486 |
| B_coordinated | filtered_high | -398 | -381 | -301 | 88 | -576 | 217 | -445 | 48 | -2,143 | -2,521 |
| C_coordinated | filtered_low | -452 | -446 | -329 | 120 | -700 | 154 | -456 | -245 | -2,409 | -2,808 |
| C_coordinated | filtered_high | -478 | -469 | -348 | 125 | -728 | 145 | -465 | -274 | -2,464 | -2,874 |
| D_coordinated | filtered_low | -338 | -318 | -256 | 72 | -510 | 225 | -439 | 155 | -1,916 | -2,241 |
| D_coordinated | filtered_high | -343 | -327 | -264 | 72 | -513 | 222 | -444 | 150 | -1,937 | -2,265 |
| A_independent | idle | -181 | -167 | -110 | 64 | -406 | 238 | -427 | 244 | -1,580 | -1,871 |
| A_independent | filtered_low | -495 | -488 | -332 | 160 | -783 | 132 | -520 | -596 | -3,055 | -3,570 |
| A_independent | filtered_high | -546 | -543 | -373 | 172 | -868 | 121 | -526 | -619 | -3,099 | -3,651 |
| D_independent | filtered_low | -329 | -316 | -252 | 71 | -489 | 225 | -435 | 165 | -1,871 | -2,194 |
| D_independent | filtered_high | -343 | -325 | -263 | 72 | -504 | 227 | -439 | 158 | -1,906 | -2,234 |
| A_customerA | idle | 30 | 72 | 457 | 407 | -787 | -656 | -963 | -1,520 | -3,568 | -3,960 |
| A_customerA | filtered_low | -625 | -592 | -260 | 348 | -928 | -679 | -1,239 | -2,845 | -6,099 | -6,687 |
| A_customerA | filtered_high | -657 | -629 | -291 | 352 | -962 | -687 | -1,235 | -2,838 | -6,080 | -6,672 |
| A_priorTrimmed | idle | -9 | 12 | 171 | 170 | -166 | -467 | -1,166 | -1,158 | -3,032 | -3,227 |

Market accounting in ticks per episode. Net transfers cancel across seats.

| Flow / rule | Signal | Benefit | Fees | Customer risk | Supplier risk | Signal risk | Market | Market ex signal direct costs |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 1,110 | 407 | 407 | 246 | 0 | 50 | 50 |
| A_natural | filtered_low | 1,358 | 1,015 | 420 | 410 | 394 | -880 | 31 |
| A_natural | filtered_high | 1,335 | 1,012 | 394 | 430 | 403 | -904 | 23 |
| B_natural | filtered_low | 1,154 | 564 | 394 | 263 | 29 | -96 | 75 |
| B_natural | filtered_high | 1,158 | 572 | 385 | 274 | 36 | -108 | 78 |
| C_natural | filtered_low | 1,202 | 758 | 415 | 353 | 227 | -551 | -4 |
| C_natural | filtered_high | 1,188 | 759 | 408 | 365 | 238 | -582 | -19 |
| D_natural | filtered_low | 1,128 | 491 | 402 | 248 | 9 | -22 | 66 |
| D_natural | filtered_high | 1,125 | 496 | 396 | 252 | 11 | -30 | 66 |
| A_minimum | idle | 1,330 | 496 | 547 | 224 | 0 | 63 | 63 |
| A_minimum | filtered_low | 1,511 | 1,046 | 529 | 409 | 298 | -771 | 7 |
| A_minimum | filtered_high | 1,497 | 1,046 | 495 | 430 | 311 | -785 | 14 |
| B_minimum | filtered_low | 1,349 | 633 | 520 | 251 | 29 | -85 | 76 |
| B_minimum | filtered_high | 1,351 | 646 | 508 | 262 | 37 | -102 | 80 |
| C_minimum | filtered_low | 1,403 | 797 | 545 | 342 | 168 | -448 | -7 |
| C_minimum | filtered_high | 1,401 | 806 | 536 | 348 | 172 | -460 | -6 |
| D_minimum | filtered_low | 1,333 | 566 | 537 | 233 | 9 | -12 | 66 |
| D_minimum | filtered_high | 1,332 | 573 | 530 | 239 | 11 | -21 | 66 |
| A_coordinated | idle | 1,348 | 500 | 481 | 127 | 0 | 239 | 239 |
| A_coordinated | filtered_low | 1,508 | 1,040 | 465 | 321 | 281 | -598 | 159 |
| A_coordinated | filtered_high | 1,495 | 1,043 | 439 | 346 | 296 | -628 | 154 |
| B_coordinated | filtered_low | 1,367 | 641 | 457 | 170 | 37 | 62 | 235 |
| B_coordinated | filtered_high | 1,367 | 650 | 452 | 176 | 41 | 48 | 235 |
| C_coordinated | filtered_low | 1,413 | 787 | 478 | 241 | 152 | -245 | 168 |
| C_coordinated | filtered_high | 1,418 | 808 | 473 | 250 | 160 | -274 | 169 |
| D_coordinated | filtered_low | 1,347 | 565 | 471 | 144 | 13 | 155 | 233 |
| D_coordinated | filtered_high | 1,348 | 572 | 469 | 144 | 13 | 150 | 235 |
| A_independent | idle | 1,345 | 500 | 474 | 128 | 0 | 244 | 244 |
| A_independent | filtered_low | 1,508 | 1,040 | 461 | 320 | 283 | -596 | 163 |
| A_independent | filtered_high | 1,509 | 1,050 | 438 | 345 | 295 | -619 | 164 |
| D_independent | filtered_low | 1,347 | 566 | 465 | 142 | 11 | 165 | 241 |
| D_independent | filtered_high | 1,349 | 573 | 463 | 143 | 13 | 158 | 241 |
| A_customerA | idle | 1,322 | 496 | 1,534 | 813 | 0 | -1,520 | -1,520 |
| A_customerA | filtered_low | 1,567 | 1,186 | 1,784 | 696 | 746 | -2,845 | -1,508 |
| A_customerA | filtered_high | 1,564 | 1,179 | 1,755 | 704 | 764 | -2,838 | -1,489 |
| A_priorTrimmed | idle | 1,242 | 472 | 1,589 | 339 | 0 | -1,158 | -1,158 |

## Development / legacy

Joint and component gate counts out of eight. Idle counts are diagnostic.

| Flow / rule | Signal | Net S0 | Net S1 | U S0 | U S1 | Customer | Market | Volume | Signal | Original | Joint |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 8 | 8 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_natural | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| A_natural | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| B_natural | filtered_low | 6 | 6 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| B_natural | filtered_high | 6 | 6 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_natural | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_natural | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_natural | filtered_low | 5 | 6 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_natural | filtered_high | 6 | 6 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_minimum | idle | 8 | 8 | 4 | 2 | 8 | 8 | 8 | 8 | 2 | 2 |
| A_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| A_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| B_minimum | filtered_low | 5 | 3 | 0 | 1 | 8 | 8 | 8 | 8 | 0 | 0 |
| B_minimum | filtered_high | 4 | 2 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_minimum | filtered_low | 4 | 3 | 0 | 1 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_minimum | filtered_high | 5 | 3 | 0 | 1 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_coordinated | idle | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |
| A_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| A_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| B_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| B_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| C_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_independent | idle | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |
| A_independent | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| A_independent | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| D_independent | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| D_independent | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_customerA | idle | 8 | 8 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_customerA | filtered_low | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| A_customerA | filtered_high | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| A_priorTrimmed | idle | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |

Informed participation. Direct costs combine its taker fees, corresponding maker fees and its inventory charge.

| Flow / rule | Signal | Lots | Signal / customer volume | Trade share | Turns | Reversals | Net | Risk | Taker fee | Maker fee | Direct cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_natural | filtered_low | 45.4 | 1.01 | 100.0% | 22.7 | 3.4 | 1,150 | 981 | 363 | 182 | 1,526 | 169 | -1,469 |
| A_natural | filtered_high | 45.5 | 1.02 | 100.0% | 22.6 | 3.3 | 1,186 | 989 | 364 | 182 | 1,535 | 197 | -1,424 |
| B_natural | filtered_low | 11.3 | 0.25 | 93.9% | 4.9 | 0.8 | 542 | 179 | 91 | 45 | 315 | 363 | -754 |
| B_natural | filtered_high | 11.0 | 0.24 | 93.8% | 4.7 | 0.8 | 573 | 181 | 88 | 44 | 313 | 392 | -739 |
| C_natural | filtered_low | 35.0 | 0.79 | 98.4% | 17.6 | 2.8 | 1,411 | 787 | 280 | 140 | 1,207 | 624 | -1,103 |
| C_natural | filtered_high | 34.7 | 0.78 | 98.0% | 17.2 | 2.6 | 1,440 | 783 | 278 | 139 | 1,199 | 657 | -1,057 |
| D_natural | filtered_low | 8.4 | 0.19 | 83.0% | 3.7 | 0.7 | 635 | 155 | 68 | 34 | 257 | 480 | -598 |
| D_natural | filtered_high | 8.3 | 0.19 | 83.4% | 3.5 | 0.6 | 613 | 148 | 67 | 33 | 248 | 465 | -575 |
| A_minimum | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_minimum | filtered_low | 43.5 | 0.91 | 100.0% | 20.9 | 3.5 | 611 | 455 | 348 | 174 | 978 | 156 | -839 |
| A_minimum | filtered_high | 43.2 | 0.91 | 100.0% | 20.8 | 3.4 | 644 | 468 | 346 | 173 | 987 | 177 | -810 |
| B_minimum | filtered_low | 8.6 | 0.18 | 92.2% | 3.7 | 0.8 | 319 | 21 | 69 | 34 | 124 | 298 | -313 |
| B_minimum | filtered_high | 8.4 | 0.18 | 92.2% | 3.5 | 0.8 | 333 | 22 | 67 | 34 | 123 | 311 | -311 |
| C_minimum | filtered_low | 30.5 | 0.64 | 98.6% | 14.6 | 2.7 | 792 | 297 | 244 | 122 | 663 | 495 | -519 |
| C_minimum | filtered_high | 30.6 | 0.64 | 98.0% | 14.5 | 2.6 | 835 | 312 | 245 | 122 | 679 | 523 | -513 |
| D_minimum | filtered_low | 6.1 | 0.13 | 79.3% | 2.5 | 0.6 | 339 | 13 | 49 | 24 | 87 | 325 | -220 |
| D_minimum | filtered_high | 6.0 | 0.12 | 80.1% | 2.4 | 0.5 | 336 | 12 | 47 | 24 | 83 | 324 | -215 |
| A_coordinated | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_coordinated | filtered_low | 47.6 | 1.11 | 100.0% | 23.0 | 3.8 | 775 | 610 | 381 | 190 | 1,181 | 165 | -1,013 |
| A_coordinated | filtered_high | 47.0 | 1.10 | 100.0% | 22.7 | 3.6 | 824 | 624 | 376 | 188 | 1,188 | 200 | -985 |
| B_coordinated | filtered_low | 20.3 | 0.48 | 97.9% | 8.0 | 1.6 | 718 | 256 | 162 | 81 | 499 | 462 | -841 |
| B_coordinated | filtered_high | 20.0 | 0.47 | 96.9% | 7.9 | 1.5 | 761 | 254 | 160 | 80 | 494 | 507 | -807 |
| C_coordinated | filtered_low | 34.0 | 0.80 | 98.8% | 16.2 | 2.7 | 942 | 412 | 272 | 136 | 820 | 529 | -678 |
| C_coordinated | filtered_high | 33.8 | 0.80 | 98.8% | 16.0 | 2.6 | 994 | 424 | 270 | 135 | 830 | 570 | -637 |
| D_coordinated | filtered_low | 13.6 | 0.32 | 88.1% | 5.2 | 1.0 | 696 | 170 | 109 | 54 | 333 | 526 | -576 |
| D_coordinated | filtered_high | 13.4 | 0.32 | 87.5% | 5.2 | 1.0 | 722 | 171 | 107 | 54 | 331 | 552 | -567 |
| A_independent | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_independent | filtered_low | 48.5 | 1.14 | 100.0% | 23.5 | 3.9 | 750 | 600 | 388 | 194 | 1,182 | 150 | -1,014 |
| A_independent | filtered_high | 47.8 | 1.13 | 100.0% | 23.3 | 3.9 | 809 | 612 | 382 | 191 | 1,185 | 197 | -962 |
| D_independent | filtered_low | 14.4 | 0.34 | 90.2% | 5.7 | 1.2 | 690 | 172 | 115 | 58 | 344 | 518 | -569 |
| D_independent | filtered_high | 14.6 | 0.35 | 89.3% | 5.8 | 1.2 | 695 | 170 | 117 | 58 | 346 | 525 | -566 |
| A_customerA | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_customerA | filtered_low | 46.7 | 0.96 | 100.0% | 23.4 | 3.3 | 1,327 | 1,159 | 374 | 187 | 1,720 | 168 | -1,725 |
| A_customerA | filtered_high | 46.2 | 0.96 | 100.0% | 23.3 | 3.2 | 1,349 | 1,164 | 369 | 185 | 1,718 | 185 | -1,673 |
| A_priorTrimmed | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Demand and arrivals. Quantities per market. Release steps start at zero. Fill steps start at one. Pair shares are calculated over corresponding requested buy/sell lots.

| Flow / rule | Signal | Gross | Trimmed | Net | Release step | Paired release | Paired gap | Customer lots | Executed net | Completion | Served | Fill step | Late share |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 42.9 | 21.0 | 71.7% | 99.4% | 9.1 | 0.0% |
| A_natural | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 45.0 | 23.2 | 75.2% | 99.4% | 9.9 | 0.0% |
| A_natural | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 44.8 | 23.1 | 74.9% | 99.4% | 9.7 | 0.0% |
| B_natural | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 44.8 | 22.9 | 74.9% | 99.5% | 9.9 | 0.0% |
| B_natural | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 44.8 | 22.9 | 74.8% | 99.5% | 9.5 | 0.0% |
| C_natural | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 44.5 | 22.6 | 74.3% | 99.4% | 9.6 | 0.0% |
| C_natural | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 44.3 | 22.5 | 74.1% | 99.4% | 9.4 | 0.0% |
| D_natural | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 44.4 | 22.5 | 74.2% | 99.4% | 9.6 | 0.0% |
| D_natural | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 44.3 | 22.4 | 74.1% | 99.4% | 9.6 | 0.0% |
| A_minimum | idle | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.8 | 11.4 | 79.9% | 100.0% | 7.8 | 0.0% |
| A_minimum | filtered_low | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.9 | 11.7 | 80.0% | 100.0% | 7.2 | 0.0% |
| A_minimum | filtered_high | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.7 | 11.6 | 79.6% | 100.0% | 6.8 | 0.0% |
| B_minimum | filtered_low | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.9 | 11.5 | 80.0% | 100.0% | 7.5 | 0.0% |
| B_minimum | filtered_high | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.8 | 11.4 | 79.9% | 100.0% | 7.4 | 0.0% |
| C_minimum | filtered_low | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.8 | 11.5 | 79.9% | 100.0% | 7.6 | 0.0% |
| C_minimum | filtered_high | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.7 | 11.4 | 79.6% | 100.0% | 7.3 | 0.0% |
| D_minimum | filtered_low | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.8 | 11.4 | 79.9% | 100.0% | 7.8 | 0.0% |
| D_minimum | filtered_high | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 47.8 | 11.4 | 79.8% | 100.0% | 7.7 | 0.0% |
| A_coordinated | idle | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 41.8 | 9.3 | 69.8% | 100.0% | 116.0 | 0.2% |
| A_coordinated | filtered_low | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 42.8 | 10.3 | 71.5% | 100.0% | 118.1 | 0.2% |
| A_coordinated | filtered_high | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 42.6 | 10.2 | 71.1% | 100.0% | 117.6 | 0.3% |
| B_coordinated | filtered_low | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 42.2 | 9.8 | 70.5% | 100.0% | 116.4 | 0.2% |
| B_coordinated | filtered_high | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 42.1 | 9.7 | 70.4% | 100.0% | 116.6 | 0.3% |
| C_coordinated | filtered_low | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 42.2 | 9.7 | 70.6% | 100.0% | 116.9 | 0.3% |
| C_coordinated | filtered_high | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 42.1 | 9.6 | 70.3% | 100.0% | 116.5 | 0.3% |
| D_coordinated | filtered_low | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 41.9 | 9.4 | 70.0% | 100.0% | 116.1 | 0.2% |
| D_coordinated | filtered_high | 59.9 | 0.0 | 12.6 | 132.1 | 100.0% | 0.0 | 41.9 | 9.5 | 70.0% | 100.0% | 116.1 | 0.2% |
| A_independent | idle | 59.9 | 0.0 | 12.6 | 132.5 | 0.4% | 83.8 | 41.6 | 9.2 | 69.5% | 99.9% | 116.5 | 0.3% |
| A_independent | filtered_low | 59.9 | 0.0 | 12.6 | 132.5 | 0.4% | 83.8 | 42.7 | 10.3 | 71.3% | 100.0% | 118.7 | 0.3% |
| A_independent | filtered_high | 59.9 | 0.0 | 12.6 | 132.5 | 0.4% | 83.8 | 42.5 | 10.2 | 70.9% | 100.0% | 118.2 | 0.3% |
| D_independent | filtered_low | 59.9 | 0.0 | 12.6 | 132.5 | 0.4% | 83.8 | 41.8 | 9.5 | 69.9% | 99.9% | 116.6 | 0.3% |
| D_independent | filtered_high | 59.9 | 0.0 | 12.6 | 132.5 | 0.4% | 83.8 | 41.7 | 9.4 | 69.7% | 99.9% | 116.3 | 0.3% |
| A_customerA | idle | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 45.4 | 22.4 | 75.8% | 99.8% | 6.2 | 0.0% |
| A_customerA | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 48.4 | 25.5 | 80.9% | 99.9% | 8.0 | 0.0% |
| A_customerA | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 48.4 | 25.5 | 80.8% | 100.0% | 8.0 | 0.0% |
| A_priorTrimmed | idle | 47.3 | 12.6 | 0.0 | 0.0 | 100.0% | 0.0 | 40.9 | 3.8 | 86.5% | 92.5% | 5.7 | 0.0% |

Participant and aggregate surplus in ticks. Supplier columns average each supplier separately where indexed.

| Flow / rule | Signal | Supplier 0 | Supplier 1 | Supplier net | Supplier risk | Supplier 32 | Customer | Customer 32 | Market | Market 16 | Market 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | -406 | -457 | 338 | 769 | -1,121 | 1,958 | 1,463 | 3,922 | 1,706 | 1,333 |
| A_natural | filtered_low | -971 | -989 | -416 | 564 | -1,320 | 1,962 | 1,427 | 3,006 | -106 | -617 |
| A_natural | filtered_high | -994 | -1,006 | -433 | 567 | -1,347 | 1,961 | 1,434 | 2,990 | -83 | -610 |
| B_natural | filtered_low | -565 | -613 | 85 | 674 | -1,347 | 1,962 | 1,429 | 3,981 | 420 | 45 |
| B_natural | filtered_high | -589 | -611 | 74 | 674 | -1,354 | 1,961 | 1,428 | 3,983 | 418 | 45 |
| C_natural | filtered_low | -1,046 | -1,051 | -468 | 580 | -1,385 | 1,939 | 1,442 | 3,266 | 75 | -345 |
| C_natural | filtered_high | -1,055 | -1,081 | -485 | 583 | -1,400 | 1,940 | 1,438 | 3,264 | 85 | -339 |
| D_natural | filtered_low | -598 | -647 | 72 | 695 | -1,445 | 1,941 | 1,422 | 3,978 | 346 | -12 |
| D_natural | filtered_high | -575 | -653 | 79 | 693 | -1,424 | 1,943 | 1,433 | 3,986 | 439 | 80 |
| A_minimum | idle | -31 | -43 | 222 | 259 | -363 | 2,168 | 1,261 | 5,229 | 2,602 | 2,359 |
| A_minimum | filtered_low | -654 | -653 | -333 | 321 | -997 | 2,168 | 1,443 | 4,151 | 1,260 | 698 |
| A_minimum | filtered_high | -677 | -664 | -345 | 326 | -1,012 | 2,167 | 1,457 | 4,134 | 1,306 | 730 |
| B_minimum | filtered_low | -219 | -232 | 14 | 240 | -432 | 2,169 | 1,209 | 5,152 | 2,086 | 1,783 |
| B_minimum | filtered_high | -225 | -239 | 9 | 241 | -426 | 2,168 | 1,208 | 5,150 | 2,100 | 1,795 |
| C_minimum | filtered_low | -646 | -645 | -350 | 295 | -904 | 2,169 | 1,417 | 4,507 | 1,580 | 1,143 |
| C_minimum | filtered_high | -668 | -671 | -369 | 300 | -932 | 2,166 | 1,417 | 4,482 | 1,524 | 1,089 |
| D_minimum | filtered_low | -218 | -242 | 18 | 248 | -454 | 2,168 | 1,210 | 5,168 | 2,128 | 1,835 |
| D_minimum | filtered_high | -207 | -245 | 20 | 246 | -442 | 2,168 | 1,208 | 5,174 | 2,148 | 1,860 |
| A_coordinated | idle | 150 | 151 | 259 | 109 | -283 | 1,585 | 913 | 4,179 | 1,863 | 1,671 |
| A_coordinated | filtered_low | -602 | -604 | -408 | 195 | -916 | 1,618 | 1,005 | 2,919 | 134 | -387 |
| A_coordinated | filtered_high | -616 | -625 | -420 | 200 | -936 | 1,612 | 1,005 | 2,903 | 132 | -396 |
| B_coordinated | filtered_low | -322 | -352 | -221 | 116 | -411 | 1,608 | 891 | 3,723 | 813 | 521 |
| B_coordinated | filtered_high | -360 | -366 | -244 | 119 | -448 | 1,611 | 890 | 3,723 | 774 | 478 |
| C_coordinated | filtered_low | -572 | -575 | -419 | 154 | -792 | 1,612 | 986 | 3,325 | 545 | 154 |
| C_coordinated | filtered_high | -586 | -595 | -434 | 157 | -813 | 1,603 | 983 | 3,310 | 526 | 143 |
| D_coordinated | filtered_low | -259 | -298 | -177 | 101 | -365 | 1,604 | 882 | 3,892 | 1,113 | 855 |
| D_coordinated | filtered_high | -277 | -313 | -190 | 106 | -382 | 1,604 | 882 | 3,886 | 1,088 | 831 |
| A_independent | idle | 101 | 119 | 220 | 110 | -315 | 1,616 | 954 | 4,177 | 1,898 | 1,707 |
| A_independent | filtered_low | -622 | -614 | -427 | 191 | -930 | 1,642 | 1,038 | 2,931 | 178 | -333 |
| A_independent | filtered_high | -633 | -641 | -444 | 193 | -957 | 1,635 | 1,034 | 2,925 | 187 | -345 |
| D_independent | filtered_low | -297 | -312 | -205 | 99 | -389 | 1,628 | 922 | 3,893 | 1,165 | 912 |
| D_independent | filtered_high | -297 | -326 | -211 | 101 | -392 | 1,629 | 923 | 3,889 | 1,165 | 911 |
| A_customerA | idle | -448 | -495 | 400 | 871 | -1,192 | 1,886 | 1,364 | 3,665 | 1,386 | 950 |
| A_customerA | filtered_low | -1,013 | -1,027 | -397 | 623 | -1,399 | 1,853 | 1,317 | 2,658 | -752 | -1,300 |
| A_customerA | filtered_high | -1,014 | -1,038 | -403 | 623 | -1,403 | 1,854 | 1,319 | 2,664 | -704 | -1,254 |
| A_priorTrimmed | idle | 122 | 143 | 197 | 65 | 55 | 1,468 | 689 | 3,856 | 1,959 | 1,797 |

Market accounting in ticks per episode. Net transfers cancel across seats.

| Flow / rule | Signal | Benefit | Fees | Customer risk | Supplier risk | Signal risk | Market | Market ex signal direct costs |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 8,031 | 515 | 2,055 | 1,538 | 0 | 3,922 | 3,922 |
| A_natural | filtered_low | 8,135 | 1,086 | 1,935 | 1,127 | 981 | 3,006 | 4,532 |
| A_natural | filtered_high | 8,126 | 1,085 | 1,928 | 1,134 | 989 | 2,990 | 4,525 |
| B_natural | filtered_low | 8,127 | 675 | 1,945 | 1,348 | 179 | 3,981 | 4,296 |
| B_natural | filtered_high | 8,123 | 670 | 1,941 | 1,348 | 181 | 3,983 | 4,296 |
| C_natural | filtered_low | 8,110 | 955 | 1,941 | 1,160 | 787 | 3,266 | 4,473 |
| C_natural | filtered_high | 8,102 | 949 | 1,941 | 1,165 | 783 | 3,264 | 4,463 |
| D_natural | filtered_low | 8,106 | 636 | 1,947 | 1,390 | 155 | 3,978 | 4,235 |
| D_natural | filtered_high | 8,102 | 633 | 1,949 | 1,386 | 148 | 3,986 | 4,234 |
| A_minimum | idle | 8,276 | 574 | 1,956 | 517 | 0 | 5,229 | 5,229 |
| A_minimum | filtered_low | 8,279 | 1,097 | 1,934 | 642 | 455 | 4,151 | 5,128 |
| A_minimum | filtered_high | 8,269 | 1,091 | 1,924 | 651 | 468 | 4,134 | 5,121 |
| B_minimum | filtered_low | 8,280 | 678 | 1,950 | 480 | 21 | 5,152 | 5,276 |
| B_minimum | filtered_high | 8,277 | 675 | 1,947 | 483 | 22 | 5,150 | 5,273 |
| C_minimum | filtered_low | 8,275 | 939 | 1,942 | 590 | 297 | 4,507 | 5,170 |
| C_minimum | filtered_high | 8,269 | 939 | 1,936 | 600 | 312 | 4,482 | 5,161 |
| D_minimum | filtered_low | 8,276 | 647 | 1,951 | 496 | 13 | 5,168 | 5,254 |
| D_minimum | filtered_high | 8,274 | 645 | 1,951 | 493 | 12 | 5,174 | 5,257 |
| A_coordinated | idle | 7,973 | 501 | 3,075 | 218 | 0 | 4,179 | 4,179 |
| A_coordinated | filtered_low | 8,024 | 1,085 | 3,022 | 389 | 610 | 2,919 | 4,100 |
| A_coordinated | filtered_high | 8,013 | 1,074 | 3,011 | 400 | 624 | 2,903 | 4,091 |
| B_coordinated | filtered_low | 7,995 | 749 | 3,036 | 232 | 256 | 3,723 | 4,222 |
| B_coordinated | filtered_high | 7,991 | 744 | 3,032 | 238 | 254 | 3,723 | 4,216 |
| C_coordinated | filtered_low | 7,997 | 914 | 3,037 | 309 | 412 | 3,325 | 4,145 |
| C_coordinated | filtered_high | 7,989 | 911 | 3,031 | 314 | 424 | 3,310 | 4,139 |
| D_coordinated | filtered_low | 7,981 | 666 | 3,051 | 203 | 170 | 3,892 | 4,225 |
| D_coordinated | filtered_high | 7,981 | 663 | 3,050 | 211 | 171 | 3,886 | 4,218 |
| A_independent | idle | 7,964 | 499 | 3,069 | 219 | 0 | 4,177 | 4,177 |
| A_independent | filtered_low | 8,018 | 1,094 | 3,012 | 382 | 600 | 2,931 | 4,113 |
| A_independent | filtered_high | 8,007 | 1,083 | 3,001 | 387 | 612 | 2,925 | 4,110 |
| D_independent | filtered_low | 7,976 | 674 | 3,039 | 198 | 172 | 3,893 | 4,237 |
| D_independent | filtered_high | 7,971 | 676 | 3,035 | 201 | 170 | 3,889 | 4,234 |
| A_customerA | idle | 8,153 | 544 | 2,201 | 1,743 | 0 | 3,665 | 3,665 |
| A_customerA | filtered_low | 8,306 | 1,143 | 2,101 | 1,245 | 1,159 | 2,658 | 4,377 |
| A_customerA | filtered_high | 8,303 | 1,135 | 2,093 | 1,246 | 1,164 | 2,664 | 4,382 |
| A_priorTrimmed | idle | 6,020 | 490 | 1,544 | 130 | 0 | 3,856 | 3,856 |

## Development / v2

Joint and component gate counts out of eight. Idle counts are diagnostic.

| Flow / rule | Signal | Net S0 | Net S1 | U S0 | U S1 | Customer | Market | Volume | Signal | Original | Joint |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 5 | 7 | 2 | 2 | 7 | 4 | 8 | 8 | 1 | 1 |
| A_natural | filtered_low | 0 | 0 | 0 | 0 | 7 | 0 | 8 | 8 | 0 | 0 |
| A_natural | filtered_high | 0 | 0 | 0 | 0 | 6 | 0 | 8 | 8 | 0 | 0 |
| B_natural | filtered_low | 0 | 0 | 0 | 0 | 7 | 1 | 8 | 8 | 0 | 0 |
| B_natural | filtered_high | 0 | 0 | 0 | 0 | 7 | 1 | 8 | 8 | 0 | 0 |
| C_natural | filtered_low | 0 | 0 | 0 | 0 | 6 | 0 | 8 | 8 | 0 | 0 |
| C_natural | filtered_high | 0 | 0 | 0 | 0 | 5 | 0 | 8 | 8 | 0 | 0 |
| D_natural | filtered_low | 0 | 0 | 0 | 0 | 7 | 2 | 8 | 8 | 0 | 0 |
| D_natural | filtered_high | 0 | 0 | 0 | 0 | 7 | 2 | 8 | 8 | 0 | 0 |
| A_minimum | idle | 0 | 0 | 0 | 0 | 8 | 4 | 8 | 8 | 0 | 0 |
| A_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 5 | 0 | 0 |
| A_minimum | filtered_high | 0 | 0 | 0 | 0 | 7 | 0 | 8 | 7 | 0 | 0 |
| B_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 2 | 8 | 8 | 0 | 0 |
| B_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 2 | 8 | 8 | 0 | 0 |
| C_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| C_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| D_minimum | filtered_low | 0 | 0 | 0 | 0 | 8 | 3 | 8 | 8 | 0 | 0 |
| D_minimum | filtered_high | 0 | 0 | 0 | 0 | 8 | 3 | 8 | 8 | 0 | 0 |
| A_coordinated | idle | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 5 | 0 | 0 |
| A_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| B_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 3 | 8 | 8 | 0 | 0 |
| B_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 3 | 8 | 8 | 0 | 0 |
| C_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| C_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| D_coordinated | filtered_low | 0 | 0 | 0 | 0 | 8 | 6 | 8 | 8 | 0 | 0 |
| D_coordinated | filtered_high | 0 | 0 | 0 | 0 | 8 | 6 | 8 | 8 | 0 | 0 |
| A_independent | idle | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| A_independent | filtered_low | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 5 | 0 | 0 |
| A_independent | filtered_high | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |
| D_independent | filtered_low | 0 | 0 | 0 | 0 | 8 | 7 | 8 | 8 | 0 | 0 |
| D_independent | filtered_high | 0 | 0 | 0 | 0 | 8 | 7 | 8 | 8 | 0 | 0 |
| A_customerA | idle | 8 | 8 | 6 | 4 | 0 | 0 | 8 | 8 | 0 | 0 |
| A_customerA | filtered_low | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 7 | 0 | 0 |
| A_customerA | filtered_high | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 8 | 0 | 0 |
| A_priorTrimmed | idle | 8 | 8 | 4 | 1 | 0 | 0 | 8 | 8 | 0 | 0 |

Informed participation. Direct costs combine its taker fees, corresponding maker fees and its inventory charge.

| Flow / rule | Signal | Lots | Signal / customer volume | Trade share | Turns | Reversals | Net | Risk | Taker fee | Maker fee | Direct cost | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_natural | filtered_low | 43.1 | 1.14 | 100.0% | 19.1 | 3.3 | 553 | 395 | 345 | 172 | 912 | 158 | -1,036 |
| A_natural | filtered_high | 43.8 | 1.16 | 100.0% | 19.7 | 3.4 | 638 | 401 | 350 | 175 | 926 | 237 | -935 |
| B_natural | filtered_low | 11.1 | 0.34 | 91.0% | 3.7 | 0.8 | 390 | 26 | 88 | 44 | 159 | 364 | -366 |
| B_natural | filtered_high | 12.3 | 0.38 | 91.8% | 4.2 | 0.9 | 440 | 32 | 97 | 48 | 177 | 408 | -345 |
| C_natural | filtered_low | 26.3 | 0.77 | 92.6% | 11.5 | 2.1 | 724 | 235 | 209 | 105 | 549 | 489 | -505 |
| C_natural | filtered_high | 27.4 | 0.81 | 93.9% | 11.9 | 2.1 | 762 | 249 | 218 | 109 | 576 | 513 | -514 |
| D_natural | filtered_low | 6.3 | 0.20 | 67.0% | 2.0 | 0.4 | 386 | 10 | 50 | 25 | 85 | 375 | -210 |
| D_natural | filtered_high | 6.5 | 0.20 | 68.2% | 2.0 | 0.4 | 398 | 12 | 51 | 26 | 89 | 386 | -205 |
| A_minimum | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_minimum | filtered_low | 40.1 | 0.93 | 99.8% | 18.1 | 3.4 | 401 | 312 | 320 | 160 | 793 | 88 | -758 |
| A_minimum | filtered_high | 41.3 | 0.96 | 100.0% | 18.8 | 3.5 | 510 | 326 | 329 | 165 | 820 | 184 | -655 |
| B_minimum | filtered_low | 10.1 | 0.27 | 89.5% | 3.6 | 0.8 | 294 | 27 | 80 | 40 | 146 | 267 | -273 |
| B_minimum | filtered_high | 11.3 | 0.30 | 90.4% | 4.1 | 0.9 | 350 | 36 | 90 | 45 | 170 | 314 | -260 |
| C_minimum | filtered_low | 23.5 | 0.58 | 90.8% | 10.6 | 2.1 | 492 | 175 | 187 | 94 | 455 | 318 | -324 |
| C_minimum | filtered_high | 24.6 | 0.61 | 91.0% | 11.0 | 2.1 | 531 | 188 | 196 | 98 | 483 | 343 | -304 |
| D_minimum | filtered_low | 5.1 | 0.14 | 62.3% | 1.7 | 0.4 | 292 | 9 | 40 | 20 | 69 | 283 | -152 |
| D_minimum | filtered_high | 5.5 | 0.15 | 64.1% | 1.9 | 0.4 | 301 | 11 | 43 | 21 | 75 | 290 | -153 |
| A_coordinated | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_coordinated | filtered_low | 39.4 | 0.91 | 100.0% | 18.0 | 3.3 | 390 | 299 | 315 | 158 | 771 | 92 | -707 |
| A_coordinated | filtered_high | 41.2 | 0.95 | 100.0% | 18.8 | 3.4 | 514 | 314 | 329 | 164 | 808 | 199 | -610 |
| B_coordinated | filtered_low | 10.7 | 0.28 | 90.2% | 3.7 | 0.8 | 295 | 35 | 85 | 42 | 162 | 260 | -274 |
| B_coordinated | filtered_high | 12.1 | 0.32 | 90.6% | 4.3 | 0.9 | 350 | 43 | 95 | 48 | 186 | 307 | -263 |
| C_coordinated | filtered_low | 23.1 | 0.57 | 91.8% | 10.5 | 2.1 | 461 | 163 | 184 | 92 | 438 | 299 | -291 |
| C_coordinated | filtered_high | 24.3 | 0.60 | 91.2% | 10.9 | 2.2 | 510 | 178 | 194 | 97 | 468 | 332 | -274 |
| D_coordinated | filtered_low | 5.8 | 0.15 | 61.7% | 1.9 | 0.4 | 285 | 15 | 45 | 23 | 82 | 270 | -148 |
| D_coordinated | filtered_high | 6.1 | 0.16 | 63.9% | 2.1 | 0.4 | 298 | 16 | 48 | 24 | 88 | 282 | -144 |
| A_independent | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_independent | filtered_low | 39.7 | 0.92 | 99.8% | 18.1 | 3.3 | 391 | 299 | 318 | 159 | 775 | 92 | -707 |
| A_independent | filtered_high | 41.2 | 0.95 | 100.0% | 18.8 | 3.5 | 506 | 313 | 328 | 164 | 806 | 192 | -594 |
| D_independent | filtered_low | 6.0 | 0.16 | 63.7% | 2.0 | 0.4 | 285 | 14 | 47 | 23 | 84 | 270 | -157 |
| D_independent | filtered_high | 6.1 | 0.16 | 65.6% | 2.1 | 0.4 | 309 | 17 | 48 | 24 | 89 | 292 | -150 |
| A_customerA | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| A_customerA | filtered_low | 49.0 | 1.07 | 100.0% | 22.2 | 3.3 | 893 | 696 | 392 | 196 | 1,284 | 197 | -1,597 |
| A_customerA | filtered_high | 49.9 | 1.09 | 100.0% | 22.4 | 3.2 | 981 | 712 | 398 | 199 | 1,308 | 269 | -1,531 |
| A_priorTrimmed | idle | 0.0 | 0.00 | 0.0% | 0.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Demand and arrivals. Quantities per market. Release steps start at zero. Fill steps start at one. Pair shares are calculated over corresponding requested buy/sell lots.

| Flow / rule | Signal | Gross | Trimmed | Net | Release step | Paired release | Paired gap | Customer lots | Executed net | Completion | Served | Fill step | Late share |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 31.6 | 15.7 | 52.8% | 82.9% | 353.7 | 46.5% |
| A_natural | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 38.0 | 19.1 | 63.5% | 87.8% | 361.8 | 46.1% |
| A_natural | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 37.8 | 18.9 | 63.2% | 88.0% | 364.8 | 47.8% |
| B_natural | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 32.6 | 16.4 | 54.4% | 83.4% | 357.3 | 47.6% |
| B_natural | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 32.6 | 16.4 | 54.4% | 83.4% | 359.5 | 48.1% |
| C_natural | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 34.5 | 16.7 | 57.5% | 86.0% | 352.3 | 43.3% |
| C_natural | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 34.2 | 16.6 | 57.1% | 85.9% | 352.7 | 43.8% |
| D_natural | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 32.0 | 16.1 | 53.5% | 83.4% | 355.7 | 46.9% |
| D_natural | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 31.9 | 16.0 | 53.2% | 83.2% | 355.4 | 46.9% |
| A_minimum | idle | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 37.6 | 12.7 | 62.7% | 86.2% | 358.5 | 47.6% |
| A_minimum | filtered_low | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 43.3 | 12.2 | 72.3% | 88.9% | 367.0 | 47.7% |
| A_minimum | filtered_high | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 43.3 | 11.9 | 72.2% | 89.3% | 370.4 | 49.5% |
| B_minimum | filtered_low | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 37.9 | 12.2 | 63.3% | 86.1% | 361.0 | 48.1% |
| B_minimum | filtered_high | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 37.5 | 12.4 | 62.6% | 86.2% | 360.9 | 48.5% |
| C_minimum | filtered_low | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 40.5 | 11.9 | 67.6% | 88.4% | 359.2 | 45.6% |
| C_minimum | filtered_high | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 40.5 | 11.9 | 67.5% | 88.2% | 360.9 | 46.7% |
| D_minimum | filtered_low | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 37.6 | 12.6 | 62.7% | 86.2% | 358.7 | 47.5% |
| D_minimum | filtered_high | 59.9 | 0.0 | 12.6 | 0.0 | 100.0% | 0.0 | 37.4 | 12.6 | 62.3% | 86.2% | 358.2 | 47.4% |
| A_coordinated | idle | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 38.2 | 12.2 | 63.7% | 85.8% | 389.4 | 50.7% |
| A_coordinated | filtered_low | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 43.4 | 12.0 | 72.4% | 89.0% | 391.7 | 50.3% |
| A_coordinated | filtered_high | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 43.7 | 11.5 | 72.9% | 89.2% | 395.3 | 52.6% |
| B_coordinated | filtered_low | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 38.5 | 11.9 | 64.3% | 85.8% | 391.5 | 51.4% |
| B_coordinated | filtered_high | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 38.4 | 11.9 | 64.0% | 85.9% | 391.7 | 51.6% |
| C_coordinated | filtered_low | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 41.0 | 11.8 | 68.3% | 88.0% | 387.9 | 49.1% |
| C_coordinated | filtered_high | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 40.9 | 11.5 | 68.2% | 87.9% | 389.4 | 50.1% |
| D_coordinated | filtered_low | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 38.4 | 12.1 | 64.0% | 86.1% | 389.9 | 50.9% |
| D_coordinated | filtered_high | 59.9 | 0.0 | 12.6 | 251.4 | 100.0% | 0.0 | 38.1 | 12.1 | 63.6% | 86.0% | 390.0 | 51.2% |
| A_independent | idle | 59.9 | 0.0 | 12.6 | 252.3 | 0.2% | 168.3 | 38.1 | 12.3 | 63.6% | 85.7% | 390.4 | 51.0% |
| A_independent | filtered_low | 59.9 | 0.0 | 12.6 | 252.3 | 0.2% | 168.3 | 43.4 | 12.0 | 72.4% | 88.9% | 392.5 | 50.6% |
| A_independent | filtered_high | 59.9 | 0.0 | 12.6 | 252.3 | 0.2% | 168.3 | 43.6 | 11.9 | 72.7% | 89.0% | 395.8 | 52.2% |
| D_independent | filtered_low | 59.9 | 0.0 | 12.6 | 252.3 | 0.2% | 168.3 | 38.4 | 12.2 | 64.0% | 85.8% | 391.1 | 51.3% |
| D_independent | filtered_high | 59.9 | 0.0 | 12.6 | 252.3 | 0.2% | 168.3 | 38.0 | 11.9 | 63.5% | 85.7% | 391.0 | 51.4% |
| A_customerA | idle | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 38.6 | 19.5 | 64.5% | 86.0% | 225.8 | 19.1% |
| A_customerA | filtered_low | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 46.0 | 25.8 | 76.8% | 89.0% | 247.8 | 20.3% |
| A_customerA | filtered_high | 59.9 | 0.0 | 32.9 | 0.0 | 100.0% | 0.0 | 46.0 | 25.7 | 76.7% | 89.3% | 248.9 | 21.1% |
| A_priorTrimmed | idle | 47.3 | 12.6 | 0.0 | 0.0 | 100.0% | 0.0 | 36.3 | 6.5 | 76.8% | 82.0% | 221.4 | 17.5% |

Participant and aggregate surplus in ticks. Supplier columns average each supplier separately where indexed.

| Flow / rule | Signal | Supplier 0 | Supplier 1 | Supplier net | Supplier risk | Supplier 32 | Customer | Customer 32 | Market | Market 16 | Market 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | -94 | -76 | 38 | 123 | -519 | 66 | -316 | -7 | -1,551 | -1,811 |
| A_natural | filtered_low | -630 | -641 | -417 | 219 | -974 | 58 | -415 | -970 | -3,511 | -3,997 |
| A_natural | filtered_high | -643 | -651 | -420 | 226 | -994 | 34 | -436 | -974 | -3,495 | -3,990 |
| B_natural | filtered_low | -302 | -337 | -185 | 135 | -607 | 53 | -385 | -143 | -2,206 | -2,521 |
| B_natural | filtered_high | -318 | -355 | -200 | 137 | -624 | 46 | -395 | -151 | -2,232 | -2,557 |
| C_natural | filtered_low | -591 | -600 | -414 | 181 | -941 | 34 | -375 | -617 | -2,925 | -3,304 |
| C_natural | filtered_high | -616 | -621 | -431 | 188 | -970 | 29 | -382 | -651 | -3,006 | -3,391 |
| D_natural | filtered_low | -277 | -303 | -162 | 128 | -600 | 49 | -382 | -81 | -2,050 | -2,344 |
| D_natural | filtered_high | -286 | -301 | -164 | 129 | -603 | 45 | -385 | -88 | -2,059 | -2,352 |
| A_minimum | idle | -258 | -257 | -154 | 103 | -491 | 217 | -421 | 19 | -1,755 | -2,013 |
| A_minimum | filtered_low | -623 | -635 | -414 | 215 | -960 | 131 | -485 | -849 | -3,335 | -3,863 |
| A_minimum | filtered_high | -647 | -663 | -431 | 224 | -990 | 105 | -506 | -867 | -3,341 | -3,871 |
| B_minimum | filtered_low | -429 | -454 | -322 | 119 | -633 | 204 | -442 | -116 | -2,281 | -2,620 |
| B_minimum | filtered_high | -459 | -488 | -348 | 126 | -681 | 198 | -444 | -147 | -2,356 | -2,704 |
| C_minimum | filtered_low | -576 | -577 | -406 | 171 | -859 | 130 | -453 | -516 | -2,751 | -3,152 |
| C_minimum | filtered_high | -596 | -602 | -421 | 178 | -891 | 126 | -463 | -545 | -2,803 | -3,218 |
| D_minimum | filtered_low | -407 | -421 | -304 | 110 | -607 | 202 | -445 | -48 | -2,155 | -2,454 |
| D_minimum | filtered_high | -414 | -427 | -308 | 112 | -611 | 200 | -447 | -59 | -2,172 | -2,468 |
| A_coordinated | idle | -212 | -211 | -150 | 61 | -448 | 244 | -367 | 177 | -1,519 | -1,791 |
| A_coordinated | filtered_low | -575 | -563 | -394 | 175 | -888 | 142 | -465 | -698 | -3,109 | -3,617 |
| A_coordinated | filtered_high | -610 | -613 | -424 | 188 | -933 | 120 | -487 | -729 | -3,147 | -3,664 |
| B_coordinated | filtered_low | -400 | -415 | -325 | 83 | -597 | 231 | -385 | 11 | -2,072 | -2,407 |
| B_coordinated | filtered_high | -435 | -445 | -351 | 89 | -631 | 227 | -391 | -17 | -2,132 | -2,478 |
| C_coordinated | filtered_low | -506 | -504 | -379 | 126 | -769 | 152 | -424 | -340 | -2,476 | -2,867 |
| C_coordinated | filtered_high | -528 | -541 | -398 | 136 | -811 | 145 | -432 | -380 | -2,541 | -2,952 |
| D_coordinated | filtered_low | -367 | -378 | -300 | 73 | -558 | 229 | -387 | 89 | -1,893 | -2,208 |
| D_coordinated | filtered_high | -372 | -381 | -303 | 74 | -565 | 226 | -388 | 83 | -1,914 | -2,220 |
| A_independent | idle | -210 | -201 | -145 | 60 | -447 | 241 | -372 | 181 | -1,528 | -1,802 |
| A_independent | filtered_low | -574 | -574 | -399 | 175 | -900 | 145 | -464 | -701 | -3,122 | -3,640 |
| A_independent | filtered_high | -603 | -609 | -420 | 186 | -936 | 119 | -489 | -728 | -3,139 | -3,662 |
| D_independent | filtered_low | -360 | -376 | -298 | 70 | -552 | 227 | -390 | 94 | -1,897 | -2,211 |
| D_independent | filtered_high | -373 | -383 | -306 | 73 | -562 | 223 | -391 | 83 | -1,920 | -2,229 |
| A_customerA | idle | 99 | 55 | 428 | 351 | -749 | -617 | -903 | -1,351 | -3,346 | -3,708 |
| A_customerA | filtered_low | -659 | -668 | -333 | 331 | -992 | -636 | -1,163 | -2,687 | -5,857 | -6,424 |
| A_customerA | filtered_high | -687 | -698 | -351 | 341 | -1,032 | -651 | -1,164 | -2,708 | -5,874 | -6,439 |
| A_priorTrimmed | idle | -42 | -49 | 98 | 143 | -238 | -366 | -996 | -985 | -2,730 | -2,912 |

Market accounting in ticks per episode. Net transfers cancel across seats.

| Flow / rule | Signal | Benefit | Fees | Customer risk | Supplier risk | Signal risk | Market | Market ex signal direct costs |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 1,022 | 379 | 404 | 246 | 0 | -7 | -7 |
| A_natural | filtered_low | 1,233 | 971 | 400 | 438 | 395 | -970 | -58 |
| A_natural | filtered_high | 1,231 | 976 | 375 | 452 | 401 | -974 | -48 |
| B_natural | filtered_low | 1,057 | 522 | 382 | 269 | 26 | -143 | 16 |
| B_natural | filtered_high | 1,061 | 535 | 373 | 273 | 32 | -151 | 26 |
| C_natural | filtered_low | 1,117 | 725 | 411 | 363 | 235 | -617 | -68 |
| C_natural | filtered_high | 1,112 | 736 | 403 | 376 | 249 | -651 | -75 |
| D_natural | filtered_low | 1,037 | 458 | 394 | 255 | 10 | -81 | 4 |
| D_natural | filtered_high | 1,033 | 459 | 392 | 259 | 12 | -88 | 0 |
| A_minimum | idle | 1,191 | 451 | 514 | 207 | 0 | 19 | 19 |
| A_minimum | filtered_low | 1,376 | 999 | 484 | 429 | 312 | -849 | -56 |
| A_minimum | filtered_high | 1,377 | 1,012 | 458 | 449 | 326 | -867 | -47 |
| B_minimum | filtered_low | 1,205 | 574 | 482 | 238 | 27 | -116 | 31 |
| B_minimum | filtered_high | 1,195 | 584 | 472 | 251 | 36 | -147 | 23 |
| C_minimum | filtered_low | 1,281 | 766 | 514 | 342 | 175 | -516 | -60 |
| C_minimum | filtered_high | 1,281 | 779 | 503 | 356 | 188 | -545 | -62 |
| D_minimum | filtered_low | 1,191 | 511 | 500 | 219 | 9 | -48 | 21 |
| D_minimum | filtered_high | 1,186 | 513 | 497 | 224 | 11 | -59 | 16 |
| A_coordinated | idle | 1,211 | 458 | 453 | 123 | 0 | 177 | 177 |
| A_coordinated | filtered_low | 1,377 | 992 | 434 | 350 | 299 | -698 | 73 |
| A_coordinated | filtered_high | 1,390 | 1,016 | 414 | 376 | 314 | -729 | 79 |
| B_coordinated | filtered_low | 1,228 | 589 | 427 | 166 | 35 | 11 | 173 |
| B_coordinated | filtered_high | 1,227 | 603 | 420 | 179 | 43 | -17 | 169 |
| C_coordinated | filtered_low | 1,296 | 766 | 455 | 253 | 163 | -340 | 98 |
| C_coordinated | filtered_high | 1,296 | 780 | 446 | 272 | 178 | -380 | 88 |
| D_coordinated | filtered_low | 1,219 | 528 | 442 | 145 | 15 | 89 | 171 |
| D_coordinated | filtered_high | 1,212 | 529 | 437 | 148 | 16 | 83 | 170 |
| A_independent | idle | 1,208 | 458 | 449 | 120 | 0 | 181 | 181 |
| A_independent | filtered_low | 1,377 | 996 | 433 | 351 | 299 | -701 | 74 |
| A_independent | filtered_high | 1,388 | 1,014 | 415 | 373 | 313 | -728 | 78 |
| D_independent | filtered_low | 1,218 | 530 | 440 | 140 | 14 | 94 | 178 |
| D_independent | filtered_high | 1,209 | 529 | 436 | 145 | 17 | 83 | 171 |
| A_customerA | idle | 1,219 | 464 | 1,406 | 701 | 0 | -1,351 | -1,351 |
| A_customerA | filtered_low | 1,439 | 1,139 | 1,630 | 661 | 696 | -2,687 | -1,403 |
| A_customerA | filtered_high | 1,440 | 1,147 | 1,608 | 681 | 712 | -2,708 | -1,400 |
| A_priorTrimmed | idle | 1,127 | 435 | 1,390 | 287 | 0 | -985 | -985 |
