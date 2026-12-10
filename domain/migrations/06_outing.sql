CREATE TABLE IF NOT EXISTS activity_sessions (
    activity TEXT PRIMARY KEY,
    selection TEXT NOT NULL,
    begin INTEGER NOT NULL,
    end INTEGER NOT NULL CHECK(end>begin)
);
CREATE TABLE IF NOT EXISTS activity_roster (
    activity TEXT NOT NULL REFERENCES activity_sessions(activity),
    facility TEXT NOT NULL REFERENCES facilities(facility),
    PRIMARY KEY(activity, facility)
);

CREATE INDEX IF NOT EXISTS openings_by_begin ON openings(state,begin,end,facility);
CREATE INDEX IF NOT EXISTS openings_by_end ON openings(state,end,begin,facility);
CREATE INDEX IF NOT EXISTS closures_by_facility ON closures(facility,begin,end);
