from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class SavingsConfig(AppConfig):
    name = "credit_clear.savings"
    verbose_name = _("Savings")
