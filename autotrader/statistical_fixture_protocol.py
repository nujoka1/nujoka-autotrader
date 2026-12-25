"""Frozen AT-R007 synthetic controls. Not a market research acceptance protocol."""
import hashlib
import json


def specification():
    # New synthetic-only fixtures; none of these values replace existing market
    # strategy parameters, cost assumptions or qualification thresholds.
    return {
        "protocol":"statistical_fixture_v1",
        "synthetic_only":True,
        "episodes":72,
        "episode_ids":"one_based_1_through_72",
        "rng":"python_random_getrandbits_and_randrange_separate_fixed_streams",
        "generator_seed":20261221,
        "randomization_seed":20261222,
        "bootstrap_seed":20261223,
        "train_episodes":16,
        "purge_episodes":2,
        "test_episodes":12,
        "embargo_episodes":2,
        "fold_rule":"last_train_eligible_before_purge_excluding_all_preceding_embargo_slots",
        "bootstrap_block_episodes":4,
        "bootstrap_draws":1024,
        "bootstrap_lower_percentile":5,
        "randomization_draws":1023,
        "family_alpha_numerator":1,
        "family_alpha_denominator":20,
        "candidate_order":["cash","uninformed","planted"],
        "comparisons":["uninformed:baseline","uninformed:stress",
                       "planted:baseline","planted:stress"],
        "intent":{"ms":0,"stop_points":20,"target_points":20},
        "mid_points":110000,
        "ticks":[[0,0],[100,0],[200,0],[300,0],[400,40],[600,70],
                 [800,90],[1000,110],[6000,110]],
        "scenarios":{
            "baseline":{"spread_points":2,"costs":{"latency_ms":100,
                        "slippage_points":2,"commission_points":3,
                        "max_spread_points":30,"entry_expiry_ms":5000}},
            "stress":{"spread_points":12,"costs":{"latency_ms":300,
                      "slippage_points":5,"commission_points":8,
                      "max_spread_points":30,"entry_expiry_ms":5000},
                      "blocked_every":7,"blocked_spread_points":40,
                      "drop_quote_every":5,"drop_quote_ms":400,
                      "truncate_every":11,"truncate_after_ms":600,
                      "blocked_precedence":"keep_full_path_for_expiry"},
        },
        "score":"marked_points_including_open_exposure_and_zero_trade_episodes",
        "inference":"conditional_direction_coin_flip_randomization_plus_one_bonferroni",
        "bootstrap":"nonoverlapping_blocks_within_test_folds_resampled_with_replacement",
        "positive_control":"planted_feature_generated_before_perfectly_predictable_fixture_path",
        "selection":"earlier_train_only_on_baseline_marked_points_tie_cash_then_uninformed",
        "selection_inference":"descriptive_only",
        "detection_rule":"positive_marked_total_and_bonferroni_p_at_most_alpha_and_positive_bootstrap_lower_total",
        "controls_expectation":"neither_uninformed_comparison_detected_both_planted_comparisons_detected",
        "research_accepted":False,
        "trading_authorized":False,
    }


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")


def protocol_sha256():
    return hashlib.sha256(canonical(specification())).hexdigest()
