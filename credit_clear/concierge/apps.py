from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ConciergeConfig(AppConfig):
    name = "credit_clear.concierge"
    verbose_name = _("Concierge")
