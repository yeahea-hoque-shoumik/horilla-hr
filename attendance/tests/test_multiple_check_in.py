"""Company setting: one check-in per attendance day, or several."""

from datetime import timedelta, timezone as dt_timezone
from unittest import mock

from django.contrib.auth.models import Group, Permission
from django.urls import reverse
from rest_framework.test import APIClient

from attendance.methods.utils import Request
from attendance.models import Attendance, AttendanceGeneralSetting
from attendance.tests.test_clock_modal import INSTANT, TODAY, ClockModalBase
from attendance.views.clock_in_out import clock_in
from base.models import CompanyGroupAssignment
from horilla.testkit import make_company

REFUSED = "only one check-in per day"
LATER = INSTANT + timedelta(hours=1)
AGAIN = INSTANT + timedelta(hours=2)
NEXT_DAY = INSTANT + timedelta(days=1)


class MultipleCheckInBase(ClockModalBase):
    def allow(self, value, company="own"):
        company = self.company if company == "own" else company
        AttendanceGeneralSetting.objects.entire().update_or_create(
            company_id=company, defaults={"allow_multiple_check_in": value}
        )

    def in_and_out(self):
        self.post("clock-in", {})
        self.post("clock-out", {}, now=LATER)
        self.assertIsNotNone(self.activities().get().clock_out)

    def api_check_in(self, now):
        client = APIClient()
        client.force_authenticate(self.user)
        with mock.patch("django.utils.timezone.now", return_value=now):
            return client.post(reverse("api-check-in"), {}, format="json")


class WebTests(MultipleCheckInBase):
    def test_allowed_by_default(self):
        self.in_and_out()
        self.post("clock-in", {}, now=AGAIN)
        self.assertEqual(self.activities().count(), 2)

    def test_second_check_in_is_refused(self):
        self.allow(False)
        self.in_and_out()
        response = self.post("clock-in", {}, now=AGAIN)
        self.assertContains(response, REFUSED)
        self.assertEqual(self.activities().count(), 1)
        attendance = Attendance.objects.get(employee_id=self.employee)
        self.assertIsNotNone(attendance.attendance_clock_out)

    def test_direct_post_while_checked_in_is_refused(self):
        self.allow(False)
        self.post("clock-in", {})
        self.post("clock-in", {}, now=LATER)
        self.assertIsNone(self.activities().get().clock_out)

    def test_modal_explains_and_has_no_submit(self):
        self.allow(False)
        self.assertContains(self.get_modal(), 'type="submit"')
        self.in_and_out()
        response = self.get_modal(now=AGAIN)
        self.assertContains(response, REFUSED)
        self.assertNotContains(response, 'type="submit"')

    def test_next_day_is_allowed(self):
        self.allow(False)
        self.in_and_out()
        # A day's jump outlives the idle session, so sign in again.
        with mock.patch("django.utils.timezone.now", return_value=NEXT_DAY):
            self.client.force_login(self.user)
        self.post("clock-in", {}, now=NEXT_DAY)
        self.assertEqual(self.activities().count(), 2)

    def test_other_company_setting_does_not_apply(self):
        self.allow(True)
        self.allow(False, company=self.other_company)
        self.in_and_out()
        self.post("clock-in", {}, now=AGAIN)
        self.assertEqual(self.activities().count(), 2)

    def test_completed_record_without_activity_is_refused(self):
        self.allow(False)
        self.in_and_out()
        self.activities().delete()
        response = self.post("clock-in", {}, now=AGAIN)
        self.assertContains(response, REFUSED)
        self.assertFalse(self.activities().exists())


class ApiAndDeviceTests(MultipleCheckInBase):
    def test_api_refuses_second_check_in(self):
        self.allow(False)
        self.in_and_out()
        response = self.api_check_in(AGAIN)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn(REFUSED, response.json()["error"])
        self.assertEqual(self.activities().count(), 1)

    def test_api_allows_when_enabled(self):
        self.allow(True)
        self.in_and_out()
        self.assertEqual(self.api_check_in(AGAIN).status_code, 200)
        self.assertEqual(self.activities().count(), 2)

    def test_device_punch_is_not_limited(self):
        self.allow(False)
        self.in_and_out()
        moment = AGAIN.astimezone(dt_timezone(timedelta(hours=6)))
        clock_in(
            Request(user=self.user, date=TODAY, time=moment.time(), datetime=moment)
        )
        self.assertEqual(self.activities().count(), 2)


class SettingToggleTests(MultipleCheckInBase):
    def toggle(self, data, selected):
        session = self.client.session
        session["selected_company"] = selected
        session.save()
        return self.client.post(
            reverse("enable-disable-multiple-check-in"), data, HTTP_HX_REQUEST="true"
        )

    def value(self, company):
        return (
            AttendanceGeneralSetting.objects.entire()
            .get(company_id=company)
            .allow_multiple_check_in
        )

    def grant(self):
        self.user.user_permissions.add(
            *Permission.objects.filter(
                codename__in=[
                    "change_attendancegeneralsetting",
                    "view_attendancegeneralsetting",
                ]
            )
        )

    def test_changes_only_the_selected_company(self):
        self.grant()
        self.allow(True)
        self.allow(True, company=self.other_company)
        self.toggle({}, str(self.company.pk))
        self.assertFalse(self.value(self.company))
        self.assertTrue(self.value(self.other_company))
        self.toggle({"isChecked": "on"}, str(self.company.pk))
        self.assertTrue(self.value(self.company))

    def test_all_my_companies_leaves_other_companies_alone(self):
        self.grant()
        # setUp adds a second global row, which the company signal cannot handle.
        AttendanceGeneralSetting.objects.entire().filter(company_id=None).last().delete()
        third = make_company("Third Co")
        group = Group.objects.create(name="Attendance admin")
        group.permissions.set(self.user.user_permissions.all())
        for company in (self.company, third):
            CompanyGroupAssignment.objects.create(
                user=self.user, company=company, group=group
            )
        for company in (self.company, third, self.other_company):
            self.allow(True, company=company)
        with self.settings(COMPANY_SCOPED_PERMISSIONS=True):
            self.toggle({}, "all")
        self.assertFalse(self.value(self.company))
        self.assertFalse(self.value(third))
        self.assertTrue(self.value(self.other_company))

    def test_superuser_all_companies_changes_every_row(self):
        self.user.is_superuser = True
        self.user.save(update_fields=["is_superuser"])
        self.allow(True)
        self.allow(True, company=self.other_company)
        self.toggle({}, "all")
        self.assertFalse(self.value(self.company))
        self.assertFalse(self.value(self.other_company))

    def test_needs_permission(self):
        self.allow(True)
        self.toggle({}, str(self.company.pk))
        self.assertTrue(self.value(self.company))

    def test_settings_page_shows_toggle(self):
        self.grant()
        response = self.client.get(reverse("attendance-rule-view"))
        self.assertContains(response, reverse("enable-disable-multiple-check-in"))
