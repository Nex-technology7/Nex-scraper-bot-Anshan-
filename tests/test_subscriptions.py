"""Tests for database models, repositories, plans, subscriptions and usage."""
from __future__ import annotations

from datetime import timedelta

import pytest

from database import repositories as repo
from database.models import (
    JobStatus,
    JobType,
    MembershipStatus,
    PaymentStatus,
    SubscriptionStatus,
    utcnow,
)


@pytest.mark.asyncio
async def test_get_or_create_user(db_session):
    user = await repo.get_or_create_user(db_session, 100001, username="alice", first_name="Alice")
    assert user.telegram_id == 100001
    assert user.membership_status == MembershipStatus.PENDING.value

    user2 = await repo.get_or_create_user(db_session, 100001, username="alice2")
    assert user2.id == user.id
    assert user2.username == "alice2"

    await db_session.commit()


@pytest.mark.asyncio
async def test_seed_default_plans(db_session):
    plans = await repo.get_plans(db_session, only_enabled=True)
    assert [p.name for p in plans] == ["Free", "Starter", "Pro", "Enterprise"]
    free = plans[0]
    assert free.price == 0.0
    assert free.currency == "NGN"
    assert free.feature_limits["daily_ai_messages"] == 20


@pytest.mark.asyncio
async def test_subscription_activation_and_expiry(db_session):
    user = await repo.get_or_create_user(db_session, 100002)
    plan = await repo.get_plan_by_name(db_session, "Pro")
    sub = await repo.activate_subscription(db_session, user.id, plan.id, days=30)
    assert sub.status == SubscriptionStatus.ACTIVE.value

    active = await repo.get_active_subscription(db_session, user.id)
    assert active is not None and active.plan_id == plan.id

    active.expires_at = utcnow() - timedelta(days=1)
    await db_session.commit()
    assert await repo.get_active_subscription(db_session, user.id) is None


@pytest.mark.asyncio
async def test_payment_flow(db_session):
    user = await repo.get_or_create_user(db_session, 100003)
    plan = await repo.get_plan_by_name(db_session, "Starter")
    payment = await repo.create_payment(db_session, user.id, plan.id, "TX-TEST-001", plan.price, "NGN")
    assert payment.status == PaymentStatus.PENDING.value

    await repo.mark_payment_verified(db_session, payment.id, "FLW-123")
    fetched = await repo.get_payment_by_reference(db_session, "TX-TEST-001")
    assert fetched.status == PaymentStatus.SUCCESSFUL.value
    assert fetched.flutterwave_transaction_id == "FLW-123"

    await repo.mark_payment_verified(db_session, payment.id, "FLW-999")
    fetched = await repo.get_payment_by_reference(db_session, "TX-TEST-001")
    assert fetched.flutterwave_transaction_id == "FLW-123"

    revenue = await repo.sum_successful_revenue(db_session)
    assert revenue == plan.price


@pytest.mark.asyncio
async def test_conversation_memory(db_session):
    user = await repo.get_or_create_user(db_session, 100004)
    conv = await repo.create_conversation(db_session, user.id)
    await repo.add_message(db_session, conv.id, "user", "Scrape this: https://example.com")
    await repo.add_message(db_session, conv.id, "assistant", "I've received your website.")
    await repo.set_conversation_context(db_session, conv.id, "https://example.com", None)

    messages = await repo.get_recent_messages(db_session, conv.id)
    assert len(messages) == 2
    assert messages[0].role == "user"

    refreshed = await repo.get_active_conversation(db_session, user.id)
    assert refreshed.active_website == "https://example.com"

    conv2 = await repo.create_conversation(db_session, user.id)
    assert conv2.is_active is True
    assert conv.is_active is False


@pytest.mark.asyncio
async def test_usage_tracking(db_session):
    user = await repo.get_or_create_user(db_session, 100005)
    for _ in range(3):
        await repo.record_usage(db_session, user.id, "ai_message")
    assert await repo.get_usage_today(db_session, user.id, "ai_message") == 3
    assert await repo.get_usage_today(db_session, user.id, "scrape") == 0


@pytest.mark.asyncio
async def test_scraping_job_lifecycle(db_session):
    user = await repo.get_or_create_user(db_session, 100006)
    job = await repo.create_scraping_job(db_session, user.id, "https://example.com", JobType.CRAWL)
    await repo.update_job_progress(db_session, job.id, pages=5, files=12)
    await repo.update_job_status(db_session, job.id, JobStatus.COMPLETED, result_path="/tmp/x.zip")

    fetched = await repo.get_scraping_job(db_session, job.id)
    assert fetched.status == JobStatus.COMPLETED.value
    assert fetched.pages_scraped == 5
    assert fetched.files_extracted == 12
    assert fetched.completed_at is not None


@pytest.mark.asyncio
async def test_models_upsert(db_session):
    stored = await repo.upsert_models(
        db_session,
        [
            {"id": "model-a", "display_name": "Model A", "provider": "openai"},
            {"id": "model-b", "display_name": "Model B"},
        ],
    )
    assert stored == 2
    await repo.set_model_enabled(db_session, "model-a", False)
    enabled = await repo.get_enabled_models(db_session)
    assert [m.model_id for m in enabled] == ["model-b"]