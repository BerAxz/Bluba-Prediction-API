from scripts.longitudinal_prevention_scenarios import run_longitudinal_scenarios


def test_longitudinal_children_are_held_out_and_monthly_iterations_are_consistent():
    result = run_longitudinal_scenarios()
    configuration = result["configuration"]
    checks = result["checks"]

    assert configuration["training_children"] == 24
    assert configuration["heldout_children"] == 8
    assert configuration["train_test_overlap"] == 0
    assert checks["monthly_predictions_created"] == checks["monthly_predictions_persisted"] == 24
    assert checks["all_probabilities_in_range"] is True
    assert checks["all_confidences_in_range"] is True
    assert checks["all_history_depths_increased"] is True
    assert checks["all_have_explanations"] is True
    assert checks["all_tag_counts_point_in_time"] is True
    assert 0 <= result["heldout_validation"]["with_tags"]["roc_auc"] <= 1
