from django.core.management.base import BaseCommand
from django.utils import timezone
from ...utils.reset_daily_loss import reset_daily_loss  # adjust path if needed

class Command(BaseCommand):
    help = "Resets daily loss for all users"

    def handle(self, *args, **options):
        try:
            reset_daily_loss()
            self.stdout.write(self.style.SUCCESS(
                f"✅ Daily loss reset successful at {timezone.now()}"
            ))
        except Exception as e:
            self.stderr.write(self.style.ERROR(
                f"❌ Failed to reset daily loss: {e}"
            ))
