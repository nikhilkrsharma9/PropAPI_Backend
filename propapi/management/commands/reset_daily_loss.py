from django.core.management.base import BaseCommand
from django.utils import timezone
from ...utils.reset_daily_loss import reset_daily_loss

class Command(BaseCommand):
    help = "Resets daily loss for all users"

    def handle(self, *args, **options):
        try:
            executed_at = reset_daily_loss()
            self.stdout.write(self.style.SUCCESS(
                f"Daily loss reset successful at {executed_at}"
            ))
        except Exception as e:
            self.stderr.write(self.style.ERROR(
                f"Failed to reset daily loss: {e}"
            ))
