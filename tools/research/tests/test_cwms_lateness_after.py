"""The after-scoring check counts re-entered values, and only those."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import cwms_lateness_after as after  # noqa: E402

H = 3_600_000


def test_only_values_in_both_reads_with_a_later_entry_time_count():
    a = [[0, 5.0, H], [H, 6.0, 2 * H], [2 * H, None, None]]
    b = [[0, 5.0, 9 * H], [H, 6.0, 2 * H], [2 * H, 7.0, 9 * H]]
    assert after.reentered(a, b) == {"shared": 2, "reentered": 1, "valueChanged": 0}


def test_a_changed_value_is_reported():
    assert after.reentered([[0, 5.0, H]], [[0, 5.5, 2 * H]])["valueChanged"] == 1


def test_newest_skips_empty_values():
    assert after.newest([[0, 1.0, 2 * H], [H, 2.0, 4 * H], [2 * H, None, None]]) == {"stampMs": H, "entryDelayHours": 3.0}
