from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.utils import timezone
from django.conf import settings
from django.db import transaction
from decimal import Decimal, getcontext
from ...models import User, Deposit, Challenge, Transactions, AccountTypeLimits, TradingDays, Withdraw
from ..deposits.deposit_views import AddDeposit
import requests, time, logging

getcontext().prec = 10
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------------
# Utility: safe_post and safe_get with backoff
# ------------------------------------------------------------------------
def safe_post(url, json=None, headers=None, timeout=15, retries=5, initial_delay=1.0):
    """POST with retries and exponential backoff"""
    for attempt in range(retries):
        try:
            resp = requests.post(url, json=json, headers=headers, timeout=timeout)
            return resp
        except requests.RequestException as e:
            logger.debug("safe_post attempt %s failed: %s", attempt + 1, e)
            if attempt == retries - 1:
                raise
            time.sleep(initial_delay * (2 ** attempt))
    raise requests.RequestException("safe_post exhausted retries")


def safe_get(url, params=None, headers=None, timeout=10, retries=3, initial_delay=1.0):
    """GET with retries"""
    for attempt in range(retries):
        try:
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            return resp
        except requests.RequestException as e:
            logger.debug("safe_get attempt %s failed: %s", attempt + 1, e)
            if attempt == retries - 1:
                raise
            time.sleep(initial_delay * (2 ** attempt))
    raise requests.RequestException("safe_get exhausted retries")


# ------------------------------------------------------------------------
# MT5 data fetch (batched, retries for indexing delays)
# ------------------------------------------------------------------------
def _fetch_mt5_data_batch(managerIndex, API_KEY, accounts, max_attempts=6):
    """
    Return mapping {mt5_int: info_dict} or {}.
    Retries if MT5 gateway returns empty list (indexing delay).
    """
    if not accounts:
        return {}
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(a) for a in accounts]}

    for attempt in range(max_attempts):
        try:
            resp = safe_post(url, json=payload, headers=headers, timeout=15, retries=1)
        except Exception as e:
            logger.debug("Fetch attempt %s network error: %s", attempt + 1, e)
            if attempt < max_attempts - 1:
                time.sleep(1 * (attempt + 1))
                continue
            return {}

        if not resp:
            if attempt < max_attempts - 1:
                time.sleep(1 * (attempt + 1))
                continue
            return {}

        if resp.status_code == 200:
            try:
                data = resp.json()
            except Exception as e:
                logger.debug("Response not JSON: %s", e)
                data = None

            if isinstance(data, list) and data:
                result = {}
                for acc in data:
                    acc_id = (
                        acc.get("Login")
                        or acc.get("login")
                        or acc.get("MT5Account")
                        or acc.get("Account")
                        or acc.get("LoginId")
                        or acc.get("LoginNumber")
                    )
                    if acc_id is not None:
                        try:
                            result[int(acc_id)] = acc
                        except Exception:
                            # Skip non-intable login
                            continue
                return result
            # empty list -> maybe indexing delay: backoff and retry
            if attempt < max_attempts - 1:
                time.sleep(1 * (attempt + 1))
                continue
            return {}
        else:
            # 5xx or 429 -> retry; 4xx -> give up
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_attempts - 1:
                time.sleep(1 * (attempt + 1))
                continue
            return {}
    return {}


# ------------------------------------------------------------------------
# Small helpers
# ------------------------------------------------------------------------
def get_demo_or_live_for(accountType, phase):
    l = AccountTypeLimits.objects.filter(accountType__iexact=accountType, phase=phase).first()
    return (l.demoOrLive or "demo").lower() if l else "demo"


def internal_add_deposit(deposit_payload):
    """
    Calls AddDeposit view internally and returns (status_code, data_dict).
    This is how phase upgrade creates new MT5 accounts using existing AddDeposit logic.
    """
    factory = APIRequestFactory()
    req = factory.post("/prop/AddDeposit/", deposit_payload, format="json")
    req.headers = {"x-api-key": API_KEY}
    view = AddDeposit.as_view()
    resp = view(req)
    return getattr(resp, "status_code", None), getattr(resp, "data", {}) or {}

# ------------------------------------------------------------------------
# Phase upgrade logic for a single Challenge (challenge-scoped)
# ------------------------------------------------------------------------
def _handle_phase_upgrade(challenge, managerIndex, API_KEY, percent):
    """
    Upgrades challenge.phase only. If an automatic deposit creation is configured,
    calls AddDeposit internally, and links the newly-created MT5 account to this challenge.
    Returns (newPhase, demoOrLive, phaseMessage, new_mt5_account, new_deposit_id)
    """
    accountType = challenge.accountType or "Basic"
    accountType_normalized = accountType.strip().capitalize()
    currentPhase = int(challenge.phase or 1)

    limits_obj = AccountTypeLimits.objects.filter(accountType__iexact=accountType_normalized, phase=currentPhase).first()
    next_limits_obj = AccountTypeLimits.objects.filter(accountType__iexact=accountType_normalized, phase=currentPhase + 1).first()

    def _safe_limit(v):
        return Decimal("Infinity") if v is None else Decimal(str(v))

    if limits_obj:
        maxProfit = _safe_limit(limits_obj.maxProfit)
        demoOrLive = (limits_obj.demoOrLive or "demo").lower()
    else:
        maxProfit = Decimal("Infinity")
        demoOrLive = "demo"

    newPhase = currentPhase
    phaseMessage = "No phase upgrade"
    new_mt5_account = None
    new_deposit_id = None

    # condition to upgrade: finite maxProfit and percent >= maxProfit and next phase exists
    should_upgrade = (maxProfit != Decimal("Infinity") and percent >= maxProfit and next_limits_obj is not None)
    if not should_upgrade:
        return newPhase, demoOrLive, phaseMessage, new_mt5_account, new_deposit_id

    # perform upgrade
    newPhase = currentPhase + 1
    phaseMessage = f"Phase upgraded to {newPhase} for reaching {maxProfit}% profit target."
    demoOrLive = (next_limits_obj.demoOrLive or demoOrLive).lower()

    # update challenge with new phase and demo/live
    challenge.phase = newPhase
    challenge.demoOrLive = demoOrLive
    challenge.updatedAt = timezone.now()
    challenge.save(update_fields=["phase", "demoOrLive", "updatedAt"])

    # create new deposit (linked to same challenge) if a latest deposit exists to replicate
    latest_deposit = Deposit.objects.filter(challengeId=challenge).order_by("-createdAt").first()
    if latest_deposit:
        deposit_payload = {
            "managerIndex": managerIndex,
            "userId": challenge.userId.id,
            "challengeId": challenge.id,
            "deposit": latest_deposit.deposit,
            "balance": latest_deposit.accountSize,
            "status": "pending",
            "leverage": latest_deposit.leverage,
            "groupName": latest_deposit.groupName,
            "accountType": latest_deposit.accountType,
            "couponCode": latest_deposit.couponCode or "",
            "transactionId": "",
            "method": latest_deposit.method or "",
            "depositSS": latest_deposit.depositSS or "",
        }
        status, resp_data = internal_add_deposit(deposit_payload)
        if status == 201:
            phaseMessage += " | New MT5 account created successfully."
            # try to locate mt5 account in response (several shapes possible)
            new_mt5_account = (
                resp_data.get("data", {}).get("mt5Account")
                or resp_data.get("mt5Account")
                or resp_data.get("data")
            )
            if isinstance(new_mt5_account, dict):
                new_mt5_account = new_mt5_account.get("mt5Account")
            new_deposit_id = resp_data.get("data", {}).get("depositId") or resp_data.get("depositId")

            # Link new mt5 account explicitly to this challenge so next calls will use it
            # Some AddDeposit implementations also set challenge fields; ensure challenge has mt5Account updated
            try:
                # if adduser_response present, extract master/investor password
                adduser_data = resp_data.get("adduser_response", {}).get("data", {}) or {}
                challenge.mt5Account = str(new_mt5_account)
                # safe set master/investor if available
                if adduser_data:
                    challenge.masterPassword = adduser_data.get("Master_Pwd") or adduser_data.get("masterPassword") or challenge.masterPassword
                    challenge.investorPassword = adduser_data.get("Investor_Pwd") or adduser_data.get("investorPassword") or challenge.investorPassword
                # set accountSize/deposit if returned
                try:
                    new_account_size = resp_data.get("data", {}).get("accountSize") or resp_data.get("accountSize")
                    if new_account_size is not None:
                        challenge.accountSize = new_account_size
                except Exception:
                    pass
                try:
                    new_dep_val = resp_data.get("data", {}).get("deposit") or resp_data.get("deposit")
                    if new_dep_val is not None:
                        challenge.deposit = new_dep_val
                except Exception:
                    pass
                challenge.status = "Active"
                challenge.reason = "Approved - Phase upgrade account"
                challenge.updatedAt = timezone.now()
                challenge.save(update_fields=["mt5Account", "masterPassword", "investorPassword", "accountSize", "deposit", "status", "reason", "updatedAt"])
            except Exception as e:
                logger.exception("Failed linking new MT5 to challenge: %s", e)
        else:
            phaseMessage += f" | AddDeposit failed: {resp_data}"

    return newPhase, demoOrLive, phaseMessage, new_mt5_account, new_deposit_id


# ------------------------------------------------------------------------
# TradingDays helpers (per challenge)
# ------------------------------------------------------------------------
def update_trading_day_for_challenge(user, challenge, mt5Account, profitNLoss):
    """
    Create/update today's TradingDays row for this challenge.
    Use date (localdate) to ensure one record per calendar day.
    Update tradingDaysCount and profitableDaysCount on that row (achieved progress).
    """
    try:
        today = timezone.localdate()
        td, created = TradingDays.objects.get_or_create(
            userId=user,
            challengeId=challenge,
            mt5Account=str(mt5Account),
            date=today,
            defaults={
                "accountType": challenge.accountType or "",
                "accountSize": str(challenge.accountSize or ""),
                "deposit": str(challenge.deposit or ""),
                "profitNLoss": str(profitNLoss),
                "maxProfit": str(0),
                "dailyLoss": str(0),
                "overAllLoss": str(0),
                "tradingDaysCount": "0",
                "profitableDaysCount": "0",
                "consistencyDaysCount": "0",   # 👉 ADDED DEFAULT
                "createdAt": timezone.now(),
                "updatedAt": timezone.now(),
            },
        )

        td.profitNLoss = str(profitNLoss)
        td.updatedAt = timezone.now()
        td.save(update_fields=["profitNLoss", "updatedAt"])
        # ---------------------------------------------
        # NEW → Update maxProfit PERCENTAGE
        # ---------------------------------------------
        try:
            account_size_val = float(challenge.accountSize or 0)
            if account_size_val > 0:

                current_profit = float(profitNLoss)
                current_profit_pct = (current_profit / account_size_val * 100) if current_profit > 0 else 0

                prev_max_pct = float(td.maxProfit or "0")
                new_max_pct = max(prev_max_pct, current_profit_pct)

                td.maxProfit = str(round(new_max_pct, 2))
                td.save(update_fields=["maxProfit"])
        except Exception as e:
            logger.exception("Failed updating maxProfit percentage: %s", e)

        # ---------------------------------------------
        # DAILY LOSS & OVERALL LOSS (same source)
        # ---------------------------------------------
        try:
            balance = float(challenge.accountSize or 0)
            if balance > 0:

                # convert today's realized P/L to percentage
                profit_pct = (float(profitNLoss) / balance * 100)

                # if loss → convert to positive percentage
                today_loss_pct = abs(profit_pct) if profit_pct < 0 else 0

                # update dailyLoss (today only)
                td.dailyLoss = f"{today_loss_pct:.2f}"

                # update overAllLoss (max of all days)
                prev_overall = float(td.overAllLoss or 0)
                td.overAllLoss = f"{max(prev_overall, today_loss_pct):.2f}"

                td.save(update_fields=["dailyLoss", "overAllLoss"])
        except Exception as e:
            logger.exception("Loss update failed: %s", e)
        # ---------------------------------------------
        # EXISTING: trading days & profitable days
        # ---------------------------------------------
        total_trading_days = TradingDays.objects.filter(
            challengeId=challenge
        ).exclude(profitNLoss__in=["0", "0.0", "", None]).count()

        total_profitable_days = TradingDays.objects.filter(
            challengeId=challenge,
            profitNLoss__gt="0"
        ).count()

        td.tradingDaysCount = str(total_trading_days)
        td.profitableDaysCount = str(total_profitable_days)
        td.updatedAt = timezone.now()
        td.save(update_fields=["tradingDaysCount", "profitableDaysCount", "updatedAt"])
        # =====================================================================
        # ⭐⭐⭐ FIXED: CONSISTENCY LOGIC (PERCENTAGE BASED, LIVE ONLY) ⭐⭐⭐
        # =====================================================================
        try:
            # Only apply for LIVE accounts and only if enabled
            if challenge.demoOrLive.lower() == "live" and challenge.consistencyRequiredTF:

                profit = float(profitNLoss)
                account_size_val = float(challenge.accountSize or 0)

                # Avoid divide-by-zero
                if account_size_val > 0:
                    profitPct = (profit / account_size_val * 100) if profit > 0 else 0
                else:
                    profitPct = 0

                min_range = float(getattr(challenge, "consistencyMinRange", 0))
                max_range = float(getattr(challenge, "consistencyMaxRange", 0))

                is_consistent = True

                # Profit must be positive
                if profit <= 0:
                    is_consistent = False

                # Min max range based on PERCENTAGE
                if min_range > 0 and profitPct < min_range:
                    is_consistent = False

                if max_range > 0 and profitPct > max_range:
                    is_consistent = False

                # Get yesterday's count
                last_day = TradingDays.objects.filter(
                    challengeId=challenge
                ).exclude(id=td.id).order_by("-date").first()

                previous_count = int(last_day.consistencyDaysCount or 0) if last_day else 0

                # New count
                if is_consistent:
                    new_count = previous_count + 1
                else:
                    new_count = previous_count

                    # If inconsistency occurs → permanently break
                    challenge.consistencyBroken = True
                    challenge.save(update_fields=["consistencyBroken"])

                td.consistencyDaysCount = str(new_count)
                td.save(update_fields=["consistencyDaysCount"])

        except Exception as e:
            logger.exception("Consistency update failed: %s", e)


        # =====================================================================
        return td
    except Exception as e:
        logger.exception("update_trading_day_for_challenge error: %s", e)
        return None
# ------------------------------------------------------------------------
# Disable if profitable days impossible/not met
# ------------------------------------------------------------------------
def disable_account_due_to_profitable_days(user, challenge, managerIndex, API_KEY, reason=None):
    disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
    params = {"Manager_Index": managerIndex, "MT5Account": str(challenge.mt5Account), "Status": 0}
    headers = {"x-api-key": API_KEY}
    mt5_disabled = False
    disable_reason = reason or "Profitable trading days not met after required trading days."
    try:
        safe_get(disable_url, params=params, headers=headers, timeout=10, retries=2)
        mt5_disabled = True
    except Exception as e:
        # even if disable call fails, we still mark the challenge/user accordingly
        logger.warning("Disable call failed but will still mark challenge closed: %s", e)
        mt5_disabled = True

    # mark user & challenge state
    try:
        user.mt5Account = None
        user.accountType = None
        user.phase = 0
        user.save(update_fields=["mt5Account", "accountType", "phase"])
    except Exception:
        pass

    challenge.status = "Closed"
    challenge.reason = disable_reason
    challenge.updatedAt = timezone.now()
    challenge.save(update_fields=["status", "reason", "updatedAt"])
    return mt5_disabled, disable_reason


# ------------------------------------------------------------------------
# Transactions create/update (per-challenge)
# ------------------------------------------------------------------------
def get_or_update_transaction_for_challenge(user, challenge, mt5Account, demoOrLive, newPhase):
    """
    Keep transaction linked to challenge and mt5Account.
    Reset dailyLoss when date changes.
    """
    try:
        today = timezone.localdate()
        txn, created = Transactions.objects.get_or_create(
            userId=user,
            challengeId=challenge,
            mt5Account=str(mt5Account),
            defaults={
                "phase": newPhase,
                "demoOrLive": demoOrLive,
                "accountType": challenge.accountType,
                "deposit": challenge.deposit,
                "accountSize": challenge.accountSize,
                "dailyLoss": "0.0",
                "overAllLoss": "0.0",
                "dailyLossDate": today,
                "createdAt": timezone.now(),
                "updatedAt": timezone.now(),
            }
        )

        # update fields every run (but avoid overwriting if not needed)
        txn.phase = newPhase
        txn.demoOrLive = demoOrLive
        txn.accountType = challenge.accountType
        txn.deposit = challenge.deposit
        txn.accountSize = challenge.accountSize
        # # reset daily loss if new day
        # if txn.dailyLossDate != today:
        #     txn.dailyLoss = "0.0"
        #     txn.dailyLossDate = today

        txn.updatedAt = timezone.now()
        txn.save()
        return txn
    except Exception as e:
        logger.exception("get_or_update_transaction_for_challenge error: %s", e)
        raise


# ------------------------------------------------------------------------
# Loss monitor + disable logic (per-challenge)
# ------------------------------------------------------------------------
def monitor_and_disable_losses_for_challenge(challenge, txn, managerIndex, API_KEY, profitNLoss, unrealized, account_size, overAllLossLimit, dailyLossLimit):
    mt5_disabled = False
    disable_reason = ""

    # validate account_size
    try:
        account_size_decimal = Decimal(str(account_size))
        if account_size_decimal <= 0:
            return False, "Invalid account size"
    except Exception:
        return False, "Invalid account size"

    # ✅ compute only negative losses, not absolute
    try:
        overAllLossPercent = (
            (abs(profitNLoss) / account_size_decimal * 100).quantize(Decimal("0.01"))
            if profitNLoss < 0 else Decimal("0.00")
        )
    except Exception:
        overAllLossPercent = Decimal("0.00")

    try:
        dailyLossPercent = (
            (abs(profitNLoss) / account_size_decimal * 100).quantize(Decimal("0.01"))
            if profitNLoss < 0 else Decimal("0.00")
        )
    except Exception:
        dailyLossPercent = Decimal("0.00")

    # write values to txn
    txn.dailyLoss = str(dailyLossPercent)
    txn.overAllLoss = str(overAllLossPercent)
    txn.updatedAt = timezone.now()
    txn.save(update_fields=["dailyLoss", "overAllLoss", "updatedAt"])

    # Check disablement thresholds
    over_limit_hit = (overAllLossLimit != Decimal("Infinity")) and (overAllLossPercent >= overAllLossLimit)
    daily_limit_hit = (dailyLossLimit != Decimal("Infinity")) and (dailyLossPercent >= dailyLossLimit)

    if over_limit_hit or daily_limit_hit:
        try:
            disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
            params = {"Manager_Index": managerIndex, "MT5Account": str(challenge.mt5Account), "Status": 0}
            headers = {"x-api-key": EXTERNAL_KEY}
            safe_get(disable_url, params=params, headers=headers, timeout=10, retries=2)
            mt5_disabled = True
            disable_reason = "MT5 account disabled due to "
            if over_limit_hit:
                disable_reason += f"overall loss {overAllLossPercent}% "
            if daily_limit_hit:
                disable_reason += f"daily loss {dailyLossPercent}%"
        except Exception as e:
            mt5_disabled = True
            disable_reason = f"MT5 disable attempt failed: {e}"

        # mark challenge closed
        try:
            challenge.status = "Closed"
            challenge.reason = disable_reason
            challenge.updatedAt = timezone.now()
            challenge.save(update_fields=["status", "reason", "updatedAt"])
        except Exception:
            pass

        # mark txn closed
        try:
            txn.status = "Closed"
            txn.updatedAt = timezone.now()
            txn.save(update_fields=["status", "updatedAt"])
        except Exception:
            pass

    return mt5_disabled, disable_reason



# ------------------------------------------------------------------------
# Sync all challenges that share same mt5Account for this user
# ------------------------------------------------------------------------
def sync_challenges(user, mt5Account, phase, demoOrLive):
    updated_count = 0
    qs = Challenge.objects.filter(userId=user, mt5Account=mt5Account)
    for ch in qs:
        needs_update = False
        if ch.demoOrLive != demoOrLive:
            ch.demoOrLive = demoOrLive
            needs_update = True
        if int(ch.phase or 0) != int(phase or 0):
            ch.phase = phase
            needs_update = True
        if needs_update:
            ch.updatedAt = timezone.now()
            ch.save(update_fields=["demoOrLive", "phase", "updatedAt"])
            updated_count += 1
    return updated_count


# ------------------------------------------------------------------------
# MAIN ORCHESTRATOR: process the challenge (single challenge)
# ------------------------------------------------------------------------
@transaction.atomic
def process_challenge_phase(user, challenge, managerIndex, API_KEY):
    """
    Full orchestration for a single challenge:
    - fetch MT5 account snapshot
    - update TradingDays (only if profit/loss != 0)
    - compute tradingDaysCount/profitableDaysCount from TradingDays table (achieved progress)
    - evaluate profitable-day/trading-day requirements (challenge.tradingDays and challenge.profitableDays are targets)
    - if eligible, run phase upgrade (challenge-scoped), create deposit if configured, link new MT5 to challenge
    - update/create transaction
    - check loss limits and disable if needed
    - update withdraw (per-user fallback)
    - build response
    """
    # 🚨 HARD BLOCK: If challenge is already closed, stop processing immediately
    if challenge.status and challenge.status.lower() == "closed":
        return {
            "error": "This challenge is already closed and MT5 account is disabled.",
            "challengeId": challenge.id,
            "reason": challenge.reason,
            "status": "Closed"
        }, 403
        
    # 1) fetch mt5_map
    if not challenge.mt5Account:
        return {"error": "This challenge does not have any MT5 account yet"}, 404

    mt5_map = _fetch_mt5_data_batch(managerIndex, API_KEY, [challenge.mt5Account])
    if not mt5_map or int(challenge.mt5Account) not in mt5_map:
        # 425 used to indicate "too early - MT5 not indexed yet"
        return {"error": "MT5 account not yet synced — please retry after few seconds"}, 425

    acc_info = mt5_map.get(int(challenge.mt5Account))
    if not acc_info:
        return {"error": "Invalid or empty response from MT5 server"}, 400

    # 2) compute P/L and percent
    account_size = Decimal(str(challenge.accountSize or 0))
    equity = Decimal(str(acc_info.get("Equity", 0)))
    unrealized = Decimal(str(acc_info.get("UnRealizedPL", 0)))
    profitNLoss = equity - account_size
    percent = (profitNLoss / account_size * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")

    # 3) limits lookup for current challenge.phase
    accountType = (challenge.accountType or "Basic").strip().capitalize()
    currentPhase = int(challenge.phase or 1)
    limits_obj = AccountTypeLimits.objects.filter(accountType__iexact=accountType, phase=currentPhase).first()

    def _safe_limit(v):
        return Decimal("Infinity") if v is None else Decimal(str(v))

    if limits_obj:
        maxProfit = _safe_limit(limits_obj.maxProfit)
        overAllLossLimit = _safe_limit(limits_obj.overAllLossLimit)
        dailyLossLimit = _safe_limit(limits_obj.dailyLossLimit)
    else:
        maxProfit, overAllLossLimit, dailyLossLimit = Decimal("Infinity"), Decimal("5"), Decimal("8")

    # 4) TradingDays bookkeeping: only if trade occurred (profitNLoss != 0)
    td = None
    if profitNLoss != 0:
        td = update_trading_day_for_challenge(user, challenge, challenge.mt5Account, profitNLoss)

    # If td exists we can extract counts; else compute 0 safely
    if td:
        try:
            tradingDaysCount = int(td.tradingDaysCount or 0)
        except Exception:
            tradingDaysCount = TradingDays.objects.filter(challengeId=challenge).exclude(profitNLoss__in=["0", "", None]).count()
        try:
            profitableDaysCount = int(td.profitableDaysCount or 0)
        except Exception:
            profitableDaysCount = TradingDays.objects.filter(challengeId=challenge, profitNLoss__gt="0").count()
    else:
        tradingDaysCount = TradingDays.objects.filter(challengeId=challenge).exclude(profitNLoss__in=["0", "", None]).count()
        profitableDaysCount = TradingDays.objects.filter(challengeId=challenge, profitNLoss__gt="0").count()

    # 5) Required (target) values live on Challenge (do not overwrite these fields)
    requiredTradingDays = int(getattr(challenge, "tradingDays", 0) or 0)
    requiredProfitableDays = int(getattr(challenge, "profitableDays", 0) or 0)

    # 6) Impossible-to-meet check: remaining days < needed profitable days => disable
    remaining_days = max(requiredTradingDays - tradingDaysCount, 0)
    needed_profitable = max(requiredProfitableDays - profitableDaysCount, 0)
    if requiredProfitableDays > 0 and requiredTradingDays > 0 and remaining_days < needed_profitable:
        mt5_disabled, disable_reason = disable_account_due_to_profitable_days(
            user, challenge, managerIndex, API_KEY,
            reason=f"Impossible to reach required profitable days ({profitableDaysCount}/{requiredProfitableDays})."
        )
        return {
            "message": disable_reason,
            "userId": user.id,
            "mt5Account": None,
            "phase": challenge.phase,
        }, 200

    # 7) Check profitable-day eligibility:
    eligible_for_phase_upgrade = True
    phaseBlockMessage = ""
    if requiredProfitableDays > 0:
        if profitableDaysCount >= requiredProfitableDays:
            eligible_for_phase_upgrade = True
        else:
            # instant upgrade if only 1 profitable day required and user made profit today
            if requiredProfitableDays == 1 and profitNLoss > 0:
                eligible_for_phase_upgrade = True
                phaseBlockMessage = "Instant phase upgrade: met 1 profitable day requirement (profit made today)."
            else:
                eligible_for_phase_upgrade = False
                phaseBlockMessage = f"Phase upgrade halted: only {profitableDaysCount}/{requiredProfitableDays} profitable days."

    # 8) If eligible run phase upgrade (challenge-scoped)
    newPhase = currentPhase
    demoOrLive = challenge.demoOrLive or get_demo_or_live_for(accountType, currentPhase)
    new_mt5_account = None
    new_deposit_id = None
    phaseMessage = ""

    if eligible_for_phase_upgrade:
        newPhase, demoOrLive, phaseMessage, new_mt5_account, new_deposit_id = _handle_phase_upgrade(
            challenge, managerIndex, API_KEY, percent
        )
    else:
        phaseMessage = phaseBlockMessage

    # 9) Sync other challenges that share same mt5Account
    challenges_updated = sync_challenges(user, challenge.mt5Account, newPhase, demoOrLive)

    # 10) Transaction update/create for this challenge and MT5
    final_mt5 = new_mt5_account or challenge.mt5Account
    txn = get_or_update_transaction_for_challenge(user, challenge, final_mt5, demoOrLive, newPhase)

    # 11) Loss monitoring and disable
    mt5_disabled, disable_reason = monitor_and_disable_losses_for_challenge(
        challenge, txn, managerIndex, API_KEY, profitNLoss, unrealized, account_size, overAllLossLimit, dailyLossLimit
    )
    if mt5_disabled:
        phaseMessage = (phaseMessage + " | " if phaseMessage else "") + disable_reason

    # 12) Withdraw auto update (ONLY FOR LIVE CHALLENGES)
    try:
        if (challenge.demoOrLive or "").lower() == "live":

            totalProfit = profitNLoss if profitNLoss > 0 else Decimal("0.00")

            # Filter by both user and challenge
            withdraw_obj = Withdraw.objects.filter(user=user, challengeId=challenge).order_by('-createdAt').first()

            if withdraw_obj:
                previous_total = withdraw_obj.totalProfit
                previous_left = withdraw_obj.leftProfit

                new_total = totalProfit
                new_left = max(new_total - withdraw_obj.amount, Decimal("0.00"))

                withdraw_obj.totalProfit = new_total
                withdraw_obj.leftProfit = new_left
                withdraw_obj.updatedAt = timezone.now()
                withdraw_obj.save(update_fields=["totalProfit", "leftProfit", "updatedAt"])

                logger.debug(
                    f"[Withdraw Sync LIVE] User={user.id} | Challenge={challenge.id} | "
                    f"PrevTotal={previous_total}→{new_total} | PrevLeft={previous_left}→{new_left}"
                )

            else:
                Withdraw.objects.create(
                    user=user,
                    challengeId=challenge,
                    amount=Decimal("0.00"),
                    totalProfit=totalProfit,
                    leftProfit=totalProfit,
                    status="pending",
                    createdAt=timezone.now(),
                )
                logger.debug(
                    f"[Withdraw Init LIVE] User={user.id} | Challenge={challenge.id} | Profit={totalProfit}"
                )

        else:
            logger.debug(
                f"[Withdraw Skipped] DEMO Challenge {challenge.id} (User {user.id}) demoOrLive={challenge.demoOrLive}"
            )

    except Exception as e:
        logger.exception(
            f"Withdraw update failed (User={user.id} | Challenge={challenge.id}): {e}"
        )



    # 13) Build final response (include both required targets and achieved counts)
        # ===============================================================
    # ⭐⭐⭐ ADDED: CONSISTENCY STATUS (LIVE ONLY) ⭐⭐⭐
    # ===============================================================
    consistency_status = "Not Required"
    if (challenge.demoOrLive or "").lower() == "live" and challenge.consistencyRequiredTF:
        # If already broken → no withdrawal ever
        if challenge.consistencyBroken:
            consistency_status = "Broken"
        else:
            last_day = TradingDays.objects.filter(
                challengeId=challenge
            ).order_by("-date").first()
            achieved = int(last_day.consistencyDaysCount or 0) if last_day else 0
            required = int(challenge.consistencyDays or 0)
            if achieved >= required:
                consistency_status = "Passed"
            else:
                consistency_status = f"Pending ({achieved}/{required})"

    response_payload = {
        "message": phaseMessage if phaseMessage else ("Phase upgraded" if new_mt5_account else "Phase, type, losses, and days updated successfully"),
        "challengeId": challenge.id,
        "userId": user.id,
        "mt5Account": challenge.mt5Account,
        "profitNLoss %": f"{percent} %",
        "phase": newPhase,
        "profitNLoss": str(profitNLoss),
        "unrealizedLoss": str(unrealized),
        "demoOrLive": demoOrLive,
        "overAllLoss": txn.overAllLoss,
        "dailyLoss": txn.dailyLoss,
        "accountType": challenge.accountType,
        # targets (challenge fields)
        "tradingDays": requiredTradingDays,
        "profitableDays": requiredProfitableDays,
        # achieved counts (from TradingDays)
        "tradingDaysCount": tradingDaysCount,
        "profitableDaysCount": profitableDaysCount,
        "challengesUpdated": challenges_updated,
        "transactionId": txn.id,
        "status": challenge.status,
        "reason": challenge.reason
        }
    if challenge.consistencyRequiredTF:
        response_payload.update({
        "consistencyRequiredTF": challenge.consistencyRequiredTF,
        "consistencyBroken": challenge.consistencyBroken,
        "consistencyDaysRequired": challenge.consistencyDays,
        "consistencyMinRange": str(challenge.consistencyMinRange),
        "consistencyMaxRange": str(challenge.consistencyMaxRange),
        "consistencyStatus": consistency_status
        })
        # "consistencyRequiredTF": challenge.consistencyRequiredTF,
        # "consistencyBroken": challenge.consistencyBroken,
        # "consistencyDaysRequired": challenge.consistencyDays,
        # "consistencyMinRange": str(challenge.consistencyMinRange),
        # "consistencyMaxRange": str(challenge.consistencyMaxRange),
        # "consistencyStatus": consistency_status,
    
    if new_mt5_account:
        response_payload["newMT5Account"] = new_mt5_account
    if new_deposit_id:
        response_payload["newDepositId"] = new_deposit_id

    return response_payload, 200


# ------------------------------------------------------------------------
# API View: main entrypoint (single challenge required)
# ------------------------------------------------------------------------
class ProfitablePhaseUpdateDaily(APIView):
    def post(self, request):
        # Validate API key
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        userId = request.data.get("userId")
        challengeId = request.data.get("challengeId")
        managerIndex = request.data.get("managerIndex")
        if not userId or not challengeId or managerIndex is None:
            return Response({"error": "userId, challengeId, managerIndex required"}, status=400)

        # fetch user and challenge
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        try:
            challenge = Challenge.objects.get(id=challengeId, userId=user)
        except Challenge.DoesNotExist:
            return Response({"error": "Challenge not found for this user"}, status=404)

        # run orchestrator in atomic block
        with transaction.atomic():
            resp, status = process_challenge_phase(user, challenge, managerIndex, API_KEY)

        return Response(resp, status=status)
