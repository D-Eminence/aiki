from aiki.services import store


def test_an_initial_is_not_taken_for_a_first_name():
    assert store.called("D Eminence") == "D Eminence"
    assert store.called("A. B. Cole") == "A. B. Cole"
    assert store.called("Kemi Ade") == "Kemi"
    assert store.called("  ") == "My"
