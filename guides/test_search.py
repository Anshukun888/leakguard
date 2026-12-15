"""The search rules. The browser check in dev/ runs the same cases through the JavaScript."""

from django.test import TestCase

from .models import Category, Service
from .search import fold, search_services
from .services import match_service, picker_context, read_json, seed_services


def make_service(name, slug, **extra):
    category = Category.objects.get(slug="entertainment")
    return Service.objects.create(
        name=name, slug=slug, category=category, brand_color="#112233", **extra
    )


class FoldTests(TestCase):
    def test_case_accents_and_signs_do_not_matter(self):
        self.assertEqual(fold("  Dísney+ "), ["disney"])
        self.assertEqual(fold("jio-Cinema.Plus"), ["jio", "cinema", "plus"])
        self.assertEqual(fold(None), [])

    def test_other_alphabets_are_kept(self):
        self.assertEqual(len(fold("नेटफ्लिक्स Нетфликс")), 2)


class SearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed_services()

    def slugs(self, text):
        return [service.slug for service in search_services(text)]

    def test_shared_cases(self):
        cases = read_json("search_cases.json")
        self.assertGreaterEqual(len(cases), 30)
        for case in cases:
            with self.subTest(text=case["text"]):
                found = self.slugs(case["text"])
                if "first" in case:
                    self.assertEqual(found[0] if found else None, case["first"])
                if "last" in case:
                    self.assertEqual(found[-1], case["last"])
                if "only" in case:
                    self.assertCountEqual(found, case["only"])
                if "count" in case:
                    self.assertEqual(len(found), case["count"])
                self.assertLessEqual(set(case.get("has", [])), set(found))

    def test_order_is_exact_start_word_alias_inside_typo(self):
        Service.objects.all().delete()
        make_service("Zolna", "typo", sort_order=1)
        make_service("My Azolla", "inside", sort_order=2)
        make_service("Alpha", "alias", aliases="zolla club", sort_order=3)
        make_service("The Zolla", "word", sort_order=4)
        make_service("Zolla Max", "start", sort_order=5)
        make_service("Zolla", "exact", sort_order=6)
        self.assertEqual(
            self.slugs("zolla"), ["exact", "start", "word", "alias", "inside", "typo"]
        )

    def test_ties_go_by_sort_order_and_then_by_name(self):
        Service.objects.all().delete()
        for name, order in (("Nb", 2), ("Nc", 1), ("Na", 2)):
            make_service(name, name.lower(), sort_order=order)
        self.assertEqual(self.slugs("n"), ["nc", "na", "nb"])

    def test_hidden_services_never_appear(self):
        Service.objects.filter(slug="netflix").update(is_active=False)
        for text in ("", "n", "netflix", "netflx", "flix"):
            self.assertNotIn("netflix", self.slugs(text))

    def test_quick_add_takes_what_the_list_shows_first(self):
        for case in read_json("search_cases.json"):
            match = match_service(case["text"])
            if match:
                with self.subTest(text=case["text"]):
                    self.assertEqual(match.slug, self.slugs(case["text"])[0])

    def test_one_letter_that_fits_many_is_not_a_match(self):
        self.assertIsNone(match_service("n"))

    def test_the_browser_gets_the_rules_and_the_services_in_order(self):
        data = picker_context()["search_data"]
        self.assertEqual(data["rules"]["contains_from"], 3)
        self.assertEqual(data["services"][0]["slug"], "netflix")
        self.assertIn("gpt", next(s for s in data["services"] if s["slug"] == "chatgpt-plus")["aliases"])
