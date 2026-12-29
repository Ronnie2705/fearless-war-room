# Win-probability model

## Method

The model estimates the chance that the blue-side team wins, using three leak-free features from `features.py`: Elo difference, champion-strength difference, and the difference in pocket picks (all blue minus red). Elo starts at 1500 and updates after each eligible game with K=32. Champion win rates are shrunk toward 50% with 20 pseudo-games, and a pocket pick is a champion the player used at most once in the preceding 180 days.

The final model is a `StandardScaler` followed by logistic regression (`C=0.05`, `max_iter=1000`), fit on all eligible games. `python model\train.py` saves that fit, 200 game-resampled bootstrap refits, current team Elo, champion win/game counts, and each player's recent champion history to `.cache/winprob.joblib`. The model artifact and all input evidence remain local and ignored by Git.

For an unfinished draft, unpicked slots have zero champion strength and the league-average pocket-pick share. A selected champion's strength uses its league win rate with the same 20-game prior; the player's recent champion history determines whether it is a pocket pick. Picks are matched to the current roster by player ID and inferred role. If the role cannot be matched to exactly one current player, the pocket component uses the league average rather than assuming a player's history.

The estimate range is the 10th–90th percentile across the 200 bootstrap refits. It describes model uncertainty, not a guarantee. The trained model retains its fitted blue-side intercept, so swapping sides reverses blue-minus-red feature contributions but does not force the two team probabilities to sum to exactly 100%.

## Walk-forward results

Each month of 2026 is evaluated using only earlier games for training.

| Model | Accuracy | Log loss | Brier score | AUC |
| --- | ---: | ---: | ---: | ---: |
| Blue-side base rate | 0.551 | 0.6896 | 0.2482 | 0.5120 |
| Elo only | 0.641 | 0.6557 | 0.2297 | 0.6625 |
| Draft only | 0.604 | 0.6720 | 0.2396 | 0.6181 |
| Elo + draft | 0.650 | 0.6523 | 0.2283 | 0.6682 |

The Elo + draft result is rounded from 0.6498 accuracy. The plotted calibration compares average estimates with actual blue-side win rates in probability bins.

![Calibration of the Elo + draft estimate](calibration.png)

## Limits

- The walk-forward test contains 454 games. These results are evidence about this sample, not a guarantee for future matches.
- Adding draft features improves accuracy by about 0.9 percentage points over team strength alone (0.650 versus 0.641), which is within the margin of error; the draft adjustment should be read as a small estimate.
- Player roles are inferred from game data and may be wrong. Role-based histories are left neutral when the current player cannot be identified unambiguously.
- Champion histories and current rosters reflect the supplied GRID data snapshot and its 180-day lookback; changes after that snapshot are not represented until the model is retrained.