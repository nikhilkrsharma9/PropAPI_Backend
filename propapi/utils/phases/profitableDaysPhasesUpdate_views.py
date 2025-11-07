from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from django.utils import timezone
from django.conf import settings
from django.db import transaction
from decimal import Decimal, getcontext
from ...models import User, Deposit, Challenge, Transactions, AccountTypeLimits, TradingDays
from ..deposits.deposit_views import AddDeposit
import requests, time

getcontext().prec = 10
BASE_URL = settings.BASE_URL
EXTERNAL_KEY = settings.EXTERNAL_KEY
API_KEY = settings.API_KEY


# 🔁 Safe POST wrapper with retry to avoid MT5 blocking
def safe_post(url, json, headers, timeout=15, retries=3, delay=1.5):
    for attempt in range(retries):
        try:
            resp = requests.post(url, json=json, headers=headers, timeout=timeout)
            if resp.status_code == 200:
                return resp
        except requests.RequestException:
            pass
        time.sleep(delay * (attempt + 1))
    raise requests.RequestException(f"Failed after {retries} retries for {url}")


# 1️⃣ FETCH MT5 INFO & BASIC CALCULATIONS
def fetch_mt5_and_calculate(user, managerIndex, API_KEY):
    if not user.mt5Account:
        return {"error": "User does not have any MT5 account yet"}, None, 404

    mt5Account = user.mt5Account
    url = f"{BASE_URL}/api/mt5/GetUserInfoByAccounts"
    payload = {"Manager_Index": int(managerIndex), "MT5Accounts": [int(mt5Account)]}
    headers = {"Content-Type": "application/json", "x-api-key": EXTERNAL_KEY}

    try:
        resp = safe_post(url, json=payload, headers=headers)
        external_data = resp.json()
    except Exception as e:
        return {"error": f"External API failed: {str(e)}"}, None, 500

    if not isinstance(external_data, list) or not external_data:
        return {"error": "Invalid or empty response from MT5 server"}, None, 400

    acc_info = external_data[0]
    account_size = Decimal(str(user.accountSize or 0))
    equity = Decimal(str(acc_info.get("Equity", 0)))
    unrealized = Decimal(str(acc_info.get("UnRealizedPL", 0)))
    profitNLoss = equity - account_size
    percent = (profitNLoss / account_size * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")

    accountType = (user.accountType or "Basic").strip().capitalize()
    currentPhase = getattr(user, "phase", 1) or 1

    limits_obj = AccountTypeLimits.objects.filter(accountType__iexact=accountType, phase=currentPhase).first()

    def _safe_limit(val):
        return Decimal("Infinity") if val is None else Decimal(str(val))

    if limits_obj:
        maxProfit = _safe_limit(limits_obj.maxProfit)
        overAllLossLimit = _safe_limit(limits_obj.overAllLossLimit)
        dailyLossLimit = _safe_limit(limits_obj.dailyLossLimit)
    else:
        maxProfit, overAllLossLimit, dailyLossLimit = Decimal("Infinity"), Decimal("5"), Decimal("8")

    return {
        "mt5Account": mt5Account,
        "accountType": accountType,
        "account_size": account_size,
        "profitNLoss": profitNLoss,
        "percent": percent,
        "unrealized": unrealized,
        "maxProfit": maxProfit,
        "overAllLossLimit": overAllLossLimit,
        "dailyLossLimit": dailyLossLimit,
        "currentPhase": currentPhase,
    }, None, 200


# 🔧 HELPER: Get demoOrLive for any phase
def get_demo_or_live(accountType, phase):
    """Get demoOrLive setting for a specific account type and phase"""
    limit = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, 
        phase=phase
    ).first()
    return (limit.demoOrLive or "demo").lower() if limit else "demo"


# 🔧 HELPER: Sync all challenges for user
@transaction.atomic
def sync_challenges(user, mt5Account, phase, demoOrLive):
    """
    Central function to update all challenges for a user/MT5 account.
    This ensures challenges are ALWAYS updated consistently.
    """
    updated_count = 0
    challenges = Challenge.objects.filter(userId=user, mt5Account=mt5Account)
    
    for ch in challenges:
        needs_update = False
        
        if ch.demoOrLive != demoOrLive:
            ch.demoOrLive = demoOrLive
            needs_update = True
            
        if phase > int(ch.phase or 0):
            ch.phase = phase
            needs_update = True
        elif int(ch.phase or 0) != phase:
            ch.phase = phase
            needs_update = True
            
        if needs_update:
            ch.updatedAt = timezone.now()
            ch.save()
            updated_count += 1
    
    return updated_count


# 2️⃣ PHASE UPGRADE LOGIC
@transaction.atomic
def check_and_upgrade_phase(user, data, managerIndex, API_KEY):
    """Check if phase upgrade is needed and perform it"""
    mt5Account = data["mt5Account"]
    accountType = data["accountType"]
    currentPhase = int(data["currentPhase"])
    percent = Decimal(str(data["percent"]))
    maxProfit = Decimal(str(data["maxProfit"])) if data["maxProfit"] != "Infinity" else Decimal("Infinity")
    
    # Check if next phase exists
    next_limit = AccountTypeLimits.objects.filter(
        accountType__iexact=accountType, 
        phase=currentPhase + 1
    ).first()
    
    # Determine if upgrade should happen
    should_upgrade = (
        maxProfit != Decimal("Infinity") and 
        percent >= maxProfit and 
        next_limit is not None
    )
    
    if not should_upgrade:
        return {
            "upgraded": False,
            "newPhase": currentPhase,
            "demoOrLive": get_demo_or_live(accountType, currentPhase),
            "new_mt5_account": None,
            "new_deposit_id": None,
            "phaseMessage": "No phase upgrade - target not reached"
        }
    
    # Perform upgrade
    newPhase = currentPhase + 1
    demoOrLive = get_demo_or_live(accountType, newPhase)
    phaseMessage = f"Phase upgraded to {newPhase} for reaching {maxProfit}% target."
    new_mt5_account = None
    new_deposit_id = None
    
    # Update user
    user.phase = newPhase
    user.demoOrLive = demoOrLive
    user.updatedAt = timezone.now()
    user.save()
    
    # Create new deposit for upgraded phase
    latest_deposit = Deposit.objects.filter(userId=user).order_by("-createdAt").first()
    if latest_deposit:
        deposit_data = {
            "managerIndex": managerIndex,
            "userId": user.id,
            "challengeId": latest_deposit.challengeId.id if latest_deposit.challengeId else None,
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
        
        try:
            factory = APIRequestFactory()
            new_request = factory.post("/prop/AddDeposit/", deposit_data, format="json")
            new_request.headers = {"x-api-key": API_KEY}
            add_deposit_view = AddDeposit.as_view()
            add_deposit_response = add_deposit_view(new_request)
            
            if getattr(add_deposit_response, "status_code", None) == 201:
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
                phaseMessage += " | New MT5 account created successfully."
                user.mt5Account = new_mt5_account
                user.save(update_fields=["mt5Account", "updatedAt"])
            else:
                phaseMessage += " | AddDeposit failed."
        except Exception as e:
            phaseMessage += f" | AddDeposit error: {str(e)}"
    
    return {
        "upgraded": True,
        "newPhase": newPhase,
        "demoOrLive": demoOrLive,
        "new_mt5_account": new_mt5_account,
        "new_deposit_id": new_deposit_id,
        "phaseMessage": phaseMessage
    }


# 3️⃣ UPDATE TRANSACTIONS
@transaction.atomic
def update_or_create_transaction(user, data, newPhase, demoOrLive, new_mt5_account=None):
    """Update or create transaction record"""
    original_mt5 = data["mt5Account"]
    final_mt5 = new_mt5_account or original_mt5
    
    # Get or create transaction
    txn, created = Transactions.objects.get_or_create(
        userId=user, 
        mt5Account=final_mt5,
        defaults={
            "phase": newPhase,
            "demoOrLive": demoOrLive,
            "overAllLoss": "0.0",
            "dailyLoss": "0.0",
            "dailyLossDate": timezone.localdate(),
            "accountType": user.accountType,
            "deposit": user.deposit,
            "accountSize": user.accountSize,
        }
    )
    
    # Update transaction fields
    previous_phase = txn.phase or 0
    txn.phase = newPhase
    txn.demoOrLive = demoOrLive
    txn.accountType = user.accountType
    txn.deposit = user.deposit
    txn.accountSize = user.accountSize
    
    if newPhase > int(previous_phase):
        txn.status = f"Upgraded {previous_phase}→{newPhase}"
    else:
        txn.status = f"Phase {newPhase}"
    
    # Link to challenge
    challenge = (
        Challenge.objects.filter(userId=user, mt5Account=final_mt5).first() 
        or Challenge.objects.filter(userId=user).order_by('-createdAt').first()
    )
    if challenge:
        txn.challengeId = challenge
    
    # Reset daily loss if new day
    today = timezone.localdate()
    if txn.dailyLossDate != today:
        txn.dailyLoss = "0.0"
        txn.dailyLossDate = today
    
    txn.updatedAt = timezone.now()
    txn.save()
    
    return txn


# 4️⃣ CHECK LOSS LIMITS AND DISABLE IF NEEDED
@transaction.atomic
def check_loss_limits_and_disable(user, data, managerIndex, API_KEY, txn, final_mt5):
    """Check if loss limits exceeded and disable account if needed"""
    profitNLoss = data["profitNLoss"]
    unrealized = data["unrealized"]
    account_size = data["account_size"]
    overAllLossLimit = data["overAllLossLimit"]
    dailyLossLimit = data["dailyLossLimit"]
    
    mt5_disabled = False
    disable_reason = ""
    
    if profitNLoss < 0:
        overAllLossPercent = (abs(profitNLoss / account_size) * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")
        dailyLossPercent = (abs(unrealized / account_size) * 100).quantize(Decimal("0.01")) if account_size > 0 else Decimal("0.00")
        
        # Update transaction loss records
        if dailyLossPercent > Decimal(txn.dailyLoss or "0"):
            txn.dailyLoss = str(dailyLossPercent)
        if overAllLossPercent > Decimal(txn.overAllLoss or "0"):
            txn.overAllLoss = str(overAllLossPercent)
        
        txn.save(update_fields=["dailyLoss", "overAllLoss"])
        
        # Check if limits exceeded
        over_limit_hit = overAllLossPercent >= overAllLossLimit if overAllLossLimit != Decimal("Infinity") else False
        daily_limit_hit = dailyLossPercent >= dailyLossLimit if dailyLossLimit != Decimal("Infinity") else False
        
        if over_limit_hit or daily_limit_hit:
            disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
            params = {"Manager_Index": managerIndex, "MT5Account": final_mt5, "Status": 0}
            headers = {"x-api-key": API_KEY}
            
            try:
                requests.get(disable_url, headers=headers, params=params, timeout=10)
                mt5_disabled = True
                disable_reason = (
                    f"MT5 disabled (Phase {user.phase}) due to "
                    f"{'overall loss' if over_limit_hit else 'daily loss'} limit reached. "
                    f"P/L={profitNLoss}, Unrealized={unrealized}"
                )
                
                # Update user
                user.mt5Account = None
                user.accountType = None
                user.phase = 0
                user.save()
                
                # Close challenges
                for ch in Challenge.objects.filter(userId=user, mt5Account=final_mt5):
                    ch.reason = "Overall Loss Limit Reached" if over_limit_hit else "Daily Loss Limit Reached"
                    ch.status = "Closed"
                    ch.updatedAt = timezone.now()
                    ch.save()
                
                # Close transaction
                txn.status = "Closed"
                txn.updatedAt = timezone.now()
                txn.save()
                
            except Exception as e:
                mt5_disabled = True
                disable_reason = f"MT5 disable failed but loss limit exceeded: {str(e)}"
    
    return mt5_disabled, disable_reason


# 5️⃣ UPDATE TRADING DAYS
@transaction.atomic
def update_trading_days(user, data, final_mt5):
    """Update trading days record"""
    try:
        latest_challenge = Challenge.objects.filter(userId=user).order_by("-createdAt").first()
        today = timezone.localdate()
        profitNLoss = data["profitNLoss"]
        
        trading_day_today, created = TradingDays.objects.get_or_create(
            userId=user, 
            challengeId=latest_challenge,
            mt5Account=str(final_mt5), 
            date__date=today,
            defaults={
                "accountType": user.accountType or "", 
                "profitNLoss": str(profitNLoss)
            }
        )
        
        if not created:
            trading_day_today.profitNLoss = str(profitNLoss)
        
        trading_day_today.updatedAt = timezone.now()
        trading_day_today.save()
        
    except Exception as e:
        print(f"[TradingDays Save Error] {e}")


# 6️⃣ DISABLE DUE TO PROFITABLE DAYS
def disable_account_due_to_profitable_days(user, challenge, managerIndex, API_KEY, data, reason=None):
    """Disable account when profitable trading days requirement not met"""
    disable_url = f"{BASE_URL}/api/mt5/EnableProfileAccount"
    params = {"Manager_Index": managerIndex, "MT5Account": str(data.get('mt5Account')), "Status": 0}
    headers = {"x-api-key": API_KEY}
    mt5_disabled = False
    disable_reason = reason or "Profitable trading days not met after completing required days."
    
    try:
        requests.get(disable_url, headers=headers, params=params, timeout=10)
        mt5_disabled = True
        disable_reason = "MT5 disabled because profitable trading days not met"
    except Exception:
        disable_reason = "MT5 disable API failed but profitable trading days not met"
    
    user.mt5Account = None
    user.accountType = None
    user.phase = 0
    user.save()
    
    if challenge:
        challenge.status = "Closed"
        challenge.reason = "Profitable days not met"
        challenge.updatedAt = timezone.now()
        challenge.save()
    
    return mt5_disabled, disable_reason


# 7️⃣ MASTER HELPER (ORCHESTRATES EVERYTHING)
@transaction.atomic
def phase_helper(user, managerIndex, API_KEY):
    """Main orchestration function for phase updates"""
    
    # Step 1: Fetch MT5 data
    data, _, status = fetch_mt5_and_calculate(user, managerIndex, API_KEY)
    if "error" in data:
        return data, status
    
    # Step 2: Get trading day requirements
    latest_challenge = Challenge.objects.filter(userId=user).order_by("-createdAt").first()
    current_phase = int(data.get("currentPhase", 0))
    requiredTradingDays = int(user.passedTradingDays or 0)
    profitableDaysRequired = int(user.profitableTradingDaysRequired or 0)
    
    latest_day = TradingDays.objects.filter(
        userId=user, 
        challengeId=latest_challenge, 
        mt5Account=str(data.get("mt5Account", ""))
    ).order_by("-date").first() if latest_challenge else None
    
    profitableTradingDays = int(latest_day.profitableTradingDays or 0) if latest_day else 0
    completedTradingDays = int(latest_day.requiredTradingDays or 0) if latest_day else 0
    
    remaining_days = max(requiredTradingDays - completedTradingDays, 0)
    needed_profitable = max(profitableDaysRequired - profitableTradingDays, 0)
    
    # Step 3: Check profitable day eligibility
    profit_today = Decimal(str(data["profitNLoss"])) > 0
    phaseMessage = ""
    
    if profitableDaysRequired > 0:
        if profitableTradingDays >= profitableDaysRequired:
            eligible_for_phase_upgrade = True
        elif profitableDaysRequired == 1 and profit_today:
            eligible_for_phase_upgrade = True
            phaseMessage = "Instant phase upgrade: met 1 profitable day requirement (profit made today)."
        else:
            eligible_for_phase_upgrade = False
            phaseMessage = f"Phase upgrade halted: only {profitableTradingDays} profitable days (need {profitableDaysRequired})."
    else:
        eligible_for_phase_upgrade = True
    
    # Step 4: Check if impossible to meet requirements
    if profitableDaysRequired > 0 and requiredTradingDays > 0 and remaining_days < needed_profitable:
        mt5_disabled, disable_reason = disable_account_due_to_profitable_days(
            user, latest_challenge, managerIndex, API_KEY, data,
            reason=f"Impossible to reach required profitable days ({profitableTradingDays}/{profitableDaysRequired})."
        )
        return {"message": disable_reason, "userId": user.id, "mt5Account": None, "phase": current_phase}, 200
    
    # Step 5: Run phase upgrade logic
    if eligible_for_phase_upgrade:
        phase_result = check_and_upgrade_phase(user, data, managerIndex, API_KEY)
    else:
        phase_result = {
            "upgraded": False,
            "newPhase": current_phase,
            "demoOrLive": get_demo_or_live(data["accountType"], current_phase),
            "new_mt5_account": None,
            "new_deposit_id": None,
            "phaseMessage": phaseMessage or "No phase upgrade"
        }
    
    newPhase = phase_result["newPhase"]
    demoOrLive = phase_result["demoOrLive"]
    new_mt5 = phase_result["new_mt5_account"]
    new_dep = phase_result["new_deposit_id"]
    
    if phaseMessage and not phase_result["phaseMessage"].startswith("Phase upgraded"):
        phase_result["phaseMessage"] = phaseMessage
    phaseMessage = phase_result["phaseMessage"]
    
    # Step 6: ALWAYS sync challenges (CRITICAL)
    challenges_updated = sync_challenges(user, data["mt5Account"], newPhase, demoOrLive)
    print(f"[Challenge Sync] Updated {challenges_updated} challenges for user {user.id}")
    
    # Step 7: Update or create transaction
    final_mt5 = new_mt5 or data["mt5Account"]
    txn = update_or_create_transaction(user, data, newPhase, demoOrLive, new_mt5_account=new_mt5)
    print(f"[Transaction Update] Transaction {txn.id} updated for MT5 {final_mt5}")
    
    # Step 8: Check loss limits and disable if needed
    mt5_disabled, disable_reason = check_loss_limits_and_disable(
        user, data, managerIndex, API_KEY, txn, final_mt5
    )
    
    if mt5_disabled:
        phaseMessage += f" | {disable_reason}"
    
    # Step 9: Update trading days
    update_trading_days(user, data, final_mt5)
    
    # Step 10: Build response
    response = {
        "message": (
            phaseMessage
            if "halted" in phaseMessage
            else (
                phaseMessage
                if phase_result["upgraded"]
                else "Phase, type, losses, and days updated successfully"
            )
        ),
        "userId": user.id,
        "mt5Account": data["mt5Account"],
        "profitNLoss %": f"{data['percent']} %",
        "phase": newPhase,
        "profitNLoss": str(data["profitNLoss"]),
        "unrealizedLoss": str(data["unrealized"]),
        "demoOrLive": demoOrLive,
        "overAllLoss": txn.overAllLoss,
        "dailyLoss": txn.dailyLoss,
        "accountType": user.accountType,
        "challengesUpdated": challenges_updated,
        "transactionId": txn.id,
    }
    
    if new_mt5:
        response["newMT5Account"] = new_mt5
    if new_dep:
        response["newDepositId"] = new_dep
    
    return response, 200


# 8️⃣ MAIN API VIEW
class ProfitablePhaseUpdateDaily(APIView):
    def post(self, request):
        # Validate API key
        XAPI_KEY = request.headers.get("x-api-key")
        if not XAPI_KEY:
            return Response({"error": "missing x-api-key"}, status=400)
        if XAPI_KEY != API_KEY:
            return Response({"error": "invalid x-api-key"}, status=400)
        
        # Validate request data
        userId = request.data.get("userId")
        managerIndex = request.data.get("managerIndex")
        if not userId or managerIndex is None:
            return Response({"error": "userId, managerIndex required"}, status=400)
        
        # Get user
        try:
            user = User.objects.select_related().get(id=userId)
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=404)
        
        # Execute phase helper in transaction
        with transaction.atomic():
            resp, status = phase_helper(user, managerIndex, API_KEY)
        
        return Response(resp, status=status)