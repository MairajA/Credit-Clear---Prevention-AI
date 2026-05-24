from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class CopilotConfig(AppConfig):
    name = "credit_clear.copilot"
    verbose_name = _("AI Co-Pilot")
