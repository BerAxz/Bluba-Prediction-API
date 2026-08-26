from scripts.multiseed_statistical_iterations import run_multiseed


def test_multiseed_iteration_keeps_children_isolated_and_cleans_up():
    result = run_multiseed((271,), cases_count=16, days=60)
    iteration = result["iterations"][0]

    assert iteration["split"]["overlap"] == 0
    assert iteration["calibration"]["applied"] is True
    assert iteration["calibration"]["slope"] > 0
    assert iteration["bootstrap_estimators"] > 0
    assert 0 <= iteration["test_calibrated_selected_threshold"]["roc_auc"] <= 1
    assert iteration["test_cluster_bootstrap_95"]["roc_auc"]["replicates"] > 0
    assert iteration["longitudinal_snapshots"]["last_mean_history_depth"] > (
        iteration["longitudinal_snapshots"]["first_mean_history_depth"]
    )
