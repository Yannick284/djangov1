from django.test import TestCase

from access.models import Level, SectionAccess


class LanguageTests(TestCase):
    def setUp(self):
        SectionAccess.objects.filter(section="articles").update(minimum=Level.PUBLIC)

    def test_french_by_default(self):
        r = self.client.get("/")
        self.assertContains(r, '<html lang="fr">')
        self.assertContains(r, "Des applications web utiles")

    def test_switch_is_remembered(self):
        r = self.client.get("/?lang=en")
        self.assertContains(r, "Useful, well-crafted")
        self.assertEqual(r.cookies["site_lang"].value, "en")
        for url in ["/posts", "/projects/", "/legal/", "/read-later"]:
            self.assertContains(self.client.get(url), '<html lang="en">')
        self.assertContains(self.client.get("/projects/"), "Goals, technology and progress")

    def test_browser_language_and_unknown_value(self):
        self.assertContains(self.client.get("/", HTTP_ACCEPT_LANGUAGE="en-GB"), '<html lang="en">')
        self.assertContains(self.client.get("/?lang=xx"), '<html lang="fr">')

    def test_switch_keeps_search(self):
        self.assertContains(self.client.get("/posts?q=abc"), 'href="?q=abc&amp;lang=en"')
