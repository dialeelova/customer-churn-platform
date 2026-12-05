# Drift notes

Scoring snapshot: 2011-12-10 (3,471 customers). Reference: the 47,933 labeled training rows (16 monthly snapshots, 2010-06-01 to 2011-09-01). The full PSI table is in [drift_report.md](drift_report.md). Reproduce with `py -W ignore -m src.models.drift_check` and `py -W ignore -m src.models.drift_sensitivity`. PSI below 0.10 is stable, 0.10 to 0.25 moderate, above 0.25 major.

## What the checks show

The scoring snapshot is compared with three references: all training rows, the newest labeled snapshot (2011-09-01, 2,768 customers) and the same season one year earlier (2010-12-01, 3,465 customers).

- **Against all training rows**, `tenure_days` shows a major shift (PSI 0.997) and seven features a moderate one (0.11 to 0.25).
- **Lifetime counters track the age of the customer base.** `tenure_days`, `orders_all`, `spend_all`, `distinct_products`, `avg_gap_days` and `has_gap` are close to the newest snapshot (PSI 0.002 to 0.031, except tenure at 0.549) but differ from Dec 2010 (0.100 to 0.282, tenure 1.978). This is consistent with a customer base that is a year older.
- **Recent-activity features track the season.** `orders_30d` (0.119), `orders_90d` (0.119), `recency_days` (0.158) and `recency_to_gap_ratio` (0.214) are flagged against Sep 2011 but stable against Dec 2010 (0.002, 0.007, 0.061 and 0.030). Early December follows the Oct-Nov peak, so this looks like timing, not a change in behavior.
- **Everything else is stable against every reference** (PSI below 0.06): `orders_180d`, `spend_180d`, `avg_order_value`, `cancel_invoices`, `cancelled_value` and `is_uk`.

## The tenure feature

`tenure_days` grows with the calendar. The data starts in Dec 2009, so tenure at the newest labeled snapshot cannot exceed 639 days. 1,122 of the 3,471 scored customers (32%) are above that, and 1,561 (45%) are above the training 95th percentile (546 days). Capping tenure at 639 days changes the risk ranking very little: rank correlation 0.9998, 99.1% overlap in the top 10% of scores, mean score change -0.0022.

## Limits

- PSI shows that inputs changed, not that accuracy dropped. The 90-day outcome of the 2011-12-10 snapshot ends after the data does, so accuracy on it cannot be measured.
- The same-season comparison rests on one December (2010). There is no earlier year to compare it with.
- The tenure cap tests one feature, and only for the logistic regression used for scoring.

## What to do

Keep using the score for ranking. Rerun both checks after each retraining or new data load. If tenure keeps growing past the training range, retrain on newer snapshots or consider dropping `tenure_days`, which would need a new walk-forward evaluation.