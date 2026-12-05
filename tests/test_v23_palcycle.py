"""v23 A5: palette cycling stays O(1) a frame on a long held look (no recursion back to change point 0, no
rebuild after the 4096-entry trim) and gives the same colours as building every change point from 0."""

import random
import time

from dmx_suite.palcycle import Cycler

PAL = [{"red": 1.0}, {"green": 1.0}, {"blue": 1.0}, {"red": 1.0, "green": 1.0}, {"blue": 1.0, "red": 1.0}]


def cycler(slots, effect="rainbow", **s):
    return Cycler({"palette": PAL, "slots": slots, **s}, effect, "test")


def ref_sets(cy, upto):
    """The untrimmed reference: every index set from 0, the pre-v23 rules, no window."""
    out = [cy._next_in_order(None)]
    for j in range(1, upto):
        prev = out[-1]
        rng = random.Random(f"{cy.seed}|{j}")
        if rng.random() * 100 < float(cy.s["random_pct"]):
            out.append(cy._random(rng, prev))
        elif cy.s["cycle"]:
            out.append(cy._next_in_order(prev))
        else:
            out.append(prev)
    return out


def ref_orders(cy, upto):
    out = [list(range(cy.n))]
    for j in range(1, upto):
        prev = out[-1]
        rng = random.Random(f"{cy.seed}|order|{j}")
        if rng.random() * 100 >= float(cy.s["random_pct"]):
            out.append(prev)
            continue
        nxt = prev
        for _ in range(20):
            o = list(range(cy.n))
            rng.shuffle(o)
            if o != prev:
                nxt = o
                break
        out.append(nxt)
    return out


def per_call_ms(fn, ks):
    t0 = time.perf_counter()
    for k in ks:
        fn(k)
    return (time.perf_counter() - t0) * 1000 / len(ks)


def test_whole_palette_order_at_k_5000_no_recursion_and_fast():
    cy = cycler({"colours": "list"}, random_pct=50)
    for k in range(5001):  # the scene player walks k up a frame at a time
        cy.colours(k)
    assert per_call_ms(cy.colours, [5000] * 200 + list(range(5001, 5201))) < 1.0
    cold = cycler({"colours": "list"}, random_pct=50)
    cold.colours(5000)  # a cold jump straight to k=5000 (a long look resumed): no RecursionError


def test_index_sets_past_the_trim_line_up_with_k_and_stay_fast():
    cy = cycler({"colour": "c1", "background": "c2"}, effect="pulse", random_pct=50)
    ref = ref_sets(cy, 9000)
    got = [cy.indices(k) for k in range(9000)]
    assert got == ref  # past 4096 too: the index is k - base
    assert per_call_ms(cy.indices, [8999] * 200 + list(range(9000, 9200))) < 1.0
    assert cy.indices(8999 - 100) == ref[8899]  # crossfade looks one back: still in the window


def test_same_result_as_untrimmed_reference_below_4096():
    cy = cycler({"colours": "list"}, random_pct=50)
    ref = ref_orders(cy, 4096)
    assert [cy._order(k) for k in range(4096)] == ref
    cy2 = cycler({"colour": "c1", "background": "c2"}, effect="pulse", random_pct=50)
    assert [cy2.indices(k) for k in range(4096)] == ref_sets(cy2, 4096)


def test_going_back_before_the_window_rebuilds_the_same():
    cy = cycler({"colours": "list"}, random_pct=50)
    late = cy._order(6000)
    early = cy._order(10)  # before the kept window: rebuilt from 0
    fresh = cycler({"colours": "list"}, random_pct=50)
    assert early == fresh._order(10) and cy._order(6000) == late
