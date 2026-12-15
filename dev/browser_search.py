"""Searching for a service, in the picker and in Quick add."""

from guides.services import read_json

from .base import BrowserTestCase

NAMES = "#service-picker li:not([hidden]):not(.lg-tile-manual) [data-name]"


class PickerTests(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.open("/subscriptions/add/trial/")

    def type(self, text):
        self.page.fill("#service-search", text)

    def names(self):
        return self.page.locator(NAMES).all_inner_texts()

    def test_the_javascript_gives_the_same_results_as_python(self):
        for case in read_json("search_cases.json"):
            with self.subTest(text=case["text"]):
                self.type(case["text"])
                rows = self.page.locator("#service-picker li[data-slug]:not([hidden])")
                found = rows.evaluate_all("rows => rows.map(row => row.dataset.slug)")
                if "first" in case:
                    self.assertEqual(found[0], case["first"])
                if "last" in case:
                    self.assertEqual(found[-1], case["last"])
                if "only" in case:
                    self.assertCountEqual(found, case["only"])
                if "count" in case:
                    self.assertEqual(len(found), case["count"])
                self.assertLessEqual(set(case.get("has", [])), set(found))

    def test_n_shows_everything_that_starts_with_n(self):
        self.type("N")
        self.assertEqual(self.names(), ["Netflix", "Notion", "NordVPN"])
        self.assertEqual(self.page.inner_text("#service-count"), "3 services")
        marks = self.page.locator(f"{NAMES} mark").all_inner_texts()
        self.assertEqual(marks, ["N", "N", "N"])
        self.picture("picker-n")

    def test_a_match_in_another_name_is_shown(self):
        self.type("hotstar")
        self.assertEqual(self.names(), ["JioHotstar"])
        self.type("openai")
        self.assertEqual(self.names(), ["ChatGPT Plus openai"])

    def test_keyboard_enter_opens_the_first_result(self):
        self.page.focus("#service-search")
        self.page.keyboard.type("n")
        self.page.keyboard.press("ArrowDown")
        self.page.keyboard.press("ArrowRight")
        self.assertIn("Notion", self.page.evaluate("document.activeElement.innerText"))
        self.page.focus("#service-search")
        self.page.keyboard.press("Enter")
        self.page.wait_for_url("**?service=netflix")

    def test_nothing_found_offers_the_typed_text(self):
        self.type("Yoga <b>club")
        self.assertEqual(self.names(), [])
        manual = self.page.locator("[data-manual-tile]")
        self.assertIn('Add "Yoga <b>club" manually', manual.inner_text())
        self.assertEqual(manual.get_attribute("href"), "?custom=Yoga%20%3Cb%3Eclub")

    def test_search_inside_a_category_can_go_on_in_all(self):
        self.page.click("[data-category=design]")
        self.type("netf")
        self.assertIn("No match in this category, 1 service in all", self.page.inner_text("#service-count"))
        self.picture("picker-category")
        self.page.click("[data-all-categories]")
        self.assertEqual(self.names(), ["Netflix"])


class QuickAddTests(BrowserTestCase):
    def setUp(self):
        super().setUp()
        self.open("/")
        self.page.focus("#quick-add")

    def options(self):
        return self.page.locator("#quick-add-list [role=option]").all_inner_texts()

    def test_n_then_the_keyboard(self):
        keys = self.page.keyboard
        keys.type("N")
        self.assertEqual(self.options(), ["Netflix", "Notion", "NordVPN"])
        self.picture("quick-add-n")
        active = "document.getElementById(document.getElementById('quick-add').getAttribute('aria-activedescendant')).innerText"
        self.assertEqual(self.page.evaluate(active), "Netflix")
        keys.press("ArrowDown")
        self.assertEqual(self.page.evaluate(active), "Notion")
        keys.press("Enter")
        self.assertEqual(self.page.input_value("#quick-add"), "Notion, ")
        self.assertFalse(self.page.is_visible("#quick-add-list"))
        keys.type("ends in 5 days, $10")
        keys.press("Enter")
        self.page.wait_for_url("**service=notion**")
        self.assertEqual(self.page.input_value("#id_price"), "10")

    def test_tab_picks_and_escape_closes(self):
        keys = self.page.keyboard
        keys.type("spotf")
        keys.press("Tab")
        self.assertEqual(self.page.input_value("#quick-add"), "Spotify, ")
        self.page.fill("#quick-add", "")
        keys.type("n")
        keys.press("Escape")
        self.assertFalse(self.page.is_visible("#quick-add-list"))
        self.assertEqual(self.page.get_attribute("#quick-add", "aria-expanded"), "false")

    def test_picking_keeps_the_rest_of_the_line(self):
        self.page.fill("#quick-add", "net, trial ends Friday, $15.49")
        for key in ("Home", "ArrowRight", "ArrowRight", "ArrowRight"):
            self.page.keyboard.press(key)
        self.page.keyboard.press("ArrowDown")
        self.page.click("#quick-add-list [role=option]")
        self.assertEqual(
            self.page.input_value("#quick-add"), "Netflix, trial ends Friday, $15.49"
        )

    def test_at_most_six_and_the_number_is_announced(self):
        self.page.keyboard.type("a")
        self.assertLessEqual(len(self.options()), 6)
        self.page.fill("#quick-add", "p")
        self.assertEqual(len(self.options()), 6)
        self.assertIn("the first 6 are shown", self.page.text_content("#quick-add-status"))

    def test_the_whole_name_and_enter_sends_the_line(self):
        self.page.keyboard.type("Netflix")
        self.page.keyboard.press("Enter")
        self.page.wait_for_url("**service=netflix**")


class QuickAddOnAPhoneTests(BrowserTestCase):
    phone = True

    def test_touch_picks_and_targets_are_large(self):
        self.open("/")
        self.page.tap("#quick-add")
        self.page.keyboard.type("n")
        option = self.page.locator("#quick-add-list [role=option]").nth(2)
        self.assertGreaterEqual(option.bounding_box()["height"], 44)
        self.picture("quick-add-phone")
        option.tap()
        self.assertEqual(self.page.input_value("#quick-add"), "NordVPN, ")
