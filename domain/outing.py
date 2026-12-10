"""出游名单与场次：半小时整段开放的公厕，以及发给团员后的固定集合时间。"""
from re import fullmatch

from domain.inputs import fail, integer, rows, text

MAX_SESSIONS = 20
CAPACITY = 1000
PROOF_LIMIT = 100
PROBE = 1024
REPLAYABLE = frozenset({"issue-activity-roster"})

SELECTION = r"(?:session[-_\s]?)?(\d+)"


def _slots(body):
    raw = body.get("sessions")
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_SESSIONS:
        fail(
            f"sessions requires one to {MAX_SESSIONS} half-hour slots",
            400,
            "invalid_input",
        )
    spans = []
    for item in raw:
        if not isinstance(item, dict):
            fail("Each session requires begin and end minute offsets", 400, "invalid_input")
        begin = integer(item, "begin")
        end = integer(item, "end")
        if begin >= end:
            fail("Session end must follow its start", 400, "slot_range")
        spans.append((begin, end))
    return spans


def label(index):
    return f"session-{index + 1}"


def _selection(body, count):
    raw = body.get("selection")
    if raw is None:
        return None
    if not isinstance(raw, str):
        fail("selection requires a listed session", 400, "invalid_input")
    match = fullmatch(SELECTION, raw.strip())
    index = int(match.group(1)) - 1 if match else -1
    if not 0 <= index < count:
        fail("selection must name one of the supplied sessions", 400, "selection")
    return index


def _edge(conn, index, condition, params):
    """Bound how much of one index edge a window walk would cover."""
    return conn.execute(
        "SELECT count(*) FROM (SELECT 1 FROM openings INDEXED BY %s "
        "WHERE state='announced' AND %s LIMIT %d)" % (index, condition, PROBE + 1),
        params,
    ).fetchone()[0]


def roster(conn, begin, end):
    """Facilities registered, not suspended and open for every minute of [begin, end).

    Notices on other dates pile up before or after the window, so the walk uses
    whichever covering-index edge holds less of that pile. A facility is listed
    once no matter how many notices overlap, and a notice ending exactly at the
    window end still counts.
    """
    suspended = {
        item["facility"]
        for item in rows(
            conn,
            "SELECT DISTINCT facility FROM closures WHERE begin<? AND end>?",
            (end, begin),
        )
    }
    if _edge(conn, "openings_by_begin", "begin<?", (end,)) <= _edge(
        conn, "openings_by_end", "end>?", (begin,)
    ):
        walked = (
            "SELECT facility,begin,end FROM openings INDEXED BY openings_by_begin "
            "WHERE state='announced' AND begin<=? AND end>=?"
        )
    else:
        walked = (
            "SELECT facility,begin,end FROM openings INDEXED BY openings_by_end "
            "WHERE state='announced' AND begin<=? AND end>=?"
        )
    windows = {}
    for facility, start, finish in conn.execute(walked, (end, begin)):
        if facility not in suspended:
            windows.setdefault(facility, []).append((start, finish))

    chosen = []
    for facility in sorted(windows):
        reach = begin
        for start, finish in sorted(windows[facility]):
            if start > reach:
                break
            if finish > reach:
                reach = min(finish, end)
            if reach == end:
                break
        if reach >= end:
            chosen.append(facility)
    if not chosen:
        return []
    places = {}
    for first in range(0, len(chosen), 500):
        group = chosen[first:first + 500]
        for place in conn.execute(
            "SELECT f.facility,f.block,f.alias,b.district FROM facilities f "
            "JOIN walk_blocks b ON b.block=f.block "
            "WHERE f.state='managed' AND f.facility IN (%s)"
            % ",".join("?" * len(group)),
            group,
        ):
            places[place["facility"]] = place
    return [
        {
            "facility": name,
            "block": places[name]["block"],
            "alias": places[name]["alias"],
            "district": places[name]["district"],
        }
        for name in chosen
        if name in places
    ]


def session(conn, index, begin, end):
    places = roster(conn, begin, end)
    districts = {}
    for place in places:
        districts[place["district"]] = districts.get(place["district"], 0) + 1
    return {
        "label": label(index),
        "begin": begin,
        "end": end,
        "count": len(places),
        "districts": {name: districts[name] for name in sorted(districts)},
        "facilities": places[:CAPACITY],
        "truncated": len(places) > CAPACITY,
        "reason": "matched" if places else "no_facility",
    }


def choose(sessions):
    """The map settles on the slot with the most usable places, then the widest reach."""
    return min(
        range(len(sessions)),
        key=lambda index: (
            -sessions[index]["count"],
            -len(sessions[index]["districts"]),
            sessions[index]["begin"],
            index,
        ),
    )


def facility_rosters(conn, body, role):
    sessions = [
        session(conn, index, begin, end)
        for index, (begin, end) in enumerate(_slots(body))
    ]
    picked = choose(sessions)
    return {
        "sessions": sessions,
        "labels": [item["label"] for item in sessions],
        "selected": sessions[picked]["label"],
        "reason": sessions[picked]["reason"],
    }


def nearby_hours(conn, body, role):
    begin = integer(body, "begin")
    end = integer(body, "end")
    if begin >= end:
        fail("Specify a positive query period", 400, "slot_range")
    result = session(conn, 0, begin, end)
    return {
        "records": result["facilities"],
        "count": result["count"],
        "districts": result["districts"],
        "truncated": result["truncated"],
        "reason": result["reason"],
    }


def _stored(conn, activity):
    item = conn.execute(
        "SELECT activity,selection,begin,end FROM activity_sessions WHERE activity=?",
        (activity,),
    ).fetchone()
    if item is None:
        return None
    return {
        **dict(item),
        "names": [
            row["facility"]
            for row in conn.execute(
                "SELECT facility FROM activity_roster WHERE activity=? ORDER BY facility",
                (activity,),
            )
        ],
    }


def _issued(conn, stored):
    current = {place["facility"]: place for place in roster(conn, stored["begin"], stored["end"])}
    names = [name for name in stored["names"] if name in current]
    districts = {}
    for name in names:
        district = current[name]["district"]
        districts[district] = districts.get(district, 0) + 1
    return {
        "activity": stored["activity"],
        "selected": stored["selection"],
        "begin": stored["begin"],
        "end": stored["end"],
        "count": len(names),
        "districts": {name: districts[name] for name in sorted(districts)},
        "names": names[:PROOF_LIMIT],
        "truncated": len(names) > PROOF_LIMIT,
        "reason": "matched" if names else "no_facility",
    }


def activity_rosters(conn, body, role):
    activity = text(body, "activity")
    stored = _stored(conn, activity)
    if not stored:
        fail("Unknown activity reference", 404, "missing_record")
    return _issued(conn, stored)


def issue_activity_roster(conn, body, role):
    activity = text(body, "activity")
    spans = _slots(body)
    index = _selection(body, len(spans))

    stored = _stored(conn, activity)
    if stored:
        # The meeting time sent to the group is not renegotiated here.
        if index is not None and label(index) != stored["selection"]:
            fail("The session already issued for this activity", 409, "activity_locked")
        return _issued(conn, stored)

    sessions = [
        session(conn, ordinal, begin, end)
        for ordinal, (begin, end) in enumerate(spans)
    ]
    picked = choose(sessions) if index is None else index
    chosen = sessions[picked]
    if not chosen["count"]:
        fail("The chosen session has no fully open facility", 409, "no_facility")

    conn.execute(
        "INSERT INTO activity_sessions(activity,selection,begin,end) VALUES(?,?,?,?)",
        (activity, chosen["label"], chosen["begin"], chosen["end"]),
    )
    conn.executemany(
        "INSERT INTO activity_roster(activity,facility) VALUES(?,?)",
        [(activity, place["facility"]) for place in chosen["facilities"]],
    )
    return _issued(conn, _stored(conn, activity))
