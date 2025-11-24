# import logging
# import pytz
# from django.utils import timezone
# from django.conf import settings
# from apscheduler.schedulers.background import BackgroundScheduler 
# from apscheduler.executors.pool import ThreadPoolExecutor
# from .reset_daily_loss import reset_daily_loss

# # --- Logging Setup ---
# logger = logging.getLogger('scheduler')

# # --- Timezone ---
# IST = pytz.timezone("Asia/Kolkata")

# def now_ist():
#     """Return current time in IST as formatted string"""
#     return timezone.now().astimezone(IST).strftime("%d-%b-%Y %I:%M:%S %p %Z") 

# # --- Job Function ---
# def reset_daily_loss_with_log():
#     try:
#         reset_daily_loss()
#         logger.info(f"[SUCCESS] Daily loss reset successful at {now_ist()}")
#     except Exception as e:
#         logger.error(f"[ERROR] Failed to reset daily loss at {now_ist()} — {str(e)}", exc_info=True) 

# # --- APScheduler Setup ---
# executors = {
#     'default': ThreadPoolExecutor(5)
# }

# scheduler = BackgroundScheduler(
#     timezone=settings.TIME_ZONE,
#     executors=executors
# )

# # Schedule for midnight (00:00 IST)
# scheduler.add_job(
#     reset_daily_loss_with_log, 
#     'cron',
#     hour=0,
#     minute=0,
#     id='reset_daily_loss_job',
#     replace_existing=True,
# )
# #scheduler.add_job(reset_daily_loss_with_log, 'interval', seconds=2)

# # Start scheduler
# scheduler.start()
# logger.info(f"✅ APScheduler started at {now_ist()} — Job scheduled for 12:00 AM IST")
