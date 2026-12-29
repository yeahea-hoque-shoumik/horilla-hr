"""
Late arrival and early departure read two settings: the default grace time
and the "Track Late Arrival & Early Departure" switch. Both used to be looked
up without the employee's company, so the answer came from whichever company
the person triggering the punch had selected (HR approving a request), or
from any company at all (a device push with no user). They now follow the
employee's company, falling back to a setting saved with no company.
"""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings

from attendance.methods.utils import Request
from attendance.models import Attendance, AttendanceLateComeEarlyOut, GraceTime
from attendance.views.clock_in_out import (
    clock_in,
    clock_out,
    default_grace_time,
    early_out,
    late_come,
)
from base.context_processors import late_come_early_out_tracking_for
from base.models import (
    EmployeeShift,
    EmployeeShiftDay,
    EmployeeShiftSchedule,
    TrackLateComeEarlyOut,
)
from horilla.horilla_middlewares import set_selected_company
from horilla.testkit import make_company, make_employee

DHAKA = ZoneInfo("Asia/Dhaka")
PUNCH_DATE = datetime(2026, 11, 18).date()  # a Wednesday


def grace(allowed_time, companies=(), clock_out=False):
    grace_time = GraceTime.objects.create(
        allowed_time=allowed_time,
        is_default=True,
        allowed_clock_in=True,
        allowed_clock_out=clock_out,
    )
    grace_time.company_id.set(companies)
    return grace_time


@override_settings(TIME_ZONE="Asia/Dhaka")
class LateComeCompanyTests(TestCase):
    def setUp(self):
        set_selected_company(None)
        wednesday, _ = EmployeeShiftDay.objects.get_or_create(day="wednesday")
        self.shift = shift = EmployeeShift.objects.create(employee_shift="Day")
        EmployeeShiftSchedule.objects.create(
            day=wednesday,
            shift_id=shift,
            minimum_working_hour="08:00",
            start_time=time(9),
            end_time=time(17),
        )
        self.company_a = make_company("Alpha", timezone="Asia/Dhaka")
        self.company_b = make_company("Beta", timezone="Asia/Dhaka")
        self.alice = make_employee(
            company=self.company_a, email="alice@test.horilla", shift=shift
        )
        self.bob = make_employee(
            company=self.company_b, email="bob@test.horilla", shift=shift
        )

    def tearDown(self):
        set_selected_company(None)

    def punch(self, view, employee, hour, minute):
        at = datetime.combine(PUNCH_DATE, time(hour, minute), tzinfo=DHAKA)
        view(
            Request(
                user=employee.employee_user_id,
                date=at.date(),
                time=at.time(),
                datetime=at,
            )
        )

    def recheck_as(self, company, employee, check):
        """
        Re-run a check the way approving an attendance request does, with
        `company` selected by the approver.
        """
        AttendanceLateComeEarlyOut.objects.entire().filter(
            employee_id=employee
        ).delete()
        attendance = Attendance.objects.entire().get(employee_id=employee)
        set_selected_company(company.id)
        check(attendance, start_time=9 * 3600, end_time=17 * 3600, shift=self.shift)

    def marked(self, employee, kind="late_come"):
        return AttendanceLateComeEarlyOut.objects.entire().filter(
            employee_id=employee, type=kind
        ).exists()

    # -- default grace time ------------------------------------------------

    def test_own_company_grace_applies_whichever_company_is_selected(self):
        grace("00:30:00", [self.company_a])
        grace("00:05:00", [self.company_b])
        self.punch(clock_in, self.alice, 9, 20)
        self.recheck_as(self.company_b, self.alice, late_come)  # HR in Beta
        self.assertFalse(self.marked(self.alice))

    def test_other_company_grace_is_not_borrowed(self):
        grace("00:30:00", [self.company_a])
        self.punch(clock_in, self.bob, 9, 20)  # device push, nothing selected
        self.assertTrue(self.marked(self.bob))

    def test_grace_with_no_company_is_the_fallback(self):
        shared = grace("00:30:00")
        self.assertEqual(default_grace_time(self.alice), shared)
        self.punch(clock_in, self.alice, 9, 20)
        self.assertFalse(self.marked(self.alice))

    def test_own_company_grace_beats_shared_one(self):
        grace("00:05:00")
        own = grace("00:30:00", [self.company_a])
        self.assertEqual(default_grace_time(self.alice), own)

    def test_inactive_grace_is_skipped(self):
        own = grace("00:30:00", [self.company_a])
        GraceTime.objects.entire().filter(pk=own.pk).update(is_active=False)
        self.assertIsNone(default_grace_time(self.alice))
        self.punch(clock_in, self.alice, 9, 20)
        self.assertTrue(self.marked(self.alice))

    def test_early_out_uses_own_company_grace(self):
        grace("00:30:00", [self.company_a], clock_out=True)
        grace("00:05:00", [self.company_b], clock_out=True)
        self.punch(clock_in, self.alice, 9, 0)
        self.punch(clock_out, self.alice, 16, 40)
        self.assertFalse(self.marked(self.alice, "early_out"))
        self.recheck_as(self.company_b, self.alice, early_out)
        self.assertFalse(self.marked(self.alice, "early_out"))

    # -- tracking switch ---------------------------------------------------

    def test_tracking_off_for_own_company_stops_marking(self):
        TrackLateComeEarlyOut.objects.create(company_id=self.company_b, is_enable=True)
        TrackLateComeEarlyOut.objects.create(company_id=self.company_a, is_enable=False)
        self.punch(clock_in, self.alice, 10, 0)
        self.assertFalse(self.marked(self.alice))
        self.recheck_as(self.company_b, self.alice, late_come)
        self.assertFalse(self.marked(self.alice))

    def test_tracking_off_elsewhere_does_not_stop_marking(self):
        TrackLateComeEarlyOut.objects.create(company_id=self.company_a, is_enable=False)
        self.punch(clock_in, self.bob, 10, 0)
        self.assertTrue(self.marked(self.bob))

    def test_company_without_setting_follows_shared_one(self):
        TrackLateComeEarlyOut.objects.create(company_id=None, is_enable=False)
        self.assertFalse(late_come_early_out_tracking_for(self.company_a))
        self.punch(clock_in, self.alice, 10, 0)
        self.assertFalse(self.marked(self.alice))

    def test_tracking_defaults_on(self):
        self.assertTrue(late_come_early_out_tracking_for(self.company_a))
        self.assertTrue(late_come_early_out_tracking_for(None))
