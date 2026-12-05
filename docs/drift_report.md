# Drift check

Reference: 47,933 labeled training rows (snapshots 2010-06-01 to 2011-09-01).
Scored now: 3,471 customers at snapshot 2011-12-10.

PSI below 0.1 is stable, 0.1 to 0.25 is a moderate shift, above 0.25 is a major shift. typical_month and max_month are the median and maximum PSI between consecutive training snapshots.

| feature | psi | status | typical_month | max_month | mean_train | mean_now | missing_train | missing_now |
|---|---|---|---|---|---|---|---|---|
| tenure_days | 0.997 | MAJOR | 0.272 | 0.39 | 248.75 | 435.39 | 0.0 | 0.0 |
| recency_to_gap_ratio | 0.248 | moderate | 0.023 | 0.642 | 1.39 | 0.89 | 0.266 | 0.141 |
| orders_all | 0.199 | moderate | 0.006 | 0.021 | 4.96 | 7.85 | 0.0 | 0.0 |
| spend_all | 0.132 | moderate | 0.004 | 0.018 | 2611.63 | 4255.93 | 0.0 | 0.0 |
| distinct_products | 0.131 | moderate | 0.004 | 0.008 | 75.65 | 111.29 | 0.0 | 0.0 |
| recency_days | 0.131 | moderate | 0.065 | 1.127 | 65.69 | 49.36 | 0.0 | 0.0 |
| orders_90d | 0.119 | moderate | 0.008 | 0.094 | 1.29 | 1.71 | 0.0 | 0.0 |
| avg_gap_days | 0.109 | moderate | 0.004 | 0.019 | 79.66 | 111.17 | 0.266 | 0.141 |
| has_gap | 0.1 | ok | 0.003 | 0.009 | 0.73 | 0.86 | 0.0 | 0.0 |
| orders_30d | 0.076 | ok | 0.011 | 0.219 | 0.43 | 0.7 | 0.0 | 0.0 |
| cancel_invoices | 0.034 | ok | 0.001 | 0.007 | 1.27 | 1.87 | 0.0 | 0.0 |
| cancelled_value | 0.021 | ok | 0.001 | 0.006 | 78.95 | 153.32 | 0.0 | 0.0 |
| avg_order_value | 0.008 | ok | 0.001 | 0.003 | 423.73 | 443.55 | 0.0 | 0.0 |
| spend_180d | 0.008 | ok | 0.003 | 0.005 | 1291.3 | 1496.54 | 0.0 | 0.0 |
| orders_180d | 0.007 | ok | 0.001 | 0.004 | 2.55 | 2.73 | 0.0 | 0.0 |
| is_uk | 0.002 | ok | 0.0 | 0.001 | 0.92 | 0.9 | 0.0 | 0.0 |

Caveat: the training data has only one December (2010), so seasonal shifts in the scoring snapshot are still possible. A feature is only a concern if its PSI is well above max_month.
