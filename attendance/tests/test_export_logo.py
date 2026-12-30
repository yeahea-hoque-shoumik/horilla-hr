"""The attendance Excel exports carry the product logo."""

import io

from django.urls import reverse
from openpyxl import load_workbook

from attendance.tests.test_clock_modal import ClockModalBase


class ExportLogoTests(ClockModalBase):
    def setUp(self):
        super().setUp()
        self.user.is_superuser = True
        self.user.save()

    def logo_count(self, url_name):
        response = self.client.get(reverse(url_name))
        self.assertIn("spreadsheetml", response["Content-Type"])
        workbook = load_workbook(io.BytesIO(response.content))
        return len(workbook.worksheets[0]._images)

    def test_work_record_export(self):
        self.assertEqual(self.logo_count("work-record-export"), 1)

    def test_monthly_summary_export(self):
        self.assertEqual(self.logo_count("attendance-monthly-summary-export"), 1)
