# Economic feasibility scorecards

[Interpretation and units](Reproduction.md) · [Full data](../../../runs/archive/research/Stage%201c%20economic/summary.csv)

Each line is an eight-block comparison. A is the existing customer, D filters and considers waiting. Natural is unchanged. Matched balances requested quantity, with original holders retained in welfare denominators. Suppliers always use corrected supplier D. Low and high use the filtered trader. Idle is a control. Tick amounts are rounded after averaging. The gates use unrounded values.

## Challenge · legacy

Demand and realized flow per market. Matched pairs are requested lots that have a counterpart, one side counted. Imbalance is absolute signed total.

| Trader | Rule | Gross requested | Trimmed | Net requested | Matched pairs | Executed | Net executed | Zero demand |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 61.4 | 0.0 | 34.4 | 13.5 | 46.7 | 23.0 | 3.7% |
| idle | A_matched | 49.5 | 12.0 | 0.0 | 24.7 | 42.8 | 3.8 | 17.6% |
| idle | D_natural | 61.4 | 0.0 | 34.4 | 13.5 | 44.3 | 21.7 | 3.7% |
| idle | D_matched | 49.5 | 12.0 | 0.0 | 24.7 | 40.5 | 4.4 | 17.6% |
| low | A_natural | 61.4 | 0.0 | 34.4 | 13.5 | 50.0 | 26.4 | 3.7% |
| low | A_matched | 49.5 | 12.0 | 0.0 | 24.7 | 42.8 | 3.9 | 17.6% |
| low | D_natural | 61.4 | 0.0 | 34.4 | 13.5 | 46.7 | 24.3 | 3.7% |
| low | D_matched | 49.5 | 12.0 | 0.0 | 24.7 | 40.5 | 4.5 | 17.6% |
| high | A_natural | 61.4 | 0.0 | 34.4 | 13.5 | 49.9 | 26.3 | 3.7% |
| high | A_matched | 49.5 | 12.0 | 0.0 | 24.7 | 42.7 | 4.0 | 17.6% |
| high | D_natural | 61.4 | 0.0 | 34.4 | 13.5 | 46.6 | 24.3 | 3.7% |
| high | D_matched | 49.5 | 12.0 | 0.0 | 24.7 | 40.4 | 4.5 | 17.6% |

Market totals per episode. Start with customer private benefit or avoided costs, then subtract all fees and each group inventory charge. Financial transfers between traders cancel.

| Trader | Rule | Benefit | Fees | Customer charge | Supplier charge | Signal charge | Market |
|---|---|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 8,149 | 560 | 2,118 | 1,854 | 0 | 3,617 |
| idle | A_matched | 6,295 | 514 | 1,598 | 141 | 0 | 4,042 |
| idle | D_natural | 8,030 | 532 | 1,982 | 1,685 | 0 | 3,832 |
| idle | D_matched | 6,182 | 487 | 1,425 | 151 | 0 | 4,119 |
| low | A_natural | 8,312 | 1,157 | 2,026 | 1,284 | 1,083 | 2,761 |
| low | A_matched | 6,293 | 1,060 | 1,578 | 429 | 381 | 2,844 |
| low | D_natural | 8,148 | 1,111 | 1,873 | 1,212 | 926 | 3,026 |
| low | D_matched | 6,179 | 1,025 | 1,402 | 445 | 368 | 2,939 |
| high | A_natural | 8,308 | 1,159 | 2,022 | 1,280 | 1,085 | 2,762 |
| high | A_matched | 6,291 | 1,052 | 1,574 | 446 | 397 | 2,821 |
| high | D_natural | 8,143 | 1,112 | 1,867 | 1,209 | 952 | 3,003 |
| high | D_matched | 6,174 | 1,019 | 1,395 | 471 | 395 | 2,893 |

Customer service and timing. Step numbers start at one. Late is the share of volume in steps 462 to 512. Exposure is mean absolute position. Risk is the contract-specific inventory charge.

| Trader | Rule | Served | Completion | First fill | Mean fill | Late | Exposure | Risk | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 100.0% | 76.1% | 1.6 | 6.1 | 0.0% | 18.74 | 858 | 1,937 | 1,368 |
| idle | A_matched | 93.8% | 86.6% | 1.4 | 6.2 | 0.0% | 17.16 | 647 | 1,550 | 722 |
| idle | D_natural | 99.2% | 72.2% | 1.6 | 8.5 | 0.1% | 17.70 | 803 | 2,010 | 1,453 |
| idle | D_matched | 93.8% | 82.0% | 1.4 | 7.0 | 0.0% | 16.22 | 577 | 1,617 | 846 |
| low | A_natural | 100.0% | 81.4% | 1.5 | 8.8 | 0.1% | 19.94 | 821 | 1,895 | 1,325 |
| low | A_matched | 93.8% | 86.5% | 1.4 | 5.7 | 0.0% | 17.16 | 639 | 1,551 | 917 |
| low | D_natural | 99.5% | 76.1% | 1.7 | 9.8 | 0.1% | 18.60 | 759 | 1,994 | 1,428 |
| low | D_matched | 93.8% | 81.9% | 1.4 | 6.4 | 0.0% | 16.22 | 568 | 1,615 | 1,014 |
| high | A_natural | 100.0% | 81.3% | 1.5 | 8.7 | 0.1% | 19.91 | 819 | 1,899 | 1,330 |
| high | A_matched | 93.8% | 86.4% | 1.4 | 5.6 | 0.0% | 17.14 | 637 | 1,552 | 921 |
| high | D_natural | 99.6% | 75.9% | 2.0 | 9.7 | 0.1% | 18.57 | 757 | 1,991 | 1,429 |
| high | D_matched | 93.8% | 81.7% | 1.4 | 6.1 | 0.0% | 16.19 | 565 | 1,614 | 1,016 |

Passing blocks out of eight. Each supplier must separately clear both wealth and surplus. Joint includes the signal safeguard.

| Trader | Rule | Net 0 | Net 1 | Surplus 0 | Surplus 1 | Customer | Market | Volume | Signal | Original | Joint |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 8 | 8 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| idle | A_matched | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |
| idle | D_natural | 8 | 8 | 0 | 0 | 8 | 8 | 8 | 8 | 0 | 0 |
| idle | D_matched | 8 | 8 | 7 | 6 | 8 | 8 | 8 | 8 | 6 | 6 |
| low | A_natural | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| low | A_matched | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| low | D_natural | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| low | D_matched | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| high | A_natural | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| high | A_matched | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |
| high | D_natural | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| high | D_matched | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 7 | 0 | 0 |

Surplus in ticks per episode. Exit columns apply the 32-tick stress to each supplier independently.

| Trader | Rule | Supplier 0 | Supplier 1 | Exit 0 | Exit 1 | Customer | Signal | Market |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | -592 | -566 | -1,258 | -1,256 | 1,937 | 0 | 3,617 |
| idle | A_matched | 98 | 121 | 52 | 54 | 1,550 | 0 | 4,042 |
| idle | D_natural | -567 | -558 | -1,238 | -1,228 | 2,010 | 0 | 3,832 |
| idle | D_matched | 66 | 62 | 22 | 25 | 1,617 | 0 | 4,119 |
| low | A_natural | -1,019 | -1,041 | -1,434 | -1,453 | 1,895 | 150 | 2,761 |
| low | A_matched | -542 | -538 | -885 | -877 | 1,551 | 98 | 2,844 |
| low | D_natural | -1,018 | -1,025 | -1,398 | -1,407 | 1,994 | 151 | 3,026 |
| low | D_matched | -573 | -577 | -915 | -916 | 1,615 | 106 | 2,939 |
| high | A_natural | -1,026 | -1,064 | -1,436 | -1,476 | 1,899 | 170 | 2,762 |
| high | A_matched | -583 | -574 | -937 | -926 | 1,552 | 148 | 2,821 |
| high | D_natural | -1,033 | -1,053 | -1,419 | -1,435 | 1,991 | 181 | 3,003 |
| high | D_matched | -621 | -622 | -975 | -974 | 1,614 | 154 | 2,893 |

Average supplier economics and customer execution. Markout and customer execution distance are ticks per lot.

| Trader | Rule | Net | Risk | Markout | Passive lots | At bound | Customer distance | Served | Completion |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 348 | 927 | 18.93 | 23.4 | 25.88% | 16.64 | 100.0% | 76.1% |
| idle | A_matched | 180 | 70 | 9.54 | 21.4 | 0.00% | 15.35 | 93.8% | 86.6% |
| idle | D_natural | 280 | 842 | 17.14 | 22.2 | 19.99% | 16.42 | 99.2% | 72.2% |
| idle | D_matched | 140 | 75 | 8.89 | 20.3 | 0.00% | 15.19 | 93.8% | 82.0% |
| low | A_natural | -388 | 642 | -6.36 | 48.3 | 6.70% | 16.57 | 100.0% | 81.4% |
| low | A_matched | -325 | 215 | -7.30 | 44.2 | 2.16% | 15.36 | 93.8% | 86.5% |
| low | D_natural | -416 | 606 | -7.16 | 46.4 | 5.92% | 16.35 | 99.5% | 76.1% |
| low | D_matched | -353 | 223 | -7.77 | 42.7 | 2.43% | 15.20 | 93.8% | 81.9% |
| high | A_natural | -405 | 640 | -6.87 | 48.4 | 6.40% | 16.55 | 100.0% | 81.3% |
| high | A_matched | -355 | 223 | -7.88 | 43.9 | 2.53% | 15.35 | 93.8% | 86.4% |
| high | D_natural | -438 | 605 | -7.68 | 46.5 | 5.88% | 16.33 | 99.6% | 75.9% |
| high | D_matched | -386 | 236 | -8.51 | 42.5 | 2.66% | 15.19 | 93.8% | 81.7% |

Two-sided coverage by third. The final column gives the average block median of executed customer lots.

| Trader | Rule | Book 1 | Book 2 | Book 3 | S0 first | S0 middle | S0 last | S1 first | S1 middle | S1 last | Lots |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 78.0% | 76.3% | 75.8% | 74.4% | 74.0% | 73.5% | 74.0% | 73.3% | 73.0% | 40.0 |
| idle | A_matched | 99.8% | 100.0% | 100.0% | 98.9% | 100.0% | 100.0% | 98.9% | 100.0% | 100.0% | 41.3 |
| idle | D_natural | 83.6% | 81.7% | 81.2% | 80.0% | 79.3% | 78.9% | 80.2% | 79.7% | 79.5% | 40.0 |
| idle | D_matched | 99.8% | 100.0% | 100.0% | 99.0% | 100.0% | 100.0% | 99.0% | 100.0% | 100.0% | 39.6 |
| low | A_natural | 95.6% | 95.5% | 92.8% | 92.2% | 94.4% | 91.1% | 92.1% | 94.3% | 91.7% | 48.4 |
| low | A_matched | 99.6% | 99.4% | 95.3% | 98.7% | 99.2% | 94.2% | 98.7% | 99.2% | 94.1% | 41.3 |
| low | D_natural | 96.8% | 96.0% | 93.4% | 94.1% | 94.6% | 91.3% | 94.0% | 95.1% | 91.7% | 46.0 |
| low | D_matched | 99.6% | 99.3% | 94.9% | 98.7% | 99.0% | 93.6% | 98.7% | 99.0% | 93.6% | 39.6 |
| high | A_natural | 95.8% | 95.4% | 93.6% | 92.8% | 94.3% | 92.2% | 92.3% | 94.2% | 92.0% | 48.2 |
| high | A_matched | 99.6% | 99.3% | 94.6% | 98.7% | 98.9% | 93.3% | 98.7% | 99.0% | 93.3% | 41.3 |
| high | D_natural | 96.7% | 96.1% | 93.1% | 94.1% | 95.3% | 91.7% | 93.7% | 94.9% | 91.3% | 45.9 |
| high | D_matched | 99.6% | 99.2% | 94.4% | 98.7% | 98.7% | 93.3% | 98.7% | 98.9% | 92.9% | 39.8 |

## Challenge · v2

Demand and realized flow per market. Matched pairs are requested lots that have a counterpart, one side counted. Imbalance is absolute signed total.

| Trader | Rule | Gross requested | Trimmed | Net requested | Matched pairs | Executed | Net executed | Zero demand |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 61.4 | 0.0 | 34.4 | 13.5 | 39.8 | 20.7 | 3.7% |
| idle | A_matched | 49.5 | 12.0 | 0.0 | 24.7 | 39.3 | 6.3 | 17.6% |
| idle | D_natural | 61.4 | 0.0 | 34.4 | 13.5 | 33.4 | 17.6 | 3.7% |
| idle | D_matched | 49.5 | 12.0 | 0.0 | 24.7 | 33.6 | 8.3 | 17.6% |
| low | A_natural | 61.4 | 0.0 | 34.4 | 13.5 | 48.5 | 27.9 | 3.7% |
| low | A_matched | 49.5 | 12.0 | 0.0 | 24.7 | 42.2 | 6.0 | 17.6% |
| low | D_natural | 61.4 | 0.0 | 34.4 | 13.5 | 40.7 | 21.6 | 3.7% |
| low | D_matched | 49.5 | 12.0 | 0.0 | 24.7 | 37.7 | 6.0 | 17.6% |
| high | A_natural | 61.4 | 0.0 | 34.4 | 13.5 | 48.6 | 27.8 | 3.7% |
| high | A_matched | 49.5 | 12.0 | 0.0 | 24.7 | 42.3 | 5.7 | 17.6% |
| high | D_natural | 61.4 | 0.0 | 34.4 | 13.5 | 40.2 | 21.3 | 3.7% |
| high | D_matched | 49.5 | 12.0 | 0.0 | 24.7 | 37.9 | 6.1 | 17.6% |

Market totals per episode. Start with customer private benefit or avoided costs, then subtract all fees and each group inventory charge. Financial transfers between traders cancel.

| Trader | Rule | Benefit | Fees | Customer charge | Supplier charge | Signal charge | Market |
|---|---|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 1,288 | 474 | 1,439 | 742 | 0 | -1,367 |
| idle | A_matched | 1,242 | 471 | 1,544 | 300 | 0 | -1,073 |
| idle | D_natural | 1,114 | 398 | 402 | 259 | 0 | 56 |
| idle | D_matched | 1,089 | 402 | 445 | 152 | 0 | 90 |
| low | A_natural | 1,545 | 1,181 | 1,691 | 677 | 695 | -2,700 |
| low | A_matched | 1,320 | 1,082 | 1,597 | 493 | 385 | -2,238 |
| low | D_natural | 1,347 | 1,019 | 419 | 450 | 384 | -925 |
| low | D_matched | 1,211 | 961 | 432 | 401 | 301 | -884 |
| high | A_natural | 1,545 | 1,187 | 1,670 | 689 | 709 | -2,709 |
| high | A_matched | 1,321 | 1,092 | 1,584 | 508 | 410 | -2,272 |
| high | D_natural | 1,338 | 1,037 | 394 | 485 | 404 | -982 |
| high | D_matched | 1,222 | 975 | 409 | 439 | 321 | -922 |

Customer service and timing. Step numbers start at one. Late is the share of volume in steps 462 to 512. Exposure is mean absolute position. Risk is the contract-specific inventory charge.

| Trader | Rule | Served | Completion | First fill | Mean fill | Late | Exposure | Risk | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 87.2% | 64.7% | 19.6 | 217.8 | 16.4% | 9.27 | 583 | -616 | -876 |
| idle | A_matched | 83.8% | 79.4% | 13.2 | 223.6 | 16.2% | 8.97 | 625 | -367 | -1,041 |
| idle | D_natural | 83.5% | 54.3% | 126.2 | 359.4 | 48.0% | 4.05 | 163 | 89 | -323 |
| idle | D_matched | 82.0% | 67.8% | 100.1 | 355.9 | 46.7% | 4.15 | 180 | 228 | -377 |
| low | A_natural | 89.5% | 78.9% | 14.5 | 247.4 | 20.0% | 10.19 | 685 | -673 | -1,198 |
| low | A_matched | 84.5% | 85.3% | 10.6 | 233.2 | 16.2% | 9.34 | 647 | -452 | -1,055 |
| low | D_natural | 87.7% | 66.2% | 66.3 | 363.5 | 45.6% | 4.81 | 169 | 38 | -462 |
| low | D_matched | 83.8% | 76.2% | 55.1 | 357.8 | 44.5% | 4.62 | 175 | 103 | -430 |
| high | A_natural | 89.6% | 79.0% | 15.0 | 249.1 | 20.4% | 10.14 | 676 | -682 | -1,200 |
| high | A_matched | 84.5% | 85.5% | 10.6 | 234.7 | 16.5% | 9.30 | 641 | -462 | -1,059 |
| high | D_natural | 87.7% | 65.5% | 65.0 | 366.0 | 46.3% | 4.68 | 159 | 29 | -474 |
| high | D_matched | 84.0% | 76.6% | 57.3 | 362.2 | 46.3% | 4.51 | 165 | 91 | -450 |

Passing blocks out of eight. Each supplier must separately clear both wealth and surplus. Joint includes the signal safeguard.

| Trader | Rule | Net 0 | Net 1 | Surplus 0 | Surplus 1 | Customer | Market | Volume | Signal | Original | Joint |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 8 | 8 | 5 | 5 | 0 | 0 | 8 | 8 | 0 | 0 |
| idle | A_matched | 6 | 6 | 3 | 2 | 0 | 0 | 8 | 8 | 0 | 0 |
| idle | D_natural | 5 | 5 | 4 | 3 | 6 | 7 | 8 | 8 | 2 | 2 |
| idle | D_matched | 0 | 0 | 0 | 0 | 8 | 6 | 8 | 8 | 0 | 0 |
| low | A_natural | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 8 | 0 | 0 |
| low | A_matched | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 8 | 0 | 0 |
| low | D_natural | 0 | 0 | 0 | 0 | 5 | 0 | 8 | 7 | 0 | 0 |
| low | D_matched | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 6 | 0 | 0 |
| high | A_natural | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 8 | 0 | 0 |
| high | A_matched | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 8 | 0 | 0 |
| high | D_natural | 0 | 0 | 0 | 0 | 5 | 0 | 8 | 8 | 0 | 0 |
| high | D_matched | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 8 | 0 | 0 |

Surplus in ticks per episode. Exit columns apply the 32-tick stress to each supplier independently.

| Trader | Rule | Supplier 0 | Supplier 1 | Exit 0 | Exit 1 | Customer | Signal | Market |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 83 | 73 | -729 | -749 | -616 | 0 | -1,367 |
| idle | A_matched | -78 | -91 | -242 | -249 | -367 | 0 | -1,073 |
| idle | D_natural | -88 | -78 | -533 | -530 | 89 | 0 | 56 |
| idle | D_matched | -243 | -235 | -337 | -324 | 228 | 0 | 90 |
| low | A_natural | -615 | -607 | -966 | -961 | -673 | 184 | -2,700 |
| low | A_matched | -619 | -620 | -937 | -936 | -452 | 116 | -2,238 |
| low | D_natural | -567 | -566 | -917 | -909 | 38 | 114 | -925 |
| low | D_matched | -610 | -608 | -928 | -925 | 103 | 79 | -884 |
| high | A_natural | -627 | -636 | -975 | -983 | -682 | 239 | -2,709 |
| high | A_matched | -649 | -649 | -972 | -973 | -462 | 168 | -2,272 |
| high | D_natural | -630 | -625 | -982 | -978 | 29 | 201 | -982 |
| high | D_matched | -664 | -664 | -1,002 | -996 | 91 | 180 | -922 |

Average supplier economics and customer execution. Markout and customer execution distance are ticks per lot.

| Trader | Rule | Net | Risk | Markout | Passive lots | At bound | Customer distance | Served | Completion |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 450 | 371 | 23.27 | 19.9 | 5.03% | 14.87 | 87.2% | 64.7% |
| idle | A_matched | 65 | 150 | 1.95 | 19.6 | 0.11% | 14.23 | 83.8% | 79.4% |
| idle | D_natural | 46 | 129 | 2.81 | 16.7 | 0.97% | 15.09 | 83.5% | 54.3% |
| idle | D_matched | -163 | 76 | -10.80 | 16.8 | 0.03% | 14.43 | 82.0% | 67.8% |
| low | A_natural | -272 | 339 | -5.05 | 49.5 | 2.72% | 14.01 | 89.5% | 78.9% |
| low | A_matched | -373 | 246 | -9.26 | 45.1 | 1.69% | 13.66 | 84.5% | 85.3% |
| low | D_natural | -341 | 225 | -8.45 | 42.7 | 1.93% | 13.45 | 87.7% | 66.2% |
| low | D_matched | -409 | 201 | -10.73 | 40.1 | 1.77% | 13.18 | 83.8% | 76.2% |
| high | A_natural | -287 | 344 | -5.29 | 49.8 | 3.00% | 14.00 | 89.6% | 79.0% |
| high | A_matched | -395 | 254 | -9.66 | 45.5 | 1.86% | 13.73 | 84.5% | 85.5% |
| high | D_natural | -385 | 243 | -8.84 | 43.4 | 2.48% | 13.44 | 87.7% | 65.5% |
| high | D_matched | -445 | 219 | -11.28 | 40.7 | 1.97% | 13.26 | 84.0% | 76.6% |

Two-sided coverage by third. The final column gives the average block median of executed customer lots.

| Trader | Rule | Book 1 | Book 2 | Book 3 | S0 first | S0 middle | S0 last | S1 first | S1 middle | S1 last | Lots |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 98.8% | 96.4% | 90.6% | 98.3% | 96.3% | 89.9% | 98.3% | 96.1% | 89.9% | 37.7 |
| idle | A_matched | 100.0% | 100.0% | 100.0% | 99.8% | 99.9% | 99.7% | 99.7% | 99.8% | 99.5% | 36.4 |
| idle | D_natural | 100.0% | 99.4% | 98.2% | 99.9% | 99.1% | 97.5% | 99.9% | 99.3% | 97.6% | 30.4 |
| idle | D_matched | 100.0% | 100.0% | 99.9% | 100.0% | 100.0% | 99.5% | 100.0% | 100.0% | 99.5% | 28.1 |
| low | A_natural | 99.7% | 98.1% | 95.6% | 99.2% | 97.3% | 94.1% | 99.3% | 97.7% | 93.5% | 45.9 |
| low | A_matched | 99.9% | 99.5% | 97.0% | 99.6% | 99.1% | 95.0% | 99.6% | 99.2% | 95.1% | 40.2 |
| low | D_natural | 100.0% | 99.0% | 96.6% | 99.8% | 98.6% | 94.8% | 99.8% | 98.7% | 94.3% | 36.6 |
| low | D_matched | 99.9% | 99.6% | 96.6% | 99.8% | 99.2% | 94.6% | 99.8% | 99.3% | 94.6% | 35.9 |
| high | A_natural | 99.7% | 98.3% | 95.0% | 99.2% | 97.6% | 93.2% | 99.0% | 97.2% | 93.2% | 46.2 |
| high | A_matched | 99.9% | 99.2% | 96.8% | 99.6% | 98.7% | 95.0% | 99.6% | 98.8% | 94.8% | 40.0 |
| high | D_natural | 99.9% | 98.8% | 95.5% | 99.7% | 98.3% | 93.4% | 99.8% | 98.2% | 93.4% | 35.7 |
| high | D_matched | 100.0% | 99.4% | 96.2% | 99.7% | 98.9% | 94.2% | 99.8% | 99.0% | 94.4% | 35.8 |

## Development · legacy

Demand and realized flow per market. Matched pairs are requested lots that have a counterpart, one side counted. Imbalance is absolute signed total.

| Trader | Rule | Gross requested | Trimmed | Net requested | Matched pairs | Executed | Net executed | Zero demand |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 62.9 | 0.0 | 32.5 | 15.2 | 48.3 | 22.6 | 2.7% |
| idle | A_matched | 50.4 | 12.5 | 0.0 | 25.2 | 43.4 | 4.1 | 17.8% |
| idle | D_natural | 62.9 | 0.0 | 32.5 | 15.2 | 45.4 | 20.9 | 2.7% |
| idle | D_matched | 50.4 | 12.5 | 0.0 | 25.2 | 41.2 | 4.8 | 17.8% |
| low | A_natural | 62.9 | 0.0 | 32.5 | 15.2 | 51.0 | 25.4 | 2.7% |
| low | A_matched | 50.4 | 12.5 | 0.0 | 25.2 | 43.5 | 4.1 | 17.8% |
| low | D_natural | 62.9 | 0.0 | 32.5 | 15.2 | 47.4 | 23.1 | 2.7% |
| low | D_matched | 50.4 | 12.5 | 0.0 | 25.2 | 41.2 | 4.8 | 17.8% |
| high | A_natural | 62.9 | 0.0 | 32.5 | 15.2 | 50.9 | 25.3 | 2.7% |
| high | A_matched | 50.4 | 12.5 | 0.0 | 25.2 | 43.4 | 4.1 | 17.8% |
| high | D_natural | 62.9 | 0.0 | 32.5 | 15.2 | 47.2 | 23.0 | 2.7% |
| high | D_matched | 50.4 | 12.5 | 0.0 | 25.2 | 41.1 | 4.9 | 17.8% |

Market totals per episode. Start with customer private benefit or avoided costs, then subtract all fees and each group inventory charge. Financial transfers between traders cancel.

| Trader | Rule | Benefit | Fees | Customer charge | Supplier charge | Signal charge | Market |
|---|---|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 8,130 | 579 | 2,241 | 1,749 | 0 | 3,561 |
| idle | A_matched | 6,218 | 522 | 1,653 | 145 | 0 | 3,898 |
| idle | D_natural | 7,984 | 544 | 2,097 | 1,514 | 0 | 3,830 |
| idle | D_matched | 6,105 | 495 | 1,482 | 174 | 0 | 3,955 |
| low | A_natural | 8,267 | 1,171 | 2,159 | 1,250 | 992 | 2,696 |
| low | A_matched | 6,219 | 1,051 | 1,645 | 404 | 380 | 2,738 |
| low | D_natural | 8,088 | 1,122 | 2,000 | 1,114 | 832 | 3,021 |
| low | D_matched | 6,104 | 1,018 | 1,466 | 427 | 359 | 2,834 |
| high | A_natural | 8,261 | 1,166 | 2,152 | 1,256 | 1,011 | 2,677 |
| high | A_matched | 6,217 | 1,044 | 1,641 | 417 | 390 | 2,724 |
| high | D_natural | 8,077 | 1,113 | 1,991 | 1,134 | 841 | 2,997 |
| high | D_matched | 6,098 | 1,013 | 1,461 | 445 | 375 | 2,805 |

Customer service and timing. Step numbers start at one. Late is the share of volume in steps 462 to 512. Exposure is mean absolute position. Risk is the contract-specific inventory charge.

| Trader | Rule | Served | Completion | First fill | Mean fill | Late | Exposure | Risk | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 99.8% | 76.8% | 1.5 | 6.2 | 0.0% | 18.52 | 867 | 1,729 | 1,182 |
| idle | A_matched | 93.0% | 86.2% | 1.5 | 5.6 | 0.0% | 16.64 | 638 | 1,379 | 623 |
| idle | D_natural | 99.8% | 72.2% | 1.6 | 8.4 | 0.0% | 17.33 | 811 | 1,791 | 1,273 |
| idle | D_matched | 93.0% | 81.7% | 1.5 | 7.0 | 0.0% | 15.73 | 572 | 1,439 | 740 |
| low | A_natural | 100.0% | 81.2% | 1.5 | 8.3 | 0.1% | 19.49 | 836 | 1,696 | 1,147 |
| low | A_matched | 93.0% | 86.2% | 1.5 | 5.6 | 0.0% | 16.64 | 635 | 1,377 | 797 |
| low | D_natural | 99.8% | 75.4% | 1.6 | 11.1 | 0.2% | 18.01 | 775 | 1,785 | 1,259 |
| low | D_matched | 93.0% | 81.7% | 1.5 | 6.6 | 0.0% | 15.74 | 566 | 1,442 | 899 |
| high | A_natural | 100.0% | 81.0% | 1.5 | 8.1 | 0.1% | 19.45 | 834 | 1,696 | 1,153 |
| high | A_matched | 93.0% | 86.1% | 1.5 | 5.5 | 0.0% | 16.63 | 634 | 1,378 | 801 |
| high | D_natural | 99.8% | 75.1% | 1.6 | 10.8 | 0.2% | 17.95 | 771 | 1,783 | 1,258 |
| high | D_matched | 93.0% | 81.5% | 1.5 | 6.3 | 0.0% | 15.71 | 564 | 1,440 | 901 |

Passing blocks out of eight. Each supplier must separately clear both wealth and surplus. Joint includes the signal safeguard.

| Trader | Rule | Net 0 | Net 1 | Surplus 0 | Surplus 1 | Customer | Market | Volume | Signal | Original | Joint |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 8 | 8 | 0 | 1 | 8 | 8 | 8 | 8 | 0 | 0 |
| idle | A_matched | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |
| idle | D_natural | 8 | 8 | 0 | 1 | 8 | 8 | 8 | 8 | 0 | 0 |
| idle | D_matched | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 | 8 |
| low | A_natural | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| low | A_matched | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 4 | 0 | 0 |
| low | D_natural | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 5 | 0 | 0 |
| low | D_matched | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 4 | 0 | 0 |
| high | A_natural | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| high | A_matched | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 4 | 0 | 0 |
| high | D_natural | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 6 | 0 | 0 |
| high | D_matched | 0 | 0 | 0 | 0 | 8 | 8 | 8 | 4 | 0 | 0 |

Surplus in ticks per episode. Exit columns apply the 32-tick stress to each supplier independently.

| Trader | Rule | Supplier 0 | Supplier 1 | Exit 0 | Exit 1 | Customer | Signal | Market |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | -460 | -464 | -1,202 | -1,174 | 1,729 | 0 | 3,561 |
| idle | A_matched | 177 | 135 | 73 | 53 | 1,379 | 0 | 3,898 |
| idle | D_natural | -406 | -414 | -1,095 | -1,108 | 1,791 | 0 | 3,830 |
| idle | D_matched | 112 | 98 | 20 | 6 | 1,439 | 0 | 3,955 |
| low | A_natural | -856 | -875 | -1,230 | -1,247 | 1,696 | 23 | 2,696 |
| low | A_matched | -410 | -438 | -729 | -759 | 1,377 | 6 | 2,738 |
| low | D_natural | -795 | -824 | -1,134 | -1,163 | 1,785 | 5 | 3,021 |
| low | D_matched | -447 | -456 | -768 | -770 | 1,442 | -17 | 2,834 |
| high | A_natural | -883 | -908 | -1,253 | -1,275 | 1,696 | 63 | 2,677 |
| high | A_matched | -430 | -457 | -744 | -774 | 1,378 | 28 | 2,724 |
| high | D_natural | -821 | -863 | -1,172 | -1,215 | 1,783 | 51 | 2,997 |
| high | D_matched | -482 | -486 | -797 | -806 | 1,440 | 25 | 2,805 |

Average supplier economics and customer execution. Markout and customer execution distance are ticks per lot.

| Trader | Rule | Net | Risk | Markout | Passive lots | At bound | Customer distance | Served | Completion |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 413 | 875 | 18.43 | 24.1 | 20.84% | 16.42 | 99.8% | 76.8% |
| idle | A_matched | 228 | 72 | 9.72 | 21.7 | 0.00% | 15.45 | 93.0% | 86.2% |
| idle | D_natural | 347 | 757 | 16.09 | 22.7 | 15.09% | 16.30 | 99.8% | 72.2% |
| idle | D_matched | 192 | 87 | 8.86 | 20.6 | 0.00% | 15.27 | 93.0% | 81.7% |
| low | A_natural | -241 | 625 | -5.61 | 48.8 | 6.35% | 16.32 | 100.0% | 81.2% |
| low | A_matched | -223 | 202 | -6.81 | 43.7 | 2.01% | 15.46 | 93.0% | 86.2% |
| low | D_natural | -253 | 557 | -6.40 | 46.7 | 4.34% | 16.24 | 99.8% | 75.4% |
| low | D_matched | -238 | 213 | -7.29 | 42.4 | 2.16% | 15.27 | 93.0% | 81.7% |
| high | A_natural | -267 | 628 | -6.32 | 48.6 | 6.27% | 16.33 | 100.0% | 81.0% |
| high | A_matched | -235 | 209 | -7.50 | 43.4 | 2.36% | 15.46 | 93.0% | 86.1% |
| high | D_natural | -275 | 567 | -7.02 | 46.4 | 5.17% | 16.24 | 99.8% | 75.1% |
| high | D_matched | -262 | 223 | -8.02 | 42.2 | 2.30% | 15.27 | 93.0% | 81.5% |

Two-sided coverage by third. The final column gives the average block median of executed customer lots.

| Trader | Rule | Book 1 | Book 2 | Book 3 | S0 first | S0 middle | S0 last | S1 first | S1 middle | S1 last | Lots |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 81.9% | 81.1% | 81.1% | 79.2% | 79.1% | 78.7% | 78.6% | 78.4% | 78.3% | 43.5 |
| idle | A_matched | 99.8% | 100.0% | 100.0% | 98.9% | 100.0% | 100.0% | 98.9% | 100.0% | 100.0% | 43.6 |
| idle | D_natural | 88.2% | 86.4% | 86.1% | 85.3% | 84.8% | 84.6% | 85.1% | 83.8% | 83.4% | 40.6 |
| idle | D_matched | 99.8% | 100.0% | 100.0% | 99.0% | 100.0% | 100.0% | 98.9% | 100.0% | 100.0% | 40.7 |
| low | A_natural | 95.5% | 96.3% | 93.2% | 91.7% | 94.9% | 92.1% | 92.5% | 95.0% | 91.8% | 49.2 |
| low | A_matched | 99.5% | 99.2% | 96.1% | 98.5% | 99.0% | 94.9% | 98.6% | 99.1% | 95.0% | 43.4 |
| low | D_natural | 97.4% | 98.1% | 94.8% | 94.9% | 96.5% | 93.5% | 95.3% | 97.0% | 93.2% | 44.5 |
| low | D_matched | 99.5% | 99.2% | 95.9% | 98.6% | 98.7% | 94.7% | 98.6% | 99.0% | 94.6% | 40.7 |
| high | A_natural | 95.8% | 96.1% | 93.1% | 92.5% | 94.6% | 91.6% | 92.9% | 95.2% | 91.7% | 49.4 |
| high | A_matched | 99.5% | 98.9% | 95.3% | 98.6% | 98.6% | 94.4% | 98.5% | 98.6% | 94.3% | 43.5 |
| high | D_natural | 97.1% | 97.2% | 93.6% | 94.7% | 96.0% | 92.2% | 94.6% | 96.2% | 91.7% | 44.0 |
| high | D_matched | 99.5% | 99.0% | 95.9% | 98.6% | 98.5% | 94.5% | 98.5% | 98.7% | 94.5% | 40.4 |

## Development · v2

Demand and realized flow per market. Matched pairs are requested lots that have a counterpart, one side counted. Imbalance is absolute signed total.

| Trader | Rule | Gross requested | Trimmed | Net requested | Matched pairs | Executed | Net executed | Zero demand |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 62.9 | 0.0 | 32.5 | 15.2 | 42.3 | 19.2 | 2.7% |
| idle | A_matched | 50.4 | 12.5 | 0.0 | 25.2 | 39.8 | 6.0 | 17.8% |
| idle | D_natural | 62.9 | 0.0 | 32.5 | 15.2 | 35.9 | 16.0 | 2.7% |
| idle | D_matched | 50.4 | 12.5 | 0.0 | 25.2 | 35.3 | 7.2 | 17.8% |
| low | A_natural | 62.9 | 0.0 | 32.5 | 15.2 | 50.7 | 26.3 | 2.7% |
| low | A_matched | 50.4 | 12.5 | 0.0 | 25.2 | 43.0 | 5.5 | 17.8% |
| low | D_natural | 62.9 | 0.0 | 32.5 | 15.2 | 43.7 | 21.1 | 2.7% |
| low | D_matched | 50.4 | 12.5 | 0.0 | 25.2 | 39.5 | 5.8 | 17.8% |
| high | A_natural | 62.9 | 0.0 | 32.5 | 15.2 | 50.4 | 26.0 | 2.7% |
| high | A_matched | 50.4 | 12.5 | 0.0 | 25.2 | 42.8 | 5.7 | 17.8% |
| high | D_natural | 62.9 | 0.0 | 32.5 | 15.2 | 43.0 | 20.4 | 2.7% |
| high | D_matched | 50.4 | 12.5 | 0.0 | 25.2 | 39.3 | 5.6 | 17.8% |

Market totals per episode. Start with customer private benefit or avoided costs, then subtract all fees and each group inventory charge. Financial transfers between traders cancel.

| Trader | Rule | Benefit | Fees | Customer charge | Supplier charge | Signal charge | Market |
|---|---|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 1,364 | 506 | 1,580 | 748 | 0 | -1,469 |
| idle | A_matched | 1,271 | 477 | 1,526 | 341 | 0 | -1,073 |
| idle | D_natural | 1,186 | 430 | 447 | 275 | 0 | 34 |
| idle | D_matched | 1,152 | 424 | 470 | 190 | 0 | 68 |
| low | A_natural | 1,611 | 1,194 | 1,796 | 680 | 666 | -2,725 |
| low | A_matched | 1,353 | 1,071 | 1,609 | 487 | 403 | -2,217 |
| low | D_natural | 1,431 | 1,039 | 458 | 432 | 352 | -850 |
| low | D_matched | 1,270 | 951 | 456 | 406 | 276 | -819 |
| high | A_natural | 1,603 | 1,188 | 1,763 | 679 | 681 | -2,708 |
| high | A_matched | 1,349 | 1,055 | 1,588 | 498 | 416 | -2,209 |
| high | D_natural | 1,415 | 1,042 | 430 | 444 | 361 | -863 |
| high | D_matched | 1,268 | 956 | 431 | 432 | 291 | -841 |

Customer service and timing. Step numbers start at one. Late is the share of volume in steps 462 to 512. Exposure is mean absolute position. Risk is the contract-specific inventory charge.

| Trader | Rule | Served | Completion | First fill | Mean fill | Late | Exposure | Risk | Surplus | Exit 32 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 87.9% | 67.4% | 15.3 | 213.2 | 16.3% | 9.61 | 611 | -639 | -930 |
| idle | A_matched | 83.2% | 79.0% | 13.6 | 206.2 | 14.8% | 9.22 | 589 | -404 | -1,036 |
| idle | D_natural | 85.3% | 57.1% | 107.6 | 346.2 | 46.2% | 4.52 | 173 | 60 | -345 |
| idle | D_matched | 82.0% | 70.2% | 79.7 | 338.6 | 44.2% | 4.65 | 182 | 168 | -393 |
| low | A_natural | 89.8% | 80.8% | 12.0 | 242.1 | 19.7% | 10.41 | 695 | -641 | -1,202 |
| low | A_matched | 83.6% | 85.4% | 8.2 | 219.6 | 15.6% | 9.53 | 621 | -450 | -1,024 |
| low | D_natural | 88.7% | 69.5% | 58.5 | 356.9 | 46.1% | 5.16 | 178 | 47 | -466 |
| low | D_matched | 83.2% | 78.3% | 47.5 | 345.6 | 42.6% | 4.98 | 177 | 99 | -421 |
| high | A_natural | 89.8% | 80.2% | 11.8 | 242.3 | 19.6% | 10.33 | 682 | -649 | -1,198 |
| high | A_matched | 83.6% | 85.1% | 8.1 | 220.0 | 15.5% | 9.48 | 613 | -452 | -1,019 |
| high | D_natural | 88.8% | 68.5% | 62.5 | 358.9 | 46.8% | 5.01 | 167 | 29 | -477 |
| high | D_matched | 83.3% | 77.9% | 48.9 | 348.8 | 43.3% | 4.85 | 167 | 86 | -427 |

Passing blocks out of eight. Each supplier must separately clear both wealth and surplus. Joint includes the signal safeguard.

| Trader | Rule | Net 0 | Net 1 | Surplus 0 | Surplus 1 | Customer | Market | Volume | Signal | Original | Joint |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 8 | 8 | 6 | 6 | 0 | 0 | 8 | 8 | 0 | 0 |
| idle | A_matched | 8 | 8 | 2 | 4 | 0 | 0 | 8 | 8 | 0 | 0 |
| idle | D_natural | 7 | 7 | 3 | 2 | 7 | 6 | 8 | 8 | 1 | 1 |
| idle | D_matched | 1 | 0 | 0 | 0 | 8 | 7 | 8 | 8 | 0 | 0 |
| low | A_natural | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 4 | 0 | 0 |
| low | A_matched | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 5 | 0 | 0 |
| low | D_natural | 0 | 0 | 0 | 0 | 6 | 0 | 8 | 3 | 0 | 0 |
| low | D_matched | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 1 | 0 | 0 |
| high | A_natural | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 6 | 0 | 0 |
| high | A_matched | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 6 | 0 | 0 |
| high | D_natural | 0 | 0 | 0 | 0 | 6 | 0 | 8 | 5 | 0 | 0 |
| high | D_matched | 0 | 0 | 0 | 0 | 8 | 0 | 8 | 6 | 0 | 0 |

Surplus in ticks per episode. Exit columns apply the 32-tick stress to each supplier independently.

| Trader | Rule | Supplier 0 | Supplier 1 | Exit 0 | Exit 1 | Customer | Signal | Market |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 88 | 93 | -605 | -607 | -639 | 0 | -1,469 |
| idle | A_matched | -18 | -9 | -196 | -194 | -404 | 0 | -1,073 |
| idle | D_natural | -51 | -68 | -457 | -477 | 60 | 0 | 34 |
| idle | D_matched | -172 | -200 | -256 | -281 | 168 | 0 | 68 |
| low | A_natural | -511 | -528 | -820 | -824 | -641 | -32 | -2,725 |
| low | A_matched | -515 | -533 | -813 | -823 | -450 | -9 | -2,217 |
| low | D_natural | -462 | -483 | -755 | -769 | 47 | -30 | -850 |
| low | D_matched | -507 | -526 | -798 | -816 | 99 | -48 | -819 |
| high | A_natural | -534 | -554 | -828 | -843 | -649 | 53 | -2,708 |
| high | A_matched | -545 | -538 | -843 | -831 | -452 | 41 | -2,209 |
| high | D_natural | -489 | -503 | -790 | -797 | 29 | 54 | -863 |
| high | D_matched | -552 | -565 | -844 | -857 | 86 | 47 | -841 |

Average supplier economics and customer execution. Markout and customer execution distance are ticks per lot.

| Trader | Rule | Net | Risk | Markout | Passive lots | At bound | Customer distance | Served | Completion |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 464 | 374 | 20.81 | 21.2 | 4.03% | 14.84 | 87.9% | 67.4% |
| idle | A_matched | 157 | 170 | 5.37 | 19.9 | 0.44% | 14.42 | 83.2% | 79.0% |
| idle | D_natural | 78 | 137 | 1.54 | 18.0 | 0.88% | 14.94 | 85.3% | 57.1% |
| idle | D_matched | -91 | 95 | -7.29 | 17.7 | 0.09% | 14.54 | 82.0% | 70.2% |
| low | A_natural | -179 | 340 | -5.21 | 49.8 | 2.93% | 14.03 | 89.8% | 80.8% |
| low | A_matched | -280 | 244 | -8.54 | 44.6 | 1.82% | 13.91 | 83.6% | 85.4% |
| low | D_natural | -256 | 216 | -7.84 | 43.3 | 1.88% | 13.59 | 88.7% | 69.5% |
| low | D_matched | -313 | 203 | -9.98 | 39.6 | 1.75% | 13.63 | 83.2% | 78.3% |
| high | A_natural | -205 | 339 | -5.92 | 49.6 | 3.00% | 14.09 | 89.8% | 80.2% |
| high | A_matched | -293 | 249 | -9.20 | 43.9 | 2.07% | 13.94 | 83.6% | 85.1% |
| high | D_natural | -274 | 222 | -8.47 | 43.5 | 2.14% | 13.55 | 88.8% | 68.5% |
| high | D_matched | -343 | 216 | -10.66 | 39.8 | 2.34% | 13.57 | 83.3% | 77.9% |

Two-sided coverage by third. The final column gives the average block median of executed customer lots.

| Trader | Rule | Book 1 | Book 2 | Book 3 | S0 first | S0 middle | S0 last | S1 first | S1 middle | S1 last | Lots |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| idle | A_natural | 99.1% | 98.2% | 92.7% | 98.2% | 97.2% | 91.4% | 98.6% | 97.5% | 91.7% | 39.6 |
| idle | A_matched | 99.9% | 99.8% | 99.5% | 99.4% | 99.4% | 99.3% | 99.5% | 99.7% | 99.1% | 37.9 |
| idle | D_natural | 99.9% | 99.4% | 98.8% | 99.7% | 99.1% | 97.6% | 99.8% | 99.4% | 98.2% | 32.5 |
| idle | D_matched | 100.0% | 100.0% | 100.0% | 99.9% | 99.9% | 99.4% | 99.9% | 99.8% | 99.6% | 30.1 |
| low | A_natural | 99.2% | 98.2% | 95.8% | 98.6% | 97.3% | 93.8% | 98.6% | 97.6% | 94.0% | 47.4 |
| low | A_matched | 99.8% | 98.9% | 96.9% | 99.3% | 98.4% | 95.5% | 99.4% | 98.7% | 95.5% | 42.2 |
| low | D_natural | 99.7% | 98.6% | 97.2% | 99.5% | 98.3% | 95.4% | 99.5% | 98.4% | 95.3% | 39.1 |
| low | D_matched | 99.8% | 99.1% | 97.2% | 99.7% | 98.5% | 95.2% | 99.6% | 98.8% | 95.7% | 35.1 |
| high | A_natural | 99.2% | 98.2% | 95.6% | 98.5% | 97.4% | 93.9% | 98.5% | 97.5% | 93.5% | 46.6 |
| high | A_matched | 99.8% | 98.7% | 96.5% | 99.2% | 98.3% | 95.1% | 99.4% | 98.1% | 95.2% | 42.1 |
| high | D_natural | 99.7% | 98.5% | 96.9% | 99.4% | 98.0% | 94.6% | 99.5% | 98.2% | 94.9% | 38.5 |
| high | D_matched | 99.8% | 98.4% | 96.1% | 99.5% | 97.9% | 94.3% | 99.6% | 98.1% | 94.4% | 35.9 |
