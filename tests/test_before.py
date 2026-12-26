from caller import before
from caller.agent import Brief, Item, Question


def brief():
    return Brief(want="PG room", area="Ameerpet", budget=6000, per="month", place_type="pg",
                 must_include=[Item("food", "Food", {"en-IN": "food"})],
                 questions=[Question("Deposit", "amount", {}), Question("AC", "yes_no", {}), Question("Notice period", "text", {})])


def row(pid, **kw):
    base = dict(place=dict(id=pid, name=pid), kind="practice", round=0, available=True, amount=6500, amount_text="₹6,500 a month",
                to_compare=6500, covers_all=True, firm=True, answers={}, usual=[], other_charges="none", charges_clear=True, changed=[], moments={}, outcome="price agreed")
    return base | kw


def test_tea_carries_its_line():
    r = row("p1", answers={"Deposit": "₹10,000"}, moments={"answer:Deposit": dict(value=["10000"], n=5, round=0)})
    p = before.place(brief(), r, [r])
    assert p["tea"][0] == dict(label="Deposit", text="₹10,000", line=dict(round=0, place="p1", n=5))


def test_changed_becomes_a_leaf_with_both_lines_and_leaves_tea():
    r = row("p1", answers={"Deposit": "₹15,000"}, changed=[dict(what="Deposit", before="₹10,000", after="₹15,000", n_before=3, n_after=9, r_before=0, r_after=0)])
    p = before.place(brief(), r, [r])
    leaf = p["leaves"][0]
    assert leaf["rule"] == "changed" and leaf["why"] == "First said ₹10,000, later ₹15,000."
    assert [l["n"] for l in leaf["lines"]] == [3, 9]
    assert "deposit" in leaf["test"].lower()
    assert not any(t["label"] == "Deposit" for t in p["tea"])


def test_unanswered_is_nobody_said_never_a_leaf():
    r = row("p1")
    p = before.place(brief(), r, [r])
    assert {n["label"] for n in p["nobody"]} >= {"Deposit", "AC", "Notice period"}
    assert not p["leaves"]


def test_extra_without_amount_and_not_firm():
    r = row("p1", other_charges="electricity extra", charges_clear=False, firm=False, moments={"price:6500": dict(value=[], n=7)})
    rules = [l["rule"] for l in before.place(brief(), r, [r])["leaves"]]
    assert rules == ["extra_no_amount", "not_firm"]


def test_unlike_others_needs_three_same_kind_answers():
    odd = row("p1", answers={"AC": "No"})
    two = [odd, row("p2", answers={"AC": "Yes"}), row("p3", answers={"AC": "Yes"})]
    assert not before.place(brief(), odd, two)["leaves"]
    three = two + [row("p4", answers={"AC": "Yes, in all rooms"})]
    leaf = before.place(brief(), odd, three)["leaves"][0]
    assert leaf["rule"] == "unlike_others" and leaf["why"] == "The others said yes."
    mixed = two + [row("p4", answers={"AC": "Only in one room"})]
    assert not before.place(brief(), odd, mixed)["leaves"]


def test_page_sees_at_most_two_and_skips_with_fact_reasons():
    rows = [row("a"), row("b", to_compare=6600), row("c", to_compare=6700), row("d", amount=None, to_compare=None, outcome="they hung up"),
            row("e", available=False, instead="next month", amount=None, to_compare=None)]
    p = before.page(brief(), rows)
    assert p["see"] == ["a", "b"] and p["mode"] == "go" and p["practice"]
    why = {s["id"]: s["why"] for s in p["skip"]}
    assert why == {"c": "Costs more", "d": "Hung up before a price", "e": "Can't, offered next month"}


def test_none_worth_the_trip():
    p = before.page(brief(), [row("a", amount=None, to_compare=None)])
    assert p["see"] == []


def test_page_never_holds_the_private_numbers():
    b = brief()
    b.limit = 7123
    assert "7123" not in repr(before.page(b, [row("a")]))


def test_repair_is_book():
    b = Brief(want="geyser repair", area="Kukatpally", per="visit")
    assert before.page(b, [])["mode"] == "book"


def test_a_question_back_is_not_tea():
    r = row("p1", answers={"Notice period": "when will you come"})
    p = before.place(brief(), r, [r])
    assert not any(t["label"] == "Notice period" for t in p["tea"]) and "Notice period" in {n["label"] for n in p["nobody"]}


def test_skip_says_hung_up_and_not_fixed():
    assert before.skip_reason(row("a", outcome="they hung up", firm=False)) == "Hung up before agreeing"
    assert before.skip_reason(row("a", firm=False, outcome="price not fixed")) == "Price not fixed"


def test_what_you_need_is_tea_when_covered():
    r = row("p1", covers=["food"], moments={"item:food": dict(value=[], n=4)})
    assert before.place(brief(), r, [r])["tea"][0] == dict(label="Food", text="Included", line=dict(round=0, place="p1", n=4))


def test_practice_never_beats_a_real_place():
    rows = [row("p1", amount=5000, to_compare=5000), row("r1", kind="person", amount=6500, to_compare=6500)]
    p = before.page(brief(), rows)
    assert p["see"] == ["r1"] and not p["practice"]
    assert {s["id"]: s["why"] for s in p["skip"]} == {"p1": "Practice call, not compared"}


def test_over_the_limit_is_not_recommended_and_the_limit_is_not_said():
    b = brief(); b.limit = 7000
    p = before.page(b, [row("a", amount=9500, to_compare=9500)])
    assert p["see"] == [] and p["skip"] == [dict(id="a", why="Costs too much for you")]
    assert "7000" not in repr(p) and "7,000" not in repr(p)


def test_a_no_to_the_main_question_is_skipped():
    p = before.page(brief(), [row("a", suits=False), row("b", to_compare=6600)])
    assert p["see"] == ["b"] and p["skip"] == [dict(id="a", why="Said no to what you asked")]
