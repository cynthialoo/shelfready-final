"""Checks of the statistics helpers against known values."""
import math

from eval.stats import (bradley_terry, fleiss_kappa, krippendorff_alpha_nominal, sign_test, spearman, sus_score,
                        wilson, bootstrap_ci)


def test_wilson_known_value():
    lo, hi = wilson(8, 10)
    assert math.isclose(lo, 0.4902, abs_tol=1e-3) and math.isclose(hi, 0.9433, abs_tol=1e-3)


def test_sign_test():
    assert sign_test([0] * 10, [1] * 10)["p"] < 0.01
    assert sign_test([0, 1], [1, 0])["p"] == 1.0


def test_bradley_terry_orders_by_wins():
    pairs = [("a", "b")] * 8 + [("b", "a")] * 2 + [("b", "c")] * 7 + [("c", "b")] * 3 + [("a", "c")] * 9 + [("c", "a")]
    bt = bradley_terry(pairs)
    assert bt["a"] > bt["b"] > bt["c"] and math.isclose(sum(bt.values()), 1)


def test_fleiss_kappa_wikipedia_example():
    table = [[0, 0, 0, 0, 14], [0, 2, 6, 4, 2], [0, 0, 3, 5, 6], [0, 3, 9, 2, 0], [2, 2, 8, 1, 1],
             [7, 7, 0, 0, 0], [3, 2, 6, 3, 0], [2, 5, 3, 2, 2], [6, 5, 2, 1, 0], [0, 2, 2, 3, 7]]
    assert math.isclose(fleiss_kappa(table), 0.210, abs_tol=1e-3)


def test_alpha_perfect_agreement():
    assert krippendorff_alpha_nominal({"1": ["l", "l"], "2": ["r", "r"], "3": ["l", "l"]}) == 1.0


def test_spearman_and_sus():
    assert math.isclose(spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
    assert sus_score([5, 1] * 5) == 100 and sus_score([3] * 10) == 50


def test_cluster_bootstrap_counts_clusters():
    r = bootstrap_ci([1, 1, 1, 0], groups=["a", "a", "a", "b"], n_boot=200)
    assert r["clusters"] == 2 and r["n"] == 4


def test_homogeneity_overlap_helpers():
    from eval.exp_homogeneity import copy_share, longest_run
    src = ["Solid wood frame with a soft linen cover and easy assembly"]
    assert copy_share("solid wood frame with a soft linen cover", src) == 1.0
    assert copy_share("a red metal lamp for the desk at home", src) == 0.0
    assert longest_run("our sofa has a solid wood frame with a soft cushion", src) == 6
    assert longest_run("nothing shared here", []) == 0
