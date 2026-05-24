from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class BudgetingConfig(AppConfig):
    name = "credit_clear.budgeting"
    verbose_name = _("Budgeting")
