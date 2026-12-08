from aristotle_api.solanaos import eligible_for_recheck

def record():
    return {"run": {"status": "COMPLETE", "has_verdict": True},
            "billing_stop": False,
            "properties": [{"name": "conservation", "status": "PROVED"}]}

def test_exact_complete_manifest():
    assert eligible_for_recheck(record(), ["conservation"])

def test_partial_never_passes():
    r = record()
    r["run"]["status"] = "OUT_OF_BUDGET"
    assert not eligible_for_recheck(r, ["conservation"])

def test_unknown_missing_duplicate_and_refuted_fail():
    r = record()
    assert not eligible_for_recheck(r, [])
    assert not eligible_for_recheck(r, ["other"])
    assert not eligible_for_recheck(r, ["conservation", "conservation"])
    r["properties"][0]["status"] = "REFUTED"
    assert not eligible_for_recheck(r, ["conservation"])

def test_billing_stop_and_missing_verdict_fail():
    r = record()
    r["billing_stop"] = True
    assert not eligible_for_recheck(r, ["conservation"])
    r = record()
    del r["run"]["has_verdict"]
    assert not eligible_for_recheck(r, ["conservation"])
