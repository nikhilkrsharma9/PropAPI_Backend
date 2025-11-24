from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.conf import settings
from django.utils import timezone
from django.db import transaction
from decimal import Decimal, getcontext
from ...models import User, Deposit, Challenge, Transactions, AccountTypeLimits, Withdraw
from ..deposits.deposit_views import AddDeposit
import requests
import time

getcontext().prec = 10
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


# =====================================================
# 1️⃣ MT5 DATA FETCH (Supports Batch + Retries)
# =====================================================
def _fetch_mt5_data_batch(managerIndex, API_KEY, accounts):
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(a) for a in accounts]}

    for attempt in range(3):
        try:
            resp = requests.post(url, json=payload, headers=headers, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, list) and data:
                    result_map = {}
                    for acc in data:
                        acc_id = (
                            acc.get("Login")
                            or acc.get("login")
                            or acc.get("MT5Account")
                            or acc.get("Account")
                            or acc.get("LoginId")
                            or acc.get("LoginNumber")
                        )
                        if acc_id:
                            result_map[int(acc_id)] = acc
                    return result_map
                else:
                    return {}
            elif resp.status_code in (429, 500, 502, 503, 504):
                time.sleep(1 * (2 ** attempt))
                continue
            else:
                break
        except requests.exceptions.RequestException:
            time.sleep(1 * (2 ** attempt))
    return {}


# =====================================================
# 2️⃣ PHASE UPGRADE HELPER
# =====================================================
def _handle_phase_upgrade(challenge, managerIndex, API_KEY, percent, currentPhase):
    accountType = challenge.accountType or "Basic"
    accountType_normalized = accountType.strip().capitalize()
    limits_obj = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType_normalized, phase=currentPhase
    ).first()
    next_limits_obj = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType_normalized, phase=currentPhase + 1
    ).first()

    def _safe_limit(val):
        return Decimal("Infinity") if val is None else Decimal(str(val))

    if limits_obj:
        maxProfit = _safe_limit(limits_obj.maxProfit)
        demoOrLive = (limits_obj.demoOrLive or "demo").lower()
    else:
        maxProfit = Decimal("Infinity")
        demoOrLive = "demo"

    newPhase = currentPhase
    phaseMessage = "No phase upgrade"
    new_mt5_account, new_deposit_id = None, None

    # ✅ Upgrade phase for challenge (not user)
    if maxProfit != Decimal("Infinity") and percent >= maxProfit and next_limits_obj:
        newPhase = currentPhase + 1
        phaseMessage = f"Phase upgraded to {newPhase} for reaching {maxProfit}% profit target."
        demoOrLive = (next_limits_obj.demoOrLive or demoOrLive).lower()

        challenge.phase = newPhase
        challenge.demoOrLive = demoOrLive
        challenge.updatedAt = timezone.now()
        challenge.save()

        latest_deposit = Deposit.objects.filter(challengeId=challenge).order_by("-createdAt").first()
        if latest_deposit:
            deposit_data = {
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

            factory = APIRequestFactory()
            new_request = factory.post("/prop/AddDeposit/", deposit_data, format="json")
            new_request.headers = {"x-api-key": API_KEY}
            add_deposit_view = AddDeposit.as_view()
            add_deposit_response = add_deposit_view(new_request)

            if getattr(add_deposit_response, "status_code", None) == 201:
                phaseMessage += " | New MT5 account created successfully."
                response_json = getattr(add_deposit_response, "data", {}) or {}
                new_mt5_account = (
                    response_json.get("data", {}).get("mt5Account")
                    or response_json.get("mt5Account")
                    or response_json.get("data")
                )
                if isinstance(new_mt5_account, dict):
                    new_mt5_account = new_mt5_account.get("mt5Account")
                new_deposit_id = (
                    response_json.get("data", {}).get("depositId")
                    or response_json.get("depositId")
                )
            else:
                err = getattr(add_deposit_response, "data", str(add_deposit_response))
                phaseMessage += f" | AddDeposit failed: {err}"

    return newPhase, demoOrLive, phaseMessage, new_mt5_account, new_deposit_id


# =====================================================
# 3️⃣ LOSS MONITOR + DISABLE
# =====================================================
def _monitor_and_disable_losses(challenge, managerIndex, API_KEY, txn, profitNLoss, unrealized, account_size,
                               overAllLossLimit, dailyLossLimit):
    mt5_disabled = False
    disable_reason = ""

    today = timezone.localdate()

    # --- If new day, reset daily loss tracker
    if txn.dailyLossDate != today:
        txn.dailyLoss = "0.00"
        txn.dailyLossDate = today
        txn.save(update_fields=["dailyLoss", "dailyLossDate"])
        print(f"[DailyLoss Reset] Challenge {challenge.id} | New trading day reset.")

    if profitNLoss < 0:
        # --- Overall loss calculation (total)
        overAllLossPercent = (abs(profitNLoss / account_size) * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")

        # --- Daily loss calculation (only for today)
        # Find today's starting equity; fallback to account size if missing
        start_equity_key = f"start_equity_{today}"
        if not hasattr(challenge, start_equity_key):
            # Save today's starting equity in challenge table (or cache)
            setattr(challenge, start_equity_key, float(account_size + profitNLoss))
            challenge.save(update_fields=[])
            print(f"[DailyLoss Init] Challenge {challenge.id} | StartEquity={account_size + profitNLoss}")

        # Calculate today's equity drop
        start_equity = Decimal(str(getattr(challenge, start_equity_key, account_size)))
        dailyLossPercent = (abs(((start_equity + profitNLoss) - start_equity) / account_size) * 100).quantize(Decimal("0.01"))
        if dailyLossPercent < 0:
            dailyLossPercent = Decimal("0.00")

        # --- Save updates
        txn.dailyLoss = str(dailyLossPercent)
        txn.overAllLoss = str(overAllLossPercent)
        txn.updatedAt = timezone.now()
        txn.save(update_fields=["dailyLoss", "overAllLoss", "updatedAt"])

        # --- Check loss limit breach
        over_limit_hit = overAllLossLimit != Decimal("Infinity") and overAllLossPercent >= overAllLossLimit
        daily_limit_hit = dailyLossLimit != Decimal("Infinity") and dailyLossPercent >= dailyLossLimit

        if over_limit_hit or daily_limit_hit:
            disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
            params = {"Manager_Index": managerIndex, "MT5Account": challenge.mt5Account, "Status": 0}
            headers = {"x-api-key": EXTERNAL_KEY}

            try:
                resp = requests.get(disable_url, headers=headers, params=params, timeout=10)
                if resp.status_code == 200:
                    mt5_disabled = True
                    disable_reason = "MT5 account disabled due to "
                    if over_limit_hit:
                        disable_reason += f"overall loss {overAllLossPercent}% "
                    if daily_limit_hit:
                        disable_reason += f"daily loss {dailyLossPercent}%"

                    challenge.status = "Closed"
                    challenge.reason = disable_reason
                    challenge.updatedAt = timezone.now()
                    challenge.save(update_fields=["status", "reason", "updatedAt"])

                    txn.status = "Closed"
                    txn.updatedAt = timezone.now()
                    txn.save(update_fields=["status", "updatedAt"])
                else:
                    disable_reason = f"MT5 disable API responded with {resp.status_code}"
            except Exception as e:
                disable_reason = f"MT5 disable attempt failed: {str(e)}"
                mt5_disabled = True

    return mt5_disabled, disable_reason


# =====================================================
# 4️⃣ MAIN PHASE HELPER
# =====================================================
def phase_helper(user, challenge, managerIndex, API_KEY, incoming_request=None):
    if not user or not challenge:
        return {"error": "User and Challenge are required"}, 400
    if managerIndex is None or API_KEY is None:
        return {"error": "managerIndex and x-api-key are required"}, 400
    if not challenge.mt5Account:
        return {"error": "This challenge does not have any MT5 account yet"}, 404
    
    # 🚨 NEW: Prevent further processing after disablement
    if challenge.status and challenge.status.lower() == "closed":
        return {
            "error": "This challenge is already closed and the MT5 account is disabled.",
            "challengeId": challenge.id,
            "reason": challenge.reason,
        }, 403

    mt5_data_map = _fetch_mt5_data_batch(managerIndex, API_KEY, [challenge.mt5Account])
    if not mt5_data_map or int(challenge.mt5Account) not in mt5_data_map:
        return {"error": "Wait the data is getting fetched"}, 400

    acc_info = mt5_data_map[int(challenge.mt5Account)]
    account_size = Decimal(str(challenge.accountSize or 0))
    equity = Decimal(str(acc_info.get("Equity", 0)))
    unrealized = Decimal(str(acc_info.get("UnRealizedPL", 0)))
    profitNLoss = equity - account_size
    percent = (profitNLoss / account_size * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")

    accountType = challenge.accountType or "Basic"
    accountType_normalized = accountType.strip().capitalize()
    currentPhase = int(challenge.phase or 1)

    limits_obj = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType_normalized, phase=currentPhase
    ).first()
    overAllLossLimit = Decimal(str(limits_obj.overAllLossLimit or 5)) if limits_obj else Decimal("5")
    dailyLossLimit = Decimal(str(limits_obj.dailyLossLimit or 8)) if limits_obj else Decimal("8")

    newPhase, demoOrLive, phaseMessage, new_mt5_account, new_deposit_id = _handle_phase_upgrade(
        challenge, managerIndex, API_KEY, percent, currentPhase
    )

    txn, _ = Transactions.objects.get_or_create(
        userId=user,
        challengeId=challenge,
        mt5Account=challenge.mt5Account,
        defaults={"phase": newPhase, "demoOrLive": demoOrLive, "overAllLoss": "0.0", "dailyLoss": "0.0", "dailyLossDate": timezone.localdate()},
    )
    txn.phase = newPhase
    txn.demoOrLive = demoOrLive
    txn.accountType = challenge.accountType
    txn.deposit = challenge.deposit
    txn.accountSize = challenge.accountSize
    txn.save()

    mt5_disabled, disable_reason = _monitor_and_disable_losses(
        challenge, managerIndex, API_KEY, txn, profitNLoss, unrealized, account_size, overAllLossLimit, dailyLossLimit
    )
    if mt5_disabled:
        phaseMessage += f" | {disable_reason}"

        # =====================================================
    # 🔹 Withdraw Profit Auto Update (only if LIVE)
    # =====================================================
    try:
        totalProfit = profitNLoss if profitNLoss > 0 else Decimal('0.00')

        # ✅ Only update withdraw table for LIVE accounts
        if challenge.demoOrLive.lower() == "live":
            # ✅ Scoped to both user and challenge
            withdraw_obj = Withdraw.objects.filter(user=user, challengeId=challenge).order_by('-createdAt').first()

            if withdraw_obj:
                previous_total = withdraw_obj.totalProfit
                previous_left = withdraw_obj.leftProfit

                new_total = totalProfit
                new_left = max(new_total - withdraw_obj.amount, Decimal('0.00'))

                withdraw_obj.totalProfit = new_total
                withdraw_obj.leftProfit = new_left
                withdraw_obj.updatedAt = timezone.now()
                withdraw_obj.save(update_fields=["totalProfit", "leftProfit", "updatedAt"])

                print(
                    f"[Withdraw Sync] LIVE User={user.id} | Challenge={challenge.id} | "
                    f"PrevTotal={previous_total}→{new_total} | PrevLeft={previous_left}→{new_left}"
                )

            else:
                Withdraw.objects.create(
                    user=user,
                    challengeId=challenge,
                    amount=Decimal('0.00'),
                    totalProfit=totalProfit,
                    leftProfit=totalProfit,
                    status='pending',
                    createdAt=timezone.now(),
                )
                print(f"[Withdraw Init] LIVE User={user.id} | Challenge={challenge.id} | Profit={totalProfit}")

        else:
            print(f"[Withdraw Skipped] DEMO Challenge {challenge.id} (User {user.id}) | demoOrLive={challenge.demoOrLive}")

    except Exception as e:
        print(f"[Withdraw Update Error] User={user.id} | Challenge={challenge.id} | {e}")


    # =====================================================
    # ⭐ CONSISTENCY LOGIC (LIVE ONLY, PERCENTAGE-BASED)
    # =====================================================
    try:
        if challenge.demoOrLive.lower() == "live" and getattr(challenge, "consistencyRequiredTF", False):

            account_size_val = float(challenge.accountSize or 0)

            # avoid divide by zero
            if account_size_val > 0:
                profit_val = float(profitNLoss)

                # ✔ convert to percentage
                profit_pct = (profit_val / account_size_val * 100) if profit_val > 0 else 0

                min_range = float(getattr(challenge, "consistencyMinRange", 0))  # in %
                max_range = float(getattr(challenge, "consistencyMaxRange", 0))  # in %

                is_consistent = True

                # Profit must be positive
                if profit_val <= 0:
                    is_consistent = False

                # Min range (%)
                if min_range > 0 and profit_pct < min_range:
                    is_consistent = False

                # Max range (%)
                if max_range > 0 and profit_pct > max_range:
                    is_consistent = False

                # Fetch TradingDays
                from ...models import TradingDays
                today = timezone.localdate()

                td, _ = TradingDays.objects.get_or_create(
                    userId=user,
                    challengeId=challenge,
                    mt5Account=str(challenge.mt5Account),
                    date=today,
                    defaults={
                        "profitNLoss": str(profitNLoss),
                        "consistencyDaysCount": "0",
                    }
                )

                # Previous day record
                prev_day = TradingDays.objects.filter(
                    challengeId=challenge,
                    userId=user,
                    mt5Account=str(challenge.mt5Account)
                ).exclude(id=td.id).order_by("-date").first()

                previous_count = int(prev_day.consistencyDaysCount) if prev_day else 0

                # NEW COUNT
                if is_consistent:
                    new_count = previous_count + 1
                else:
                    new_count = previous_count

                    # ❌ If required and inconsistent → permanently break
                    if challenge.consistencyRequiredTF:
                        challenge.consistencyBroken = True
                        challenge.save(update_fields=["consistencyBroken"])

                td.consistencyDaysCount = str(new_count)
                td.save(update_fields=["consistencyDaysCount"])

    except Exception as e:
        print(f"[Consistency Error] Challenge {challenge.id} | {e}")

    # =====================================================
    # Response
    # =====================================================
    response_payload = {
        "message": phaseMessage if newPhase > currentPhase else "Phase, type, and losses updated successfully",
        "userId": user.id,
        "challengeId": challenge.id,
        "mt5Account": challenge.mt5Account,
        "profitNLoss %": f"{percent} %",
        "phase": newPhase,
        "profitNLoss": str(profitNLoss),
        "unrealizedLoss": str(unrealized),
        "demoOrLive": demoOrLive,
        "overAllLoss": txn.overAllLoss,
        "dailyLoss": txn.dailyLoss,
        "accountType": challenge.accountType,
    }
    if new_mt5_account:
        response_payload["newMT5Account"] = new_mt5_account
    if new_deposit_id:
        response_payload["newDepositId"] = new_deposit_id

    return response_payload, 200


# =====================================================
# 5️⃣ CLASS VIEW
# =====================================================
class PhaseUpdate(APIView):
    def post(self, request):
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if not XAPI_KEY == API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)

        userId = request.data.get("userId")
        challengeId = request.data.get("challengeId")
        managerIndex = request.data.get("managerIndex")

        if not userId or not challengeId or managerIndex is None or API_KEY is None:
            return Response({"error": "userId, challengeId, managerIndex, and x-api-key required"}, status=400)
        try:
            user = User.objects.get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)

        try:
            challenge = Challenge.objects.get(id=challengeId, userId=user)
        except Challenge.DoesNotExist:
            return Response({"error": "Challenge not found for this user"}, status=404)

        payload, status_code = phase_helper(user, challenge, managerIndex, API_KEY, incoming_request=request)
        return Response(payload, status=status_code)
