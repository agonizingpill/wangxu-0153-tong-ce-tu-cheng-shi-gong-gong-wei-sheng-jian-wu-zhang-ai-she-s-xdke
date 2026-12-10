from tests.base import ScenarioCase

EARLY = {'begin': 0, 'end': 30}
LATE = {'begin': 30, 'end': 60}


class RosterTests(ScenarioCase):
    def setUp(self):
        super().setUp()
        self.early = 'east'
        self.late = 'west'
        self.call('register-block', {'block': self.early, 'district': 'east', 'x': 1, 'y': 1, 'accessible_paths': 2}, role='admin')
        self.call('register-block', {'block': self.late, 'district': 'west', 'x': 2, 'y': 2, 'accessible_paths': 2}, role='admin')
        for name, block in (('E1', self.early), ('E2', self.early), ('E3', self.late), ('W1', self.late), ('W2', self.late)):
            self.call('register-facility', {'facility': name, 'block': block, 'alias': name, 'door': 95, 'slope': 0.05, 'room': 'all_gender'})
        for name in ('E1', 'E2', 'E3', 'W1'):
            self.call('announce-opening', {'opening': 'open-' + name, 'facility': name, 'begin': 0, 'end': 60, 'source': 'municipal-office'})
        self.call('announce-opening', {'opening': 'open-W2', 'facility': 'W2', 'begin': 0, 'end': 30, 'source': 'municipal-office'})

    def test_early_slot_lists_only_fully_open_facilities(self):
        response = self.call('facility-rosters', {'sessions': [EARLY]}, role='viewer')
        self.assertEqual(response['sessions'][0]['count'], 5)
        self.assertEqual(response['sessions'][0]['districts'], {'east': 2, 'west': 3})
        self.assertEqual([item['facility'] for item in response['sessions'][0]['facilities']], ['E1', 'E2', 'E3', 'W1', 'W2'])

    def test_a_pause_is_not_a_full_opening(self):
        self.call('close-interval', {'closure': 'shut', 'facility': 'E2', 'begin': 10, 'end': 11, 'reason': 'repair'})
        response = self.call('facility-rosters', {'sessions': [EARLY]}, role='viewer')
        names = [item['facility'] for item in response['sessions'][0]['facilities']]
        self.assertNotIn('E2', names)
        self.assertEqual(len(names), 4)

    def test_suspended_facility_leaves_the_roster(self):
        self.call('close-interval', {'closure': 'shut', 'facility': 'W1', 'begin': 0, 'end': 60, 'reason': 'flood'})
        response = self.call('facility-rosters', {'sessions': [EARLY]}, role='viewer')
        names = [item['facility'] for item in response['sessions'][0]['facilities']]
        self.assertEqual(names, ['E1', 'E2', 'E3', 'W2'])

    def test_announced_numbers_do_not_move_one_off_the_list(self):
        self.call('cancel-opening', {'opening': 'open-E2', 'revision': 1}, role='admin')
        response = self.call('facility-rosters', {'sessions': [EARLY]}, role='viewer')
        self.assertNotIn('E2', [item['facility'] for item in response['sessions'][0]['facilities']])

    def test_two_slots_share_labels(self):
        response = self.call('facility-rosters', {'sessions': [EARLY, {'begin': 30, 'end': 60}]}, role='viewer')
        self.assertEqual(response['labels'], ['session-1', 'session-2'])
        self.assertEqual(response['sessions'][1]['count'], 5)
        names = [item['facility'] for item in response['sessions'][1]['facilities']]
        self.assertNotIn('W2', names)

    def test_ninety_nine_reissued_notices_still_list_once(self):
        # Re-issued notices stay inside the original opening, so the facility
        # must not repeat in the roster.
        for n in range(1, 100):
            self.call('announce-opening', {
                'opening': f'reissue-{n}', 'facility': 'E1',
                'begin': 60 + n, 'end': 90 + n, 'source': 'municipal-office',
            })
        response = self.call('facility-rosters', {'sessions': [EARLY]}, role='viewer')
        names = [item['facility'] for item in response['sessions'][0]['facilities']]
        self.assertEqual(names.count('E1'), 1)
        self.assertEqual(response['sessions'][0]['count'], 5)

    def test_long_roster_is_not_cut_short(self):
        for n in range(120):
            name = f'X{n:03d}'
            self.call('register-facility', {'facility': name, 'block': self.early, 'alias': name, 'door': 95, 'slope': 0.05, 'room': 'all_gender'})
            self.call('announce-opening', {'opening': 'open-' + name, 'facility': name, 'begin': 0, 'end': 60, 'source': 'municipal-office'})
        response = self.call('facility-rosters', {'sessions': [EARLY]}, role='viewer')
        self.assertEqual(response['sessions'][0]['count'], 125)
        self.assertFalse(response['sessions'][0]['truncated'])
        names = [item['facility'] for item in response['sessions'][0]['facilities']]
        # The continuously open west facility is not pushed off by the crowd.
        self.assertIn('W1', names)

    def test_reject_unusable_slot(self):
        self.rejected(400, 'facility-rosters', {'sessions': [{'begin': 30, 'end': 30}]}, role='viewer', code='slot_range')

    def test_reject_empty_slot_structure(self):
        self.rejected(400, 'facility-rosters', {'sessions': None}, role='viewer', code='invalid_input')


class ActivityTests(RosterTests):
    def test_issue_keeps_meeting_time_and_filters_late_pauses(self):
        self.call('issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY, LATE], 'selection': 'session-1'})
        self.call('close-interval', {'closure': 'late', 'facility': 'E3', 'begin': 20, 'end': 25, 'reason': 'repair'})
        response = self.call('activity-rosters', {'activity': 'trip'}, role='viewer')
        self.assertEqual((response['selected'], response['begin'], response['end']), ('session-1', 0, 30))
        self.assertEqual(response['names'], ['E1', 'E2', 'W1', 'W2'])
        self.assertEqual(response['districts'], {'east': 2, 'west': 2})

    def test_late_pause_outside_meeting_does_not_matter(self):
        self.call('issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY, LATE], 'selection': 'session-1'})
        self.call('close-interval', {'closure': 'late', 'facility': 'E3', 'begin': 40, 'end': 50, 'reason': 'repair'})
        response = self.call('activity-rosters', {'activity': 'trip'}, role='viewer')
        self.assertIn('E3', response['names'])

    def test_retry_with_different_time_is_refused(self):
        self.call('issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY, LATE], 'selection': 'session-1'})
        first = self.call('activity-rosters', {'activity': 'trip'}, role='viewer')
        self.rejected(409, 'issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY, LATE], 'selection': 'session-2'}, code='activity_locked')
        self.assertEqual(self.call('activity-rosters', {'activity': 'trip'}, role='viewer'), first)

    def test_retry_of_same_session_is_idempotent(self):
        first = self.call('issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY, LATE], 'selection': 'session-1'})
        again = self.call('issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY, LATE], 'selection': 'session-1'})
        self.assertEqual(first, again)

    def test_empty_session_records_no_facility(self):
        self.call('register-facility', {'facility': 'E4', 'block': self.early, 'alias': 'E4', 'door': 95, 'slope': 0.05, 'room': 'all_gender'})
        self.call('announce-opening', {'opening': 'open-E4', 'facility': 'E4', 'begin': 60, 'end': 90, 'source': 'municipal-office'})
        response = self.call('issue-activity-roster', {'activity': 'trip', 'sessions': [LATE], 'selection': 'session-1'})
        self.assertEqual(response['names'], ['E1', 'E2', 'E3', 'W1', 'WC-3'])
        self.call('close-interval', {'closure': 'shut', 'facility': 'E1', 'begin': 30, 'end': 40, 'reason': 'repair'})
        self.call('close-interval', {'closure': 'shut2', 'facility': 'E2', 'begin': 30, 'end': 40, 'reason': 'repair'})
        self.call('close-interval', {'closure': 'shut3', 'facility': 'E3', 'begin': 30, 'end': 40, 'reason': 'repair'})
        self.call('close-interval', {'closure': 'shut4', 'facility': 'W1', 'begin': 30, 'end': 40, 'reason': 'repair'})
        self.call('close-interval', {'closure': 'shut5', 'facility': 'WC-3', 'begin': 30, 'end': 40, 'reason': 'repair'})
        response = self.call('activity-rosters', {'activity': 'trip'}, role='viewer')
        self.assertEqual(response['reason'], 'no_facility')
        self.assertFalse(response['count'])
        self.assertEqual((response['selected'], response['begin'], response['end']), ('session-1', 30, 60))

    def test_empty_session_is_not_issued(self):
        self.call('close-interval', {'closure': 'shut', 'facility': 'E1', 'begin': 30, 'end': 60, 'reason': 'flood'})
        self.call('close-interval', {'closure': 'shut2', 'facility': 'E2', 'begin': 30, 'end': 60, 'reason': 'flood'})
        self.call('close-interval', {'closure': 'shut3', 'facility': 'E3', 'begin': 30, 'end': 60, 'reason': 'flood'})
        self.call('close-interval', {'closure': 'shut4', 'facility': 'W1', 'begin': 30, 'end': 60, 'reason': 'flood'})
        self.call('close-interval', {'closure': 'shut5', 'facility': 'WC-3', 'begin': 30, 'end': 60, 'reason': 'flood'})
        self.rejected(409, 'issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY, LATE], 'selection': 'session-2'}, code='no_facility')
        self.rejected(404, 'activity-rosters', {'activity': 'trip'}, role='viewer', code='missing_record')

    def test_reject_unknown_selection(self):
        self.rejected(400, 'issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY], 'selection': 'session-2'}, code='selection')
        self.rejected(400, 'issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY], 'selection': 2}, code='invalid_input')

    def test_default_selection_prefers_more_districts_when_counts_tie(self):
        # Two east and two west facilities stay fully open in both windows.
        self.call('close-interval', {'closure': 'quiet', 'facility': 'W1', 'begin': 30, 'end': 60, 'reason': 'repair'})
        self.call('close-interval', {'closure': 'quiet2', 'facility': 'W2', 'begin': 30, 'end': 60, 'reason': 'repair'})
        self.call('announce-opening', {'opening': 'open-E3-late', 'facility': 'E3', 'begin': 60, 'end': 120, 'source': 'municipal-office'})
        response = self.call('facility-rosters', {'sessions': [EARLY, {'begin': 30, 'end': 60}]}, role='viewer')
        # Session 2 has only east places; session 1 keeps both districts.
        self.assertEqual(response['selected'], 'session-1')

    def test_issuing_is_reserved_for_staff(self):
        self.rejected(403, 'issue-activity-roster', {'activity': 'trip', 'sessions': [EARLY], 'selection': 'session-1'}, role='viewer', code='forbidden')
