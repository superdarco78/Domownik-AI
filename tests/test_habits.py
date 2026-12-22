from datetime import datetime, timedelta
from custom_components.domownik.habits import find_habits

def test_finds_evening_habit():
    base = datetime(2026, 12, 7, 22, 25)
    ev = [("closed", base + timedelta(days=d, minutes=(d % 3) * 5)) for d in range(14) if d not in (3, 9)]
    ev += [("open", base.replace(hour=7) + timedelta(days=d, minutes=d * 7)) for d in range(14)]
    h = find_habits({"cover.sypialnia": ev}, 14)
    closed = [x for x in h if x["target"] == "closed"]
    assert closed and closed[0]["at"] in ("22:30", "22:25", "22:35")
    assert closed[0]["service"] == "cover.close_cover"

def test_random_is_not_habit():
    base = datetime(2026, 12, 7, 0, 0)
    ev = [("on", base + timedelta(days=d, hours=(d * 5) % 24)) for d in range(14)]
    assert find_habits({"light.kuchnia": ev}, 14) == []
