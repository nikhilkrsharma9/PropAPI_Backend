import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mt5manager.settings")
django.setup()

from propapi.utils.reset_daily_loss import reset_daily_loss

if __name__ == "__main__":
    print("Running Daily Loss Reset...")
    reset_daily_loss()
