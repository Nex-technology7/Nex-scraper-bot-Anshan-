"""Repository layer: typed data-access helpers over the ORM models.

All functions accept an AsyncSession so callers control transaction scope.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Sequence

from sqlalchemy import delete, func, select, update

from database.models import (
    AISettings,
    AuthorizedTarget,
    AuthorizedTargetStatus,
    Conversation,
    JobStatus,
    JobType,
    MembershipStatus,
    Message,
    Model,
    Payment,
    PaymentStatus,
    PaymentSettings,
    Plan,
    ScrapingJob,
    SecurityFinding,
    Subscription,
    SubscriptionStatus,
    SystemSetting,
    UsageRecord,
    User,
    utcnow,
)

logger = logging.getLogger(__name__)


# --- Users -----------------------------------------------------------------------


async def get_or_create_user(session, telegram_id, username=None, first_name=None) -> User:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    user = result.scalar_one_or_none()
    if user is None:
        user = User(telegram_id=telegram_id, username=username, first_name=first_name)
        session.add(user)
        await session.flush()
    else:
        if username is not None and user.username != username:
            user.username = username
        if first_name is not None and user.first_name != first_name:
            user.first_name = first_name
        user.last_active = utcnow()
        await session.flush()
    return user


async def get_user_by_telegram_id(session, telegram_id) -> Optional[User]:
    result = await session.execute(select(User).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()


async def set_membership_status(session, user_id, status: MembershipStatus) -> None:
    await session.execute(
        update(User)
        .where(User.id == user_id)
        .values(
            membership_status=status.value,
            membership_verified_at=utcnow() if status == MembershipStatus.VERIFIED else None,
        )
    )
    await session.flush()


async def set_user_banned(session, user_id, banned: bool) -> None:
    await session.execute(update(User).where(User.id == user_id).values(is_banned=banned))
    await session.flush()


async def search_users(session, query, limit: int = 10) -> Sequence[User]:
    stmt = select(User).where((User.username.ilike(f"%{query}%")) | (User.first_name.ilike(f"%{query}%"))).limit(limit)
    result = await session.execute(stmt)
    return result.scalars().all()


async def count_users(session) -> int:
    result = await session.execute(select(func.count(User.id)))
    return result.scalar_one()


async def count_users_by_membership(session, status: MembershipStatus) -> int:
    result = await session.execute(select(func.count(User.id)).where(User.membership_status == status.value))
    return result.scalar_one()


async def count_active_users_since(session, since: datetime) -> int:
    result = await session.execute(select(func.count(User.id)).where(User.last_active >= since))
    return result.scalar_one()


# --- AI settings and models --------------------------------------------------------


async def get_ai_settings(session) -> Optional[AISettings]:
    result = await session.execute(select(AISettings).limit(1))
    return result.scalar_one_or_none()


async def save_ai_api_key(session, encrypted_key: str) -> AISettings:
    row = await get_ai_settings(session)
    if row is None:
        row = AISettings(encrypted_api_key=encrypted_key)
        session.add(row)
    else:
        row.encrypted_api_key = encrypted_key
        row.updated_at = utcnow()
    await session.flush()
    return row


async def set_default_model(session, model_id: str) -> None:
    row = await get_ai_settings(session)
    if row is not None:
        row.default_model = model_id
        row.updated_at = utcnow()
        await session.flush()


async def set_fallback_model(session, model_id: str) -> None:
    row = await get_ai_settings(session)
    if row is not None:
        row.fallback_model = model_id
        row.updated_at = utcnow()
        await session.flush()


async def get_all_models(session) -> Sequence[Model]:
    result = await session.execute(select(Model).order_by(Model.display_name))
    return result.scalars().all()


async def get_enabled_models(session) -> Sequence[Model]:
    result = await session.execute(
        select(Model)
        .where((Model.is_available.is_(True)) & (Model.is_enabled_for_users.is_(True)))
        .order_by(Model.display_name)
    )
    return result.scalars().all()


async def upsert_models(session, models_data: list) -> int:
    count = 0
    for entry in models_data:
        model_id = entry.get("id")
        if not model_id:
            continue
        result = await session.execute(select(Model).where(Model.model_id == model_id))
        existing = result.scalar_one_or_none()
        if existing is None:
            session.add(
                Model(
                    model_id=model_id,
                    display_name=entry.get("display_name") or model_id,
                    provider=entry.get("provider"),
                    is_available=True,
                    is_enabled_for_users=True,
                )
            )
        else:
            existing.display_name = entry.get("display_name") or existing.display_name
            existing.provider = entry.get("provider") or existing.provider
            existing.is_available = True
            existing.discovered_at = utcnow()
        count += 1
    await session.flush()
    return count


async def set_model_enabled(session, model_id: str, enabled: bool) -> bool:
    result = await session.execute(select(Model).where(Model.model_id == model_id))
    model = result.scalar_one_or_none()
    if model is None:
        return False
    model.is_enabled_for_users = enabled
    await session.flush()
    return True


async def delete_model(session, model_id: str) -> None:
    await session.execute(delete(Model).where(Model.model_id == model_id))
    await session.flush()


# --- Conversations and messages -----------------------------------------------------


async def get_active_conversation(session, user_id) -> Optional[Conversation]:
    result = await session.execute(
        select(Conversation)
        .where((Conversation.user_id == user_id) & (Conversation.is_active.is_(True)))
        .order_by(Conversation.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create_conversation(session, user_id, selected_model=None) -> Conversation:
    await session.execute(
        update(Conversation)
        .where((Conversation.user_id == user_id) & (Conversation.is_active.is_(True)))
        .values(is_active=False)
    )
    conversation = Conversation(user_id=user_id, selected_model=selected_model)
    session.add(conversation)
    await session.flush()
    return conversation


async def add_message(session, conversation_id, role: str, content: str) -> Message:
    message = Message(conversation_id=conversation_id, role=role, content=content)
    session.add(message)
    await session.flush()
    return message


async def get_recent_messages(session, conversation_id, limit: int = 20):
    result = await session.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id.desc())
        .limit(limit)
    )
    messages = list(result.scalars().all())
    messages.reverse()
    return messages


async def set_conversation_context(session, conversation_id, website=None, job_id=None) -> None:
    await session.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(active_website=website, active_job_id=job_id, updated_at=utcnow())
    )
    await session.flush()


async def set_conversation_summary(session, conversation_id, summary: str) -> None:
    await session.execute(
        update(Conversation)
        .where(Conversation.id == conversation_id)
        .values(summary=summary, updated_at=utcnow())
    )
    await session.flush()


async def clear_user_conversations(session, user_id) -> None:
    await session.execute(
        update(Conversation)
        .where((Conversation.user_id == user_id) & (Conversation.is_active.is_(True)))
        .values(is_active=False)
    )
    await session.flush()


# --- Plans -------------------------------------------------------------------------


async def get_plans(session, only_enabled: bool = False) -> Sequence[Plan]:
    stmt = select(Plan).order_by(Plan.display_order, Plan.id)
    if only_enabled:
        stmt = stmt.where(Plan.enabled.is_(True))
    result = await session.execute(stmt)
    return result.scalars().all()


async def get_plan(session, plan_id) -> Optional[Plan]:
    result = await session.execute(select(Plan).where(Plan.id == plan_id))
    return result.scalar_one_or_none()


async def get_plan_by_name(session, name: str) -> Optional[Plan]:
    result = await session.execute(select(Plan).where(Plan.name.ilike(name)))
    return result.scalar_one_or_none()


async def update_plan(session, plan_id, values: dict) -> Optional[Plan]:
    plan = await get_plan(session, plan_id)
    if plan is None:
        return None
    for key, value in values.items():
        if hasattr(plan, key):
            setattr(plan, key, value)
    plan.updated_at = utcnow()
    await session.flush()
    return plan


async def seed_default_plans(session) -> None:
    defaults = [
        ("Free", 0.0, 1, {
            "daily_ai_messages": 20, "daily_scrape_jobs": 2, "max_pages_per_scrape": 5,
            "recon_level": "basic", "security_checks": False, "zip_download": False,
            "python_output": False, "individual_files": True, "max_concurrent_jobs": 1,
        }, "Basic AI assistant with limited inspections and scraping."),
        ("Starter", 1500.0, 2, {
            "daily_ai_messages": 200, "daily_scrape_jobs": 10, "max_pages_per_scrape": 15,
            "recon_level": "standard", "security_checks": False, "zip_download": True,
            "python_output": True, "individual_files": True, "max_concurrent_jobs": 1,
        }, "More AI messages, more scraping, HTML/CSS/JS extraction and ZIP downloads."),
        ("Pro", 5000.0, 3, {
            "daily_ai_messages": 1000, "daily_scrape_jobs": 30, "max_pages_per_scrape": 30,
            "recon_level": "advanced", "security_checks": True, "zip_download": True,
            "python_output": True, "individual_files": True, "max_concurrent_jobs": 2,
        }, "Higher limits, deep crawling, advanced recon, security checks for authorized domains."),
        ("Enterprise", 20000.0, 4, {
            "daily_ai_messages": 10000, "daily_scrape_jobs": 100, "max_pages_per_scrape": 30,
            "recon_level": "advanced", "security_checks": True, "zip_download": True,
            "python_output": True, "individual_files": True, "max_concurrent_jobs": 3,
            "premium_models": True,
        }, "Highest configurable limits, priority processing, premium model access."),
    ]
    for name, price, order, limits, description in defaults:
        existing = await get_plan_by_name(session, name)
        if existing is None:
            session.add(Plan(
                name=name, description=description, price=price, currency="NGN",
                billing_period="monthly", feature_limits=limits, enabled=True,
                display_order=order,
            ))
    await session.flush()


# --- Subscriptions ------------------------------------------------------------------


async def get_active_subscription(session, user_id) -> Optional[Subscription]:
    result = await session.execute(
        select(Subscription)
        .where((Subscription.user_id == user_id) & (Subscription.status == SubscriptionStatus.ACTIVE.value))
        .order_by(Subscription.id.desc())
        .limit(1)
    )
    subscription = result.scalar_one_or_none()
    if subscription is not None and subscription.expires_at is not None:
        if subscription.expires_at < utcnow():
            subscription.status = SubscriptionStatus.EXPIRED.value
            await session.flush()
            return None
    return subscription


async def activate_subscription(session, user_id, plan_id, days: int = 30) -> Subscription:
    await session.execute(
        update(Subscription)
        .where((Subscription.user_id == user_id) & (Subscription.status == SubscriptionStatus.ACTIVE.value))
        .values(status=SubscriptionStatus.EXPIRED.value)
    )
    subscription = Subscription(
        user_id=user_id, plan_id=plan_id, status=SubscriptionStatus.ACTIVE.value,
        starts_at=utcnow(), expires_at=utcnow() + timedelta(days=days),
    )
    session.add(subscription)
    await session.flush()
    return subscription


async def deactivate_subscription(session, user_id, status: SubscriptionStatus) -> None:
    await session.execute(
        update(Subscription)
        .where((Subscription.user_id == user_id) & (Subscription.status == SubscriptionStatus.ACTIVE.value))
        .values(status=status.value)
    )
    await session.flush()


# --- Payments -----------------------------------------------------------------------


async def get_payment_settings(session) -> Optional[PaymentSettings]:
    result = await session.execute(select(PaymentSettings).limit(1))
    return result.scalar_one_or_none()


async def save_payment_settings(session, encrypted_public_key, encrypted_secret_key, encrypted_webhook_secret, environment="test", enabled=False) -> PaymentSettings:
    row = await get_payment_settings(session)
    if row is None:
        row = PaymentSettings()
        session.add(row)
    row.encrypted_public_key = encrypted_public_key
    row.encrypted_secret_key = encrypted_secret_key
    row.encrypted_webhook_secret = encrypted_webhook_secret
    row.environment = environment
    row.enabled = enabled
    row.updated_at = utcnow()
    await session.flush()
    return row


async def create_payment(session, user_id, plan_id, reference, amount, currency) -> Payment:
    payment = Payment(
        user_id=user_id, plan_id=plan_id, transaction_reference=reference,
        amount=amount, currency=currency, status=PaymentStatus.PENDING.value,
    )
    session.add(payment)
    await session.flush()
    return payment


async def get_payment_by_reference(session, reference) -> Optional[Payment]:
    result = await session.execute(select(Payment).where(Payment.transaction_reference == reference))
    return result.scalar_one_or_none()


async def mark_payment_verified(session, payment_id, flutterwave_transaction_id) -> None:
    payment = await session.get(Payment, payment_id)
    if payment is not None and payment.status != PaymentStatus.SUCCESSFUL.value:
        payment.flutterwave_transaction_id = flutterwave_transaction_id
        payment.status = PaymentStatus.SUCCESSFUL.value
        payment.verified_at = utcnow()
        await session.flush()


async def mark_payment_status(session, payment_id, status: PaymentStatus) -> None:
    payment = await session.get(Payment, payment_id)
    if payment is not None:
        payment.status = status.value
        await session.flush()


async def list_payments(session, status=None, limit=20) -> Sequence[Payment]:
    stmt = select(Payment).order_by(Payment.id.desc()).limit(limit)
    if status is not None:
        stmt = stmt.where(Payment.status == status)
    result = await session.execute(stmt)
    return result.scalars().all()


async def sum_successful_revenue(session) -> float:
    result = await session.execute(
        select(func.coalesce(func.sum(Payment.amount), 0.0)).where(Payment.status == PaymentStatus.SUCCESSFUL.value)
    )
    return float(result.scalar_one())


# --- Scraping jobs ---------------------------------------------------------------------


async def create_scraping_job(session, user_id, target_url, job_type: JobType) -> ScrapingJob:
    job = ScrapingJob(user_id=user_id, target_url=target_url, job_type=job_type.value)
    session.add(job)
    await session.flush()
    return job


async def get_scraping_job(session, job_id) -> Optional[ScrapingJob]:
    return await session.get(ScrapingJob, job_id)


async def update_job_status(session, job_id, status: JobStatus, error=None, result_path=None) -> None:
    job = await session.get(ScrapingJob, job_id)
    if job is None:
        return
    job.status = status.value
    if error is not None:
        job.error_message = error[:2000]
    if result_path is not None:
        job.result_path = result_path
    if status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
        job.completed_at = utcnow()
    await session.flush()


async def update_job_progress(session, job_id, pages: int, files: int) -> None:
    job = await session.get(ScrapingJob, job_id)
    if job is None:
        return
    job.pages_scraped = pages
    job.files_extracted = files
    await session.flush()


async def count_running_jobs(session) -> int:
    result = await session.execute(select(func.count(ScrapingJob.id)).where(ScrapingJob.status == JobStatus.RUNNING.value))
    return result.scalar_one()


async def count_user_jobs_today(session, user_id) -> int:
    day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    result = await session.execute(
        select(func.count(ScrapingJob.id)).where((ScrapingJob.user_id == user_id) & (ScrapingJob.created_at >= day_start))
    )
    return result.scalar_one()


async def recover_stale_jobs(session, older_than_minutes=60) -> int:
    cutoff = utcnow() - timedelta(minutes=older_than_minutes)
    result = await session.execute(
        update(ScrapingJob)
        .where((ScrapingJob.status == JobStatus.RUNNING.value) & (ScrapingJob.created_at < cutoff))
        .values(status=JobStatus.FAILED.value, error_message="Stale job recovered", completed_at=utcnow())
    )
    await session.flush()
    return result.rowcount or 0


# --- Security findings ---------------------------------------------------------------


async def add_security_finding(session, job_id, severity, finding_name, **kwargs) -> SecurityFinding:
    finding = SecurityFinding(
        job_id=job_id, severity=severity, finding_name=finding_name,
        affected_url=kwargs.get("affected_url"), description=kwargs.get("description"),
        evidence=kwargs.get("evidence"), impact=kwargs.get("impact"),
        remediation=kwargs.get("remediation"), confidence=kwargs.get("confidence", "medium"),
    )
    session.add(finding)
    await session.flush()
    return finding


async def get_job_findings(session, job_id) -> Sequence[SecurityFinding]:
    result = await session.execute(
        select(SecurityFinding).where(SecurityFinding.job_id == job_id).order_by(SecurityFinding.id)
    )
    return result.scalars().all()


# --- Authorized targets ---------------------------------------------------------------


async def create_authorized_target(session, user_id, domain, method="dns_txt") -> AuthorizedTarget:
    token = secrets.token_hex(16)
    target = AuthorizedTarget(
        user_id=user_id, domain=domain, verification_method=method,
        status=AuthorizedTargetStatus.PENDING.value, verification_token=token,
    )
    session.add(target)
    await session.flush()
    return target


async def get_authorized_target(session, user_id, domain) -> Optional[AuthorizedTarget]:
    result = await session.execute(
        select(AuthorizedTarget).where((AuthorizedTarget.user_id == user_id) & (AuthorizedTarget.domain == domain))
    )
    return result.scalar_one_or_none()


async def mark_target_verified(session, target_id) -> None:
    target = await session.get(AuthorizedTarget, target_id)
    if target is not None:
        target.status = AuthorizedTargetStatus.VERIFIED.value
        target.verified_at = utcnow()
        target.expires_at = utcnow() + timedelta(days=365)
        await session.flush()


async def mark_target_revoked(session, target_id) -> None:
    target = await session.get(AuthorizedTarget, target_id)
    if target is not None:
        target.status = AuthorizedTargetStatus.REVOKED.value
        await session.flush()


# --- Usage records --------------------------------------------------------------------


async def record_usage(session, user_id, operation, amount=1) -> None:
    session.add(UsageRecord(user_id=user_id, operation=operation, usage_amount=amount))
    await session.flush()


async def get_usage_today(session, user_id, operation) -> int:
    day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    result = await session.execute(
        select(func.coalesce(func.sum(UsageRecord.usage_amount), 0)).where(
            (UsageRecord.user_id == user_id)
            & (UsageRecord.operation == operation)
            & (UsageRecord.created_at >= day_start)
        )
    )
    return int(result.scalar_one())


# --- System settings ------------------------------------------------------------------


async def get_system_setting(session, key) -> Optional[str]:
    result = await session.execute(select(SystemSetting).where(SystemSetting.setting_key == key))
    row = result.scalar_one_or_none()
    return row.setting_value if row else None


async def set_system_setting(session, key, value) -> None:
    result = await session.execute(select(SystemSetting).where(SystemSetting.setting_key == key))
    row = result.scalar_one_or_none()
    if row is None:
        session.add(SystemSetting(setting_key=key, setting_value=value))
    else:
        row.setting_value = value
        row.updated_at = utcnow()
    await session.flush()