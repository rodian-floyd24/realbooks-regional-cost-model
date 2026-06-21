# BLS Labor-Index Coverage (observed vs imputed)

Rows whose (category, metro) OEWS wage is available use an *observed* labor index; rows without a metro/ZIP or a suppressed wage fall back to the neutral index (*imputed*). Folds match the ablation's GroupKFold by `project_id`.

## By category

| item_category    |   rows |   observed |   imputed |   pct_observed |
|:-----------------|-------:|-----------:|----------:|---------------:|
| drywall_install  |    282 |        189 |        93 |           67   |
| flooring_install |    260 |        185 |        75 |           71.2 |
| hvac_replacement |    282 |        205 |        77 |           72.7 |
| painting         |    267 |        188 |        79 |           70.4 |
| plumbing_repair  |    284 |        197 |        87 |           69.4 |

## By metro

| metro                               |   rows |   observed |   imputed |   pct_observed |
|:------------------------------------|-------:|-----------:|----------:|---------------:|
| (no metro / no ZIP)                 |    411 |          0 |       411 |              0 |
| North Port-Sarasota-Bradenton, FL   |    714 |        714 |         0 |            100 |
| Tampa-St. Petersburg-Clearwater, FL |    250 |        250 |         0 |            100 |

## By fold

|   fold |   rows |   observed |   imputed |   pct_observed |
|-------:|-------:|-----------:|----------:|---------------:|
|      0 |    275 |        188 |        87 |           68.4 |
|      1 |    275 |        201 |        74 |           73.1 |
|      2 |    275 |        201 |        74 |           73.1 |
|      3 |    275 |        194 |        81 |           70.5 |
|      4 |    275 |        180 |        95 |           65.5 |
