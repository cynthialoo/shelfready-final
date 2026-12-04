# Freeze run (dev) Sun Nov 22 16:17:46 EST 2026

| step | result folder |
|---|---|
| copy (zero_shot / facts_norag / full) | eval/results/copy_20261122-160202 |
| checker | eval/results/checker_20261122-160936 |
| retry | eval/results/retry_20261122-161258 |
| homogeneity | eval/results/homogeneity_20261122-161305 |
| extraction | eval/results/extraction_20261122-161321 |
| shopper2 | eval/results/shopper2_20261122-161326 |
| uniqueness2 | eval/results/uniqueness2_20261122-161336 |

Judge reports: eval/results/freeze_dev_20261122-1601/judge_dev_model_only.md eval/results/freeze_dev_20261122-1601/judge_dev.md 

## timing (seconds)
step,exit_code,seconds
00_tests,0,6
01_judge_dev,0,1
02_judge_dev_with_rules,0,0
03_copy,0,453
03b_checker,0,203
03c_retry,0,6
04_homogeneity,0,17
05_extraction,0,5
06_shopper,0,10
07_uniqueness,0,250
