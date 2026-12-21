# V2 customer accounts

[Pooled accounts by benefit and quality](../../../runs/archive/research/Stage%201c%20informed/customer_groups.csv) | [Block accounts](../../../runs/archive/research/Stage%201c%20informed/customer_blocks.csv)

Each row includes every original target holder across 512 markets. Means in ticks per holder; required value per lot is break-even at the observed fills.

## Challenge

Customer economics and settlement.

| Flow / rule | Signal | Benefit | Execution | Fees | Revaluation | Risk | Surplus | Exit 16 | Exit 32 | 32 without benefit |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 446 | 71 | 109 | -10 | 164 | 92 | -268 | -338 | -784 |
| A_natural | filtered_low | 546 | 181 | 134 | 13 | 169 | 76 | -326 | -444 | -990 |
| A_natural | filtered_high | 537 | 201 | 131 | 10 | 159 | 56 | -334 | -451 | -988 |
| B_natural | filtered_low | 464 | 99 | 113 | -9 | 158 | 85 | -319 | -409 | -873 |
| B_natural | filtered_high | 466 | 109 | 113 | -10 | 155 | 79 | -312 | -402 | -868 |
| C_natural | filtered_low | 483 | 152 | 117 | 2 | 167 | 49 | -297 | -390 | -873 |
| C_natural | filtered_high | 478 | 149 | 116 | 2 | 164 | 50 | -292 | -383 | -861 |
| D_natural | filtered_low | 454 | 90 | 110 | -7 | 162 | 84 | -309 | -390 | -843 |
| D_natural | filtered_high | 453 | 95 | 110 | -7 | 159 | 80 | -318 | -397 | -850 |
| A_minimum | idle | 535 | -33 | 133 | -9 | 220 | 206 | -407 | -491 | -1,026 |
| A_minimum | filtered_low | 608 | 119 | 152 | -1 | 213 | 123 | -408 | -536 | -1,144 |
| A_minimum | filtered_high | 602 | 146 | 150 | -2 | 199 | 106 | -414 | -544 | -1,146 |
| B_minimum | filtered_low | 542 | -4 | 134 | -12 | 209 | 191 | -402 | -501 | -1,044 |
| B_minimum | filtered_high | 543 | 5 | 135 | -13 | 204 | 186 | -400 | -503 | -1,046 |
| C_minimum | filtered_low | 564 | 71 | 140 | -8 | 219 | 126 | -393 | -498 | -1,062 |
| C_minimum | filtered_high | 564 | 79 | 140 | -3 | 216 | 126 | -383 | -490 | -1,053 |
| D_minimum | filtered_low | 536 | -23 | 133 | -10 | 216 | 199 | -404 | -495 | -1,032 |
| D_minimum | filtered_high | 536 | -12 | 133 | -7 | 213 | 194 | -411 | -502 | -1,038 |
| A_coordinated | idle | 542 | -31 | 134 | -12 | 194 | 233 | -342 | -431 | -973 |
| A_coordinated | filtered_low | 607 | 126 | 151 | -10 | 187 | 132 | -385 | -514 | -1,121 |
| A_coordinated | filtered_high | 601 | 152 | 149 | -6 | 176 | 117 | -390 | -523 | -1,124 |
| B_coordinated | filtered_low | 550 | 1 | 135 | -8 | 184 | 222 | -337 | -440 | -990 |
| B_coordinated | filtered_high | 550 | 5 | 135 | -11 | 182 | 216 | -338 | -444 | -994 |
| C_coordinated | filtered_low | 568 | 75 | 141 | -5 | 192 | 155 | -347 | -455 | -1,024 |
| C_coordinated | filtered_high | 570 | 83 | 141 | -10 | 190 | 145 | -354 | -464 | -1,035 |
| D_coordinated | filtered_low | 542 | -18 | 134 | -12 | 189 | 225 | -344 | -438 | -980 |
| D_coordinated | filtered_high | 542 | -13 | 134 | -11 | 189 | 221 | -348 | -443 | -985 |
| A_independent | idle | 541 | -28 | 134 | -7 | 190 | 238 | -336 | -426 | -967 |
| A_independent | filtered_low | 606 | 128 | 151 | -10 | 185 | 132 | -391 | -519 | -1,126 |
| A_independent | filtered_high | 607 | 157 | 151 | -2 | 176 | 121 | -390 | -525 | -1,132 |
| D_independent | filtered_low | 542 | -14 | 134 | -11 | 187 | 224 | -339 | -434 | -976 |
| D_independent | filtered_high | 542 | -14 | 134 | -10 | 186 | 226 | -343 | -439 | -981 |
| A_customerA | idle | 532 | 425 | 133 | -9 | 617 | -652 | -863 | -960 | -1,492 |
| A_customerA | filtered_low | 630 | 443 | 160 | 12 | 718 | -677 | -1,089 | -1,237 | -1,867 |
| A_customerA | filtered_high | 629 | 459 | 159 | 10 | 706 | -685 | -1,083 | -1,233 | -1,862 |
| A_priorTrimmed | idle | 500 | 187 | 127 | -14 | 639 | -467 | -1,095 | -1,164 | -1,664 |

Participation and value tiers.

| Flow / rule | Signal | Service | Completion | Loss | Earned/lot | Required/lot | 12 | 24 | 32 | 48 | None | Low | High |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 85.8% | 54.2% | 46.2% | 32.7 | 25.9 | 4 | -16 | 94 | 295 | 55 | 92 | 169 |
| A_natural | filtered_low | 89.1% | 66.4% | 45.2% | 32.7 | 28.1 | 11 | -91 | 28 | 366 | -35 | 107 | 230 |
| A_natural | filtered_high | 89.2% | 65.1% | 45.6% | 32.7 | 29.3 | -19 | -106 | 17 | 345 | -36 | 69 | 216 |
| B_natural | filtered_low | 86.5% | 56.2% | 46.2% | 32.8 | 26.8 | -4 | -50 | 99 | 300 | 40 | 90 | 164 |
| B_natural | filtered_high | 86.8% | 56.3% | 47.3% | 32.9 | 27.3 | -9 | -54 | 80 | 308 | 36 | 78 | 170 |
| C_natural | filtered_low | 88.0% | 58.5% | 47.8% | 32.8 | 29.5 | 2 | -84 | -2 | 287 | -59 | 86 | 184 |
| C_natural | filtered_high | 88.1% | 58.0% | 47.2% | 32.7 | 29.3 | -4 | -82 | 11 | 286 | -50 | 80 | 189 |
| D_natural | filtered_low | 86.4% | 54.9% | 46.8% | 32.8 | 26.7 | -0 | -34 | 83 | 296 | 32 | 91 | 176 |
| D_natural | filtered_high | 86.3% | 54.7% | 46.6% | 32.8 | 27.0 | -1 | -33 | 75 | 289 | 29 | 87 | 171 |
| A_minimum | idle | 88.0% | 66.1% | 42.5% | 32.1 | 19.7 | -0 | 19 | 222 | 600 | 289 | 104 | 265 |
| A_minimum | filtered_low | 89.8% | 75.4% | 43.0% | 32.0 | 25.5 | 4 | -83 | 110 | 472 | 47 | 111 | 305 |
| A_minimum | filtered_high | 89.7% | 74.3% | 43.3% | 32.2 | 26.5 | -24 | -84 | 99 | 444 | 46 | 76 | 292 |
| B_minimum | filtered_low | 88.1% | 66.9% | 43.0% | 32.2 | 20.9 | -12 | -28 | 222 | 596 | 269 | 90 | 256 |
| B_minimum | filtered_high | 88.1% | 67.0% | 42.9% | 32.2 | 21.2 | -19 | -27 | 215 | 592 | 269 | 80 | 253 |
| C_minimum | filtered_low | 89.1% | 69.8% | 43.5% | 32.1 | 24.9 | -2 | -52 | 120 | 449 | 81 | 103 | 268 |
| C_minimum | filtered_high | 89.2% | 69.8% | 44.1% | 32.1 | 24.9 | -10 | -53 | 121 | 456 | 83 | 95 | 279 |
| D_minimum | filtered_low | 88.1% | 66.2% | 43.1% | 32.2 | 20.2 | -4 | -10 | 225 | 601 | 274 | 101 | 266 |
| D_minimum | filtered_high | 88.1% | 66.1% | 43.0% | 32.2 | 20.5 | -3 | -8 | 213 | 591 | 266 | 98 | 262 |
| A_coordinated | idle | 87.5% | 66.6% | 41.9% | 32.3 | 18.4 | 13 | 29 | 282 | 620 | 282 | 158 | 297 |
| A_coordinated | filtered_low | 89.8% | 75.1% | 42.8% | 32.1 | 25.1 | 0 | -66 | 146 | 460 | 61 | 119 | 306 |
| A_coordinated | filtered_high | 89.6% | 74.2% | 43.0% | 32.2 | 25.9 | -19 | -79 | 130 | 447 | 60 | 87 | 300 |
| B_coordinated | filtered_low | 87.7% | 67.3% | 41.4% | 32.4 | 19.3 | 9 | -0 | 269 | 626 | 264 | 151 | 295 |
| B_coordinated | filtered_high | 87.6% | 67.4% | 41.9% | 32.4 | 19.7 | 3 | -9 | 266 | 617 | 270 | 136 | 281 |
| C_coordinated | filtered_low | 89.2% | 70.2% | 43.0% | 32.2 | 23.4 | 5 | -26 | 178 | 473 | 101 | 143 | 290 |
| C_coordinated | filtered_high | 89.2% | 70.3% | 43.4% | 32.2 | 24.0 | -4 | -29 | 162 | 464 | 92 | 134 | 279 |
| D_coordinated | filtered_low | 87.6% | 66.6% | 41.9% | 32.3 | 18.9 | 4 | 5 | 287 | 616 | 272 | 154 | 286 |
| D_coordinated | filtered_high | 87.6% | 66.7% | 41.9% | 32.3 | 19.1 | 5 | 12 | 274 | 609 | 271 | 150 | 279 |
| A_independent | idle | 87.3% | 66.6% | 42.3% | 32.3 | 18.1 | 6 | 45 | 277 | 640 | 292 | 155 | 312 |
| A_independent | filtered_low | 89.6% | 75.2% | 42.8% | 32.0 | 25.1 | -8 | -75 | 154 | 467 | 57 | 112 | 327 |
| A_independent | filtered_high | 89.6% | 75.0% | 42.9% | 32.1 | 25.7 | -24 | -82 | 136 | 465 | 66 | 87 | 308 |
| D_independent | filtered_low | 87.4% | 66.7% | 42.2% | 32.2 | 18.9 | -12 | 21 | 271 | 633 | 281 | 144 | 289 |
| D_independent | filtered_high | 87.4% | 66.8% | 42.3% | 32.2 | 18.8 | -5 | 19 | 271 | 634 | 286 | 142 | 289 |
| A_customerA | idle | 87.7% | 66.1% | 58.7% | 32.0 | 71.2 | -466 | -400 | -924 | -812 | -509 | -1,078 | -3 |
| A_customerA | filtered_low | 89.7% | 79.4% | 59.1% | 31.5 | 65.4 | -556 | -660 | -802 | -689 | -303 | -1,321 | -13 |
| A_customerA | filtered_high | 89.9% | 79.1% | 59.2% | 31.6 | 65.9 | -560 | -653 | -825 | -700 | -310 | -1,329 | -23 |
| A_priorTrimmed | idle | 82.6% | 79.4% | 51.1% | 31.5 | 60.9 | -453 | -354 | -611 | -440 | -159 | -995 | 74 |

## Development

Customer economics and settlement.

| Flow / rule | Signal | Benefit | Execution | Fees | Revaluation | Risk | Surplus | Exit 16 | Exit 32 | 32 without benefit |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 419 | 75 | 103 | -8 | 165 | 67 | -253 | -316 | -735 |
| A_natural | filtered_low | 505 | 160 | 124 | 1 | 164 | 59 | -311 | -415 | -920 |
| A_natural | filtered_high | 504 | 190 | 123 | -3 | 153 | 34 | -330 | -437 | -941 |
| B_natural | filtered_low | 433 | 111 | 106 | -5 | 156 | 54 | -304 | -386 | -818 |
| B_natural | filtered_high | 435 | 123 | 106 | -6 | 153 | 47 | -312 | -395 | -830 |
| C_natural | filtered_low | 458 | 135 | 112 | -7 | 168 | 35 | -291 | -376 | -834 |
| C_natural | filtered_high | 455 | 143 | 111 | -6 | 165 | 30 | -297 | -384 | -839 |
| D_natural | filtered_low | 425 | 102 | 105 | -7 | 161 | 50 | -307 | -383 | -807 |
| D_natural | filtered_high | 423 | 105 | 104 | -7 | 160 | 46 | -311 | -386 | -809 |
| A_minimum | idle | 488 | -46 | 123 | 19 | 210 | 219 | -351 | -422 | -910 |
| A_minimum | filtered_low | 563 | 107 | 142 | 15 | 198 | 131 | -367 | -485 | -1,049 |
| A_minimum | filtered_high | 564 | 136 | 141 | 7 | 188 | 106 | -387 | -506 | -1,070 |
| B_minimum | filtered_low | 493 | -15 | 124 | 18 | 197 | 205 | -356 | -443 | -936 |
| B_minimum | filtered_high | 490 | -7 | 123 | 18 | 193 | 199 | -358 | -443 | -933 |
| C_minimum | filtered_low | 525 | 62 | 132 | 12 | 211 | 131 | -359 | -454 | -979 |
| C_minimum | filtered_high | 525 | 72 | 132 | 12 | 206 | 127 | -364 | -464 | -988 |
| D_minimum | filtered_low | 488 | -25 | 123 | 18 | 205 | 204 | -368 | -446 | -934 |
| D_minimum | filtered_high | 486 | -24 | 122 | 17 | 204 | 201 | -371 | -448 | -933 |
| A_coordinated | idle | 496 | -44 | 125 | 16 | 186 | 245 | -288 | -367 | -863 |
| A_coordinated | filtered_low | 564 | 114 | 142 | 13 | 178 | 142 | -350 | -465 | -1,028 |
| A_coordinated | filtered_high | 569 | 145 | 143 | 8 | 169 | 120 | -367 | -487 | -1,056 |
| B_coordinated | filtered_low | 503 | -9 | 126 | 21 | 175 | 232 | -295 | -385 | -888 |
| B_coordinated | filtered_high | 503 | -3 | 126 | 20 | 172 | 228 | -300 | -390 | -893 |
| C_coordinated | filtered_low | 531 | 69 | 134 | 10 | 186 | 152 | -325 | -425 | -956 |
| C_coordinated | filtered_high | 531 | 78 | 134 | 10 | 183 | 146 | -328 | -433 | -964 |
| D_coordinated | filtered_low | 499 | -21 | 126 | 17 | 181 | 231 | -300 | -387 | -886 |
| D_coordinated | filtered_high | 497 | -18 | 125 | 16 | 179 | 227 | -304 | -387 | -884 |
| A_independent | idle | 495 | -39 | 125 | 18 | 184 | 243 | -293 | -372 | -867 |
| A_independent | filtered_low | 564 | 116 | 142 | 16 | 177 | 145 | -348 | -464 | -1,028 |
| A_independent | filtered_high | 568 | 143 | 142 | 6 | 170 | 120 | -369 | -489 | -1,058 |
| D_independent | filtered_low | 499 | -21 | 126 | 15 | 180 | 229 | -302 | -389 | -888 |
| D_independent | filtered_high | 495 | -16 | 125 | 16 | 179 | 224 | -307 | -391 | -886 |
| A_customerA | idle | 499 | 414 | 127 | 0 | 576 | -617 | -813 | -905 | -1,404 |
| A_customerA | filtered_low | 590 | 409 | 151 | -0 | 668 | -637 | -1,029 | -1,165 | -1,754 |
| A_customerA | filtered_high | 590 | 428 | 150 | -6 | 658 | -652 | -1,027 | -1,165 | -1,755 |
| A_priorTrimmed | idle | 462 | 153 | 119 | 14 | 569 | -366 | -935 | -998 | -1,460 |

Participation and value tiers.

| Flow / rule | Signal | Service | Completion | Loss | Earned/lot | Required/lot | 12 | 24 | 32 | 48 | None | Low | High |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A_natural | idle | 83.0% | 52.8% | 45.7% | 32.3 | 27.2 | 23 | -24 | 46 | 233 | -27 | 114 | 161 |
| A_natural | filtered_low | 87.8% | 63.4% | 45.8% | 32.5 | 28.7 | 22 | -101 | -11 | 343 | -89 | 122 | 225 |
| A_natural | filtered_high | 88.0% | 63.1% | 46.1% | 32.5 | 30.3 | 0 | -133 | -47 | 333 | -88 | 67 | 203 |
| B_natural | filtered_low | 83.4% | 54.4% | 44.9% | 32.4 | 28.4 | 18 | -64 | 30 | 244 | -64 | 112 | 174 |
| B_natural | filtered_high | 83.4% | 54.4% | 45.5% | 32.6 | 29.1 | 21 | -69 | 14 | 231 | -73 | 106 | 167 |
| C_natural | filtered_low | 86.0% | 57.5% | 46.2% | 32.4 | 29.9 | 15 | -92 | -44 | 276 | -114 | 108 | 186 |
| C_natural | filtered_high | 85.8% | 57.1% | 46.3% | 32.5 | 30.4 | 8 | -94 | -46 | 266 | -111 | 97 | 175 |
| D_natural | filtered_low | 83.4% | 53.5% | 46.2% | 32.4 | 28.5 | 21 | -60 | 22 | 229 | -68 | 107 | 172 |
| D_natural | filtered_high | 83.2% | 53.2% | 45.9% | 32.4 | 28.9 | 21 | -64 | 22 | 214 | -78 | 108 | 170 |
| A_minimum | idle | 86.2% | 62.8% | 43.3% | 31.6 | 17.5 | 104 | -9 | 268 | 528 | 240 | 218 | 181 |
| A_minimum | filtered_low | 88.9% | 72.4% | 41.8% | 31.7 | 24.4 | 88 | -122 | 144 | 428 | -7 | 223 | 230 |
| A_minimum | filtered_high | 89.3% | 72.3% | 43.0% | 31.8 | 25.8 | 57 | -137 | 114 | 403 | -19 | 176 | 216 |
| B_minimum | filtered_low | 86.1% | 63.3% | 42.5% | 31.8 | 18.6 | 96 | -31 | 253 | 519 | 208 | 215 | 182 |
| B_minimum | filtered_high | 86.2% | 62.6% | 42.7% | 31.9 | 18.9 | 95 | -48 | 249 | 516 | 201 | 205 | 184 |
| C_minimum | filtered_low | 88.4% | 67.7% | 43.8% | 31.6 | 23.7 | 91 | -103 | 158 | 388 | 23 | 210 | 195 |
| C_minimum | filtered_high | 88.2% | 67.6% | 43.7% | 31.6 | 24.0 | 83 | -94 | 142 | 387 | 22 | 197 | 201 |
| D_minimum | filtered_low | 86.2% | 62.8% | 43.3% | 31.7 | 18.5 | 102 | -42 | 260 | 510 | 207 | 209 | 188 |
| D_minimum | filtered_high | 86.2% | 62.4% | 43.4% | 31.7 | 18.6 | 98 | -31 | 248 | 507 | 205 | 208 | 183 |
| A_coordinated | idle | 85.8% | 63.7% | 41.8% | 31.7 | 16.0 | 115 | 25 | 298 | 562 | 231 | 261 | 246 |
| A_coordinated | filtered_low | 89.0% | 72.4% | 41.4% | 31.7 | 23.7 | 71 | -102 | 179 | 436 | 9 | 222 | 254 |
| A_coordinated | filtered_high | 89.2% | 72.9% | 42.2% | 31.8 | 25.1 | 47 | -114 | 143 | 420 | -6 | 187 | 241 |
| B_coordinated | filtered_low | 85.8% | 64.3% | 40.6% | 31.9 | 17.2 | 94 | -2 | 290 | 565 | 201 | 251 | 256 |
| B_coordinated | filtered_high | 85.9% | 64.0% | 40.2% | 32.0 | 17.5 | 97 | -14 | 283 | 565 | 202 | 244 | 248 |
| C_coordinated | filtered_low | 88.0% | 68.4% | 41.7% | 31.6 | 22.6 | 85 | -69 | 184 | 422 | 38 | 227 | 235 |
| C_coordinated | filtered_high | 87.9% | 68.3% | 41.8% | 31.7 | 23.0 | 78 | -63 | 174 | 410 | 34 | 216 | 235 |
| D_coordinated | filtered_low | 86.1% | 64.0% | 42.0% | 31.8 | 17.1 | 103 | -4 | 288 | 554 | 205 | 250 | 244 |
| D_coordinated | filtered_high | 86.0% | 63.6% | 41.9% | 31.8 | 17.3 | 99 | -6 | 284 | 549 | 201 | 245 | 246 |
| A_independent | idle | 85.7% | 63.6% | 41.9% | 31.7 | 16.2 | 114 | 19 | 303 | 551 | 228 | 256 | 246 |
| A_independent | filtered_low | 88.9% | 72.4% | 42.9% | 31.8 | 23.6 | 72 | -91 | 184 | 431 | 9 | 230 | 254 |
| A_independent | filtered_high | 89.0% | 72.8% | 42.4% | 31.8 | 25.1 | 47 | -114 | 141 | 421 | -3 | 188 | 230 |
| D_independent | filtered_low | 85.8% | 64.0% | 41.8% | 31.8 | 17.2 | 103 | -5 | 296 | 538 | 207 | 245 | 242 |
| D_independent | filtered_high | 85.7% | 63.5% | 41.9% | 31.8 | 17.4 | 99 | -8 | 291 | 530 | 197 | 241 | 246 |
| A_customerA | idle | 86.1% | 64.5% | 57.9% | 31.6 | 70.5 | -406 | -475 | -856 | -736 | -496 | -1,070 | -56 |
| A_customerA | filtered_low | 89.0% | 76.9% | 61.0% | 31.3 | 65.1 | -465 | -694 | -821 | -572 | -315 | -1,315 | -67 |
| A_customerA | filtered_high | 89.3% | 76.8% | 61.1% | 31.3 | 65.9 | -482 | -708 | -844 | -576 | -330 | -1,340 | -63 |
| A_priorTrimmed | idle | 82.1% | 76.9% | 51.2% | 31.0 | 55.6 | -271 | -376 | -478 | -340 | -68 | -847 | -87 |
