from apscheduler.schedulers.background import BackgroundScheduler
from .reset_daily_loss import reset_daily_loss
from django.utils import timezone

def reset_daily_loss_with_log():
    reset_daily_loss()  # call the actual reset function
    print(f"✅ [Scheduler] Reset dailyLoss for all transactions at {timezone.localtime()}")

# Create scheduler
scheduler = BackgroundScheduler()
scheduler.add_job(reset_daily_loss_with_log, 'cron', hour=0, minute=0)  # daily at midnight
scheduler.start()

# Expose a helper to list jobs 
def list_jobs():
    return scheduler.get_jobs()
