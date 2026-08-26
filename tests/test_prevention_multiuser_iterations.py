from scripts.prevention_scenarios import run_prevention_scenarios


def test_multiuser_prevention_iterations_are_consistent():
    result = run_prevention_scenarios()
    checks = result["checks"]

    assert checks["users_tested"] == 4
    assert checks["iterations_per_user"] == 3
    assert checks["predictions_created"] == checks["predictions_persisted"] == 12
    assert checks["all_probabilities_in_range"] is True
    assert checks["all_confidences_in_range"] is True
    assert checks["all_wallet_scores_consistent"] is True
    assert checks["all_changes_comparable"] is True
    assert checks["all_have_explanations"] is True
    assert checks["all_tag_counts_point_in_time"] is True
