"""A new person, from the landing page to their first trial. The test server has DEBUG=False.

Also measures what a person with a keyboard, a screen reader or a thumb needs.
"""

import re

from django.core import mail
from django.test import override_settings

from .base import BrowserTestCase

READY = "navigator.serviceWorker.ready.then(() => true)"
PASSWORD = "Annapurna-5-view"
# Contrast, names and sizes of everything that is visible. Returns a list of problems.
AUDIT = """() => {
  const problems = [];
  const canvas = document.createElement("canvas").getContext("2d", {willReadFrequently: true});
  const rgba = (colour) => {
    canvas.clearRect(0, 0, 1, 1); canvas.fillStyle = colour; canvas.fillRect(0, 0, 1, 1);
    const [r, g, b, a] = canvas.getImageData(0, 0, 1, 1).data; return [r, g, b, a / 255];
  };
  const light = ([r, g, b]) => {
    const [x, y, z] = [r, g, b].map((v) => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return 0.2126 * x + 0.7152 * y + 0.0722 * z;
  };
  const behind = (item) => {
    for (; item; item = item.parentElement) {
      const colour = rgba(getComputedStyle(item).backgroundColor);
      if (colour[3] > 0.95) return colour;
    }
    return [255, 255, 255, 1];
  };
  const seen = (item) => item.checkVisibility({opacityProperty: true, visibilityProperty: true}) &&
    item.getBoundingClientRect().width > 1;
  for (const item of document.querySelectorAll("body *")) {
    const text = [...item.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!text || !seen(item) || item.closest("svg, [aria-hidden=true]")) continue;
    const style = getComputedStyle(item);
    const [a, b] = [light(rgba(style.color)), light(behind(item))].sort((x, y) => y - x);
    const ratio = (a + 0.05) / (b + 0.05);
    const large = parseFloat(style.fontSize) >= 24 || (parseFloat(style.fontSize) >= 18.66 && style.fontWeight >= 700);
    if (ratio < (large ? 3 : 4.5)) problems.push(`contrast ${ratio.toFixed(2)}: ${item.textContent.trim().slice(0, 40)}`);
  }
  for (const item of document.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea")) {
    if (!seen(item)) continue;
    const name = item.getAttribute("aria-label") || item.labels?.[0]?.textContent.trim() || item.textContent.trim() ||
      item.querySelector("[aria-label], img[alt]:not([alt=''])");
    if (!name) problems.push(`no name: ${item.outerHTML.slice(0, 90)}`);
    if (item.matches(".lg-switch") && getComputedStyle(item, "::after").inset === "-10px") continue; // 44 px to touch
    const box = (item.closest("label") || item).getBoundingClientRect();
    const isInText = getComputedStyle(item).display === "inline";
    if (innerWidth < 500 && !isInText && box.height < 43.5) problems.push(`${Math.round(box.height)} px high: ${item.outerHTML.slice(0, 90)}`);
  }
  const ids = [...document.querySelectorAll("[id]")].map((i) => i.id);
  ids.filter((id, i) => ids.indexOf(id) !== i).forEach((id) => problems.push(`id twice: ${id}`));
  for (const item of document.querySelectorAll("[aria-describedby], [aria-labelledby], [aria-controls]"))
    for (const name of ["aria-describedby", "aria-labelledby", "aria-controls"])
      for (const id of (item.getAttribute(name) || "").split(/\\s+/).filter(Boolean))
        if (!document.getElementById(id)) problems.push(`${name} points to nothing: ${id}`);
  if (document.querySelectorAll("h1").length !== 1) problems.push("not exactly one h1");
  let last = 0;
  for (const h of document.querySelectorAll("h1, h2, h3, h4")) {
    if (!seen(h)) continue;
    const level = Number(h.tagName[1]);
    if (last && level > last + 1) problems.push(`h${last} then h${level}: ${h.textContent.trim().slice(0, 40)}`);
    last = level;
  }
  if (document.documentElement.scrollWidth > innerWidth) problems.push("the page scrolls sideways");
  return problems;
}"""
PUBLIC = ["/accounts/signup/", "/accounts/verify/", "/accounts/login/", "/privacy/", "/terms/"]
PRIVATE = ["/", "/reminders/settings/", "/accounts/profile/", "/accounts/password/"]


@override_settings(CONTACT_EMAIL="help@example.com")
class NewPersonTests(BrowserTestCase):
    def test_from_the_landing_page_to_the_first_trial(self):
        page = self.page
        self.context.clear_cookies()
        self.open("/")
        self.assertIn("Cancel before the charge", page.inner_text("h1"))
        self.open("/accounts/signup/")
        page.fill("[name=email]", "new@example.com")
        page.fill("[name=password1]", PASSWORD)
        page.fill("[name=password2]", PASSWORD)
        page.get_by_role("button", name="Create account").click()
        page.get_by_text("Tick this box to create an account.").wait_for()
        self.picture("signup")
        page.fill("[name=password1]", PASSWORD)
        page.fill("[name=password2]", PASSWORD)
        page.check("[name=agree]")
        page.get_by_role("button", name="Create account").click()
        page.get_by_text("new@example.com").wait_for()
        self.picture("verify-sent")

        link = re.search(r"/accounts/verify/\S+/", mail.outbox[-1].body)[0]
        self.open(link)
        page.get_by_text("Email confirmed. You can log in now.").wait_for()
        page.fill("[name=username]", "new@example.com")
        page.fill("[name=password]", PASSWORD)
        page.get_by_role("button", name="Log in").click()
        page.get_by_text("Add your first free trial").wait_for()
        page.locator("#quick-add").press_sequentially("N")
        names = page.locator("#quick-add-list [role=option]").all_inner_texts()
        self.assertEqual([name.split("\n")[0] for name in names], ["Netflix", "Notion", "NordVPN"])

    def test_chrome_accepts_the_manifest_and_the_service_worker(self):
        self.open("/")
        self.page.evaluate(READY)
        self.assertEqual(
            self.page.evaluate("navigator.serviceWorker.controller?.state ?? 'activated'"),
            "activated",
        )
        chrome = self.context.new_cdp_session(self.page)
        answer = chrome.send("Page.getAppManifest")
        self.assertEqual(answer["errors"], [])
        self.assertTrue(answer["url"].endswith("/manifest.webmanifest"))
        problems = chrome.send("Page.getInstallabilityErrors")["installabilityErrors"]
        # A test window counts as private, where nothing can be installed.
        self.assertEqual([p for p in problems if p["errorId"] != "in-incognito"], [])


@override_settings(CONTACT_EMAIL="help@example.com")
class AuditTests(BrowserTestCase):
    def test_every_new_page(self):
        for url in PRIVATE:
            with self.subTest(url):
                self.open(url)
                self.page.wait_for_timeout(300)
                self.assertEqual(self.page.evaluate(AUDIT), [])
                self.picture(self.name(url))
        self.open("/")
        self.page.locator("#quick-add").press_sequentially("N")
        self.page.locator("#quick-add-list").wait_for()
        self.assertEqual(self.page.evaluate(AUDIT), [])
        self.context.clear_cookies()
        for url in PUBLIC:
            with self.subTest(url):
                self.open(url)
                self.page.wait_for_timeout(300)
                self.assertEqual(self.page.evaluate(AUDIT), [])
                self.picture(self.name(url))

    def name(self, url):
        return f"page{url.replace('/', '-')}{'phone' if self.phone else 'wide'}"


class PhoneAuditTests(AuditTests):
    phone = True
