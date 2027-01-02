"""What an answer's card is drawn from: what the question was read as (shown
before the answer), the figure spread out for a chart, and the exact search,
all kept with the answer so the card is the same when the chat is opened
again - "this month" would mean another month by then."""
from datetime import date, timedelta
from types import SimpleNamespace


from app.api import llm
from app.llm import ask as asking
from app.llm.router import LLMRouter
from app.repositories.chat import ChatRepository

NOTHING = dict(categories=[], exclude_categories=[], transaction_type="ANY", range_type="all_time", range_n=1, aggregation="sum", keyword="")


def query(**changes):
    parsed = {**NOTHING, **changes}
    return asking.Query(categories=parsed["categories"], exclude_categories=parsed["exclude_categories"],
                        transaction_type=parsed["transaction_type"] if parsed["transaction_type"] != "ANY" else None,
                        range_type=parsed["range_type"], range_n=parsed["range_n"], aggregation=parsed["aggregation"],
                        keyword=parsed["keyword"], range_defaulted=False, aggregation_defaulted=False)


def row(day, amount):
    return SimpleNamespace(date=day, amount=amount)


def test_chips_say_what_will_be_looked_for():
    assert asking._chips(query(transaction_type="Expense", categories=["Food"], range_type="last_month")) == \
        ["Spending", "Food", "last month", "total"]
    assert asking._chips(query(exclude_categories=["Rent"], keyword="zomato", range_type="last_n_days", range_n=3, aggregation="count")) == \
        ["Income and spending", "not Rent", '"zomato"', "the last 3 days", "how many"]


def test_a_month_or_less_goes_by_day_with_empty_days_as_nothing():
    start = date(2026, 12, 1)
    result = asking.Result(start, start + timedelta(days=4), "", [row(start, 100.0), row(start, 50.0), row(start + timedelta(days=3), 20.0)], 170.0)
    chart = asking._chart(query(), result)
    assert chart["by"] == "day"
    assert [p["value"] for p in chart["points"]] == [150.0, 0.0, 0.0, 20.0, 0.0]
    assert asking._chart(query(aggregation="count"), result)["points"][0]["value"] == 2.0


def test_longer_goes_by_month_across_a_new_year_and_all_time_uses_the_rows_own_dates():
    rows = [row(date(2026, 11, 5), 10.0), row(date(2027, 1, 9), 30.0), row(date(2027, 1, 20), 10.0)]
    chart = asking._chart(query(aggregation="avg"), asking.Result(None, None, "", rows, 0.0))
    assert chart == {"by": "month", "points": [{"key": "2026-11", "value": 10.0}, {"key": "2026-12", "value": 0.0},
                                              {"key": "2027-01", "value": 20.0}]}


def test_a_breakdown_goes_by_category_and_one_bar_is_no_chart():
    result = asking.Result(None, None, "", [], 0.0, [{"category": "Food", "total": 90.0}, {"category": "Rent", "total": 50.0}])
    assert asking._chart(query(aggregation="breakdown"), result) == {
        "by": "category", "points": [{"key": "Food", "value": 90.0}, {"key": "Rent", "value": 50.0}]}
    one_day = asking.Result(date(2027, 1, 1), date(2027, 1, 1), "", [row(date(2027, 1, 1), 5.0)], 5.0)
    assert asking._chart(query(), one_day) is None


def test_the_card_is_kept_with_the_answer_and_comes_back_with_the_chat(session, monkeypatch):
    from app.imports.demo_data import seed_demo_data
    seed_demo_data(session)
    monkeypatch.setattr(LLMRouter, "ready", lambda self, task: True)
    monkeypatch.setattr(asking.llm_router, "complete_json", lambda *a, **k: {**NOTHING, "keyword": "zomato", "range_type": "this_year"})
    monkeypatch.setattr(asking.llm_router, "complete_stream", lambda *a, **k: iter([]))
    events = list(asking.steps(session, "zomato this year", None, stream=True))
    understood = next(e for e in events if e["step"] == "understood")
    assert understood["chips"] == ["Income and spending", "All categories", '"zomato"', "this year", "total"]
    found, done = next(e for e in events if e["step"] == "found"), events[-1]
    assert found["search"]["from"] == date(date.today().year, 1, 1).isoformat() and found["search"]["keyword"] == "zomato"

    [message] = llm.list_chat_messages(done["thread_id"], session)
    kept = ChatRepository(session).list_messages(done["thread_id"])[0].found
    assert kept["plain"] == found["plain"] and kept["search"] == found["search"] and kept["chart"] == found["chart"]
    assert "rows" not in kept  # the card opens them on the Transactions page
    assert message.found == kept


def test_an_answer_from_before_has_no_card(session):
    chat = ChatRepository(session)
    thread = chat.create_thread()
    chat.add_message(thread.id, "q", "a")
    session.commit()
    assert chat.list_messages(thread.id)[0].found is None


def test_a_range_running_past_today_stops_at_today(monkeypatch):
    class Today(date):
        @classmethod
        def today(cls):
            return cls(2027, 3, 10)
    monkeypatch.setattr(asking, "date", Today)
    year = asking.Result(date(2027, 1, 1), date(2027, 12, 31), "", [row(date(2027, 1, 5), 10.0), row(date(2027, 3, 2), 5.0)], 15.0)
    assert [p["key"] for p in asking._chart(query(range_type="this_year"), year)["points"]] == ["2027-01", "2027-02", "2027-03"]
