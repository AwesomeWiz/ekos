from tide_oracle.compare import canonically_equal, compare_documents, differences


def test_key_order_is_irrelevant_but_list_order_and_types_matter():
    assert canonically_equal({"a": 1, "b": [1, 2]}, {"b": [1, 2], "a": 1})
    assert not canonically_equal([1, 2], [2, 1])
    assert not canonically_equal({"count": 1}, {"count": True})
    assert not canonically_equal({"rows": []}, {"rows": None})


def test_differences_locate_the_divergence():
    ours = {"result": {"status": "exact", "rows": [{"owner_id": "a", "witnesses": [["t", "f", "1", "s", "1"]]}]}}
    theirs = {"result": {"status": "exact", "rows": [{"owner_id": "a", "witnesses": [["t", "f", "2", "s", "1"]]}]}}
    found = differences("c1", ours, theirs)
    assert [(d.path, d.ours, d.theirs) for d in found] == [("$.result.rows[0].witnesses[0][2]", "1", "2")]


def test_length_mismatch_is_reported_at_the_list():
    found = differences("c1", {"rows": [1]}, {"rows": [1, 2]})
    assert [(d.path, d.ours, d.theirs) for d in found] == [("$.rows", [1], [1, 2])]


def test_document_comparison_reports_missing_and_extra_checkpoints():
    found = compare_documents({"a": 1, "b": 2}, {"b": 2, "c": 3})
    assert [(d.checkpoint_id, d.ours, d.theirs) for d in found] == [("a", 1, "<absent>"), ("c", "<absent>", 3)]
    assert compare_documents({"a": {"x": 1}}, {"a": {"x": 1}}) == []
