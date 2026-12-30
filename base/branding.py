"""Product name and logo used in emails and PDF reports."""

from django.contrib.staticfiles import finders

BRAND_NAME = "Apurba HRM Suite"

# PNG, not the WebP used on the web pages: Outlook does not show WebP.
BRAND_LOGO = "horilla_theme/assets/img/apurba-logo.png"


def brand_logo_path():
    """Path of the logo file, or None if it is missing."""
    return finders.find(BRAND_LOGO)
