# Freeze run (test) Tue Dec  1 02:24:41 EST 2026

| step | result folder |
|---|---|
| copy (zero_shot / facts_norag / full) | eval/results/copy_20261130-211042 |
| checker | eval/results/checker_20261130-224719 |
| retry | eval/results/retry_20261130-232204 |
| homogeneity | eval/results/homogeneity_20261130-232233 |
| extraction | eval/results/extraction_20261130-232853 |
| shopper2 | eval/results/shopper2_20261130-233454 |
| uniqueness2 | eval/results/uniqueness2_20261201-010336 |

Judge reports: eval/results/freeze_test_20261130-2110/judge_category_holdout_model_only.md eval/results/freeze_test_20261130-2110/judge_category_holdout.md eval/results/freeze_test_20261130-2110/judge_holdout_model_only.md eval/results/freeze_test_20261130-2110/judge_holdout.md 

## timing (seconds)
step,exit_code,seconds
00_tests,0,5
01_judge_holdout,0,0
02_judge_holdout_with_rules,0,0
01_judge_category_holdout,0,0
02_judge_category_holdout_with_rules,0,0
03_copy,0,5798
03b_checker,0,2085
03c_retry,0,29
04_homogeneity,0,380
05_extraction,0,361
06_shopper,0,5322
07_uniqueness,0,4865
