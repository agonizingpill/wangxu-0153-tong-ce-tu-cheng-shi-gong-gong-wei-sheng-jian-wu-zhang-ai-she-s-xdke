"""The roster itself must stay quick when the store holds notices from many other dates."""
from time import perf_counter

from domain.outing import facility_rosters
from runtime.storage import connect, transaction
from tests.base import ScenarioCase

NOTICES = 200
DATES = 500
QUERIES = 40
BUDGET = 0.006


class RosterLoadTests(ScenarioCase):
    def setUp(self):
        super().setUp()
        with transaction(self.db) as conn:
            conn.execute("INSERT INTO walk_blocks VALUES('roster','central',5,5,2,1,'reachable')")
            conn.execute(
                "INSERT INTO facilities VALUES('HALL','roster','hall',95,0.05,'all_gender',1,'managed')"
            )
            conn.execute(
                "INSERT INTO openings(opening,facility,begin,end,source) "
                "VALUES('hall','HALL',900,930,'municipal-office')"
            )
            conn.execute("INSERT INTO walk_blocks VALUES('archive','central',6,6,1,1,'reachable')")
            conn.executemany(
                "INSERT INTO facilities VALUES(?, 'archive', ?, 95, 0.05, 'all_gender', 1, 'managed')",
                [(f'WC{place}', f'alias {place}') for place in range(NOTICES)],
            )
            conn.executemany(
                "INSERT INTO openings(opening,facility,begin,end,source) VALUES(?,?,?,?,?)",
                [
                    (f'notice-{place}-{date}', f'WC{place}', 2000 + date * 60 + place,
                     2030 + date * 60 + place, 'archive')
                    for place in range(NOTICES)
                    for date in range(DATES)
                ],
            )
            self.total = conn.execute("SELECT count(*) FROM openings").fetchone()[0]

    def timings(self, work):
        readings = []
        for _ in range(QUERIES):
            started = perf_counter()
            work()
            readings.append(perf_counter() - started)
        readings.sort()
        return readings

    def test_roster_answers_well_under_the_limit_with_100k_notices(self):
        self.assertGreaterEqual(self.total, 100_000)
        body = {
            'sessions': [
                {'begin': 900, 'end': 915},
                {'begin': 915, 'end': 930},
            ]
        }
        with connect(self.db) as conn:
            result = facility_rosters(conn, body, 'viewer')
            self.assertEqual([item['count'] for item in result['sessions']], [1, 1])
            readings = self.timings(lambda: facility_rosters(conn, body, 'viewer'))
        # Forty reads, ranked short to long: the 38th must stay under the budget.
        self.assertLess(readings[QUERIES - 3], BUDGET, f"38th read {readings[QUERIES - 3]:.4f}s")

    def test_other_dates_never_enter_the_list(self):
        response = self.call('nearby-hours', {'begin': 900, 'end': 930}, role='viewer')
        self.assertEqual(response['count'], 1)
        self.assertEqual(response['districts'], {'central': 1})
        self.assertEqual([item['facility'] for item in response['records']], ['HALL'])
