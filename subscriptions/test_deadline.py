from datetime import datetime, time, timedelta
from decimal import Decimal

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.utils import timezone

from .deadline import deadline
from .models import Subscription


def trial(days, name="Netflix", price="10.00", currency="USD"):
    end = datetime.combine(timezone.localdate() + timedelta(days=days), time(23, 59))
    return Subscription(
        kind="trial",
        custom_name=name,
        price=Decimal(price),
        currency=currency,
        trial_end_at=timezone.make_aware(end),
    )


class DeadlineTests(SimpleTestCase):
    def lanes(self, *days):
        return {flag["day"]: flag["lane"] for flag in deadline([trial(d) for d in days])["flags"]}

    def test_starts_today_and_has_30_days(self):
        days = deadline([])["days"]
        self.assertEqual(len(days), 30)
        self.assertEqual(days[0]["date"], timezone.localdate())

    def test_leaves_out_trials_after_the_last_day(self):
        self.assertEqual([f["day"] for f in deadline([trial(29), trial(30)])["flags"]], [29])

    def test_flags_far_apart_share_the_lowest_lane(self):
        self.assertEqual(self.lanes(0, 8, 16), {0: 0, 8: 0, 16: 0})

    def test_of_two_close_flags_the_earlier_one_is_higher(self):
        self.assertEqual(self.lanes(3, 5), {3: 1, 5: 0})

    def test_trials_on_the_same_day_stack(self):
        line = deadline([trial(3, "Netflix"), trial(3, "Spotify"), trial(3, "Canva")])
        self.assertEqual(sorted(flag["lane"] for flag in line["flags"]), [0, 1, 2])
        self.assertEqual(line["lanes"], 3)

    def test_flags_near_the_end_open_to_the_left(self):
        flags = deadline([trial(10), trial(28)])["flags"]
        self.assertEqual([flag["flipped"] for flag in flags], [False, True])

    def test_a_long_name_gets_a_wider_flag_that_still_covers_nothing(self):
        line = deadline([trial(3, "YouTube Premium"), trial(8, "Netflix")])
        self.assertEqual([flag["width"] for flag in line["flags"]], [6, 5])
        self.assertEqual([flag["lane"] for flag in line["flags"]], [1, 0])

    def test_flags_are_in_date_order_for_the_keyboard(self):
        flags = deadline([trial(9), trial(2), trial(5)])["flags"]
        self.assertEqual([flag["day"] for flag in flags], [2, 5, 9])

    def test_week_amounts_count_the_next_7_days_per_currency(self):
        line = deadline([trial(1), trial(6, price="650", currency="NPR"), trial(7)])
        self.assertEqual(line["week_amounts"], "$10.00 and Rs\xa0650")
        self.assertEqual(line["week_count"], 2)

    def test_the_label_of_a_flag_says_everything(self):
        html = render_to_string(
            "components/deadline.html", {"line": deadline([trial(2)]), "line_id": "x"}
        )
        self.assertIn("Netflix, $10.00, 2 days left", html)
