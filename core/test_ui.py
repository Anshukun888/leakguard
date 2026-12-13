from django.template import Context, Template
from django.test import SimpleTestCase

from core.templatetags.ui import ring, sparkline


def render(text, **context):
    return Template("{% load ui %}" + text).render(Context(context))


class IconTests(SimpleTestCase):
    def test_an_icon_is_hidden_from_screen_readers(self):
        html = render('{% icon "bell" %}')
        self.assertIn("icons/lucide.svg#bell", html)
        self.assertIn('aria-hidden="true"', html)

    def test_an_icon_with_a_label_is_an_image(self):
        html = render('{% icon "bell" label="Reminders" %}')
        self.assertIn('role="img"', html)
        self.assertIn('aria-label="Reminders"', html)

    def test_an_icon_that_is_not_in_the_file_is_an_error(self):
        with self.assertRaisesMessage(ValueError, "no-such-icon"):
            render('{% icon "no-such-icon" %}')


class SparklineTests(SimpleTestCase):
    def test_goes_from_left_to_right_with_the_highest_value_at_the_top(self):
        self.assertEqual(sparkline([0, 10, 5])["line"], "M0,30 L50,2 L100,16")

    def test_equal_values_give_a_flat_line(self):
        self.assertEqual(sparkline([4, 4, 4])["line"], "M0,16 L50,16 L100,16")

    def test_one_value_or_none_draws_no_line(self):
        self.assertEqual(sparkline([4])["line"], "")
        self.assertNotIn("<path", render("{% sparkline values %}", values=[]))


class RingTests(SimpleTestCase):
    def test_one_segment_for_each_trial(self):
        self.assertEqual(ring(2, 3)["segments"], [True, True, False])

    def test_no_trials_gives_an_empty_ring(self):
        self.assertEqual(ring(0, 0)["segments"], [])
        self.assertIn("<svg", render("{% ring 0 0 %}"))

    def test_many_trials_become_one_smooth_ring(self):
        result = ring(10, 40)
        self.assertEqual(result["segments"], [])
        self.assertEqual(result["percent"], 25)
