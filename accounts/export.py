"""For "Download my data" in the profile: everything LeakGuard has about one person, as JSON."""

from django.utils import timezone

from reminders.services import settings_for


def my_data(user):
    settings = settings_for(user)
    subscriptions = user.subscriptions.select_related("service").prefetch_related("reminders")
    return {
        "downloaded_at": timezone.now(),
        "account": {
            "email": user.email,
            "name": user.first_name,
            "created_at": user.created_at,
            "last_login": user.last_login,
            "connected_to_google": user.google_id is not None,
        },
        "settings": {
            "email_reminders": settings.email_enabled,
            "phone_alerts": settings.push_enabled,
            "trial_3_days_before": settings.trial_3d,
            "trial_1_day_before": settings.trial_1d,
            "trial_final_day": settings.trial_day_of,
            "renewal_days_before": settings.renewal_days,
            "send_time": settings.send_time,
            "time_zone": settings.timezone,
            "reminder_email": settings.address,
        },
        # Not the push address: whoever has it can send alerts to the device.
        "devices": [
            {
                "name": device.name,
                "added_at": device.created_at,
                "last_alert_at": device.last_success_at,
            }
            for device in user.push_devices.all()
        ],
        "subscriptions": [subscription_data(item) for item in subscriptions],
        "feedback": list(user.feedback.values("rating", "message", "created_at")),
    }


def subscription_data(item):
    return {
        "name": item.display_name,
        "kind": item.get_kind_display(),
        "category": item.category_name,
        "price": item.price,
        "currency": item.currency,
        "billing_cycle": item.billing_cycle,
        "trial_ends_at": item.trial_end_at,
        "next_charge_date": item.next_charge_date,
        "state": item.get_state_display(),
        "decided_at": item.decision_at,
        "reminders_off": item.mute_reminders,
        "added_at": item.created_at,
        "reminders": [
            {
                "type": reminder.get_type_display(),
                "planned_for": reminder.remind_at,
                "status": reminder.get_status_display(),
                "sent_at": reminder.sent_at,
            }
            for reminder in item.reminders.all()
        ],
    }
