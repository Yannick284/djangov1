from datetime import date

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from blog.models import Post, Project

from .models import CLOSE_GROUP, Level, SectionAccess

TOOL_PAGES = ["/reels/", "/immo/properties/", "/dividends/", "/baby/"]


class AccessTests(TestCase):
    def setUp(self):
        # Articles ouverts ici : on vérifie la règle « privé = proches ».
        SectionAccess.objects.filter(section="articles").update(minimum=Level.PUBLIC)
        self.member = User.objects.create_user("new", "new@example.com", "pw-new-12345")
        self.close = User.objects.create_user("friend", "friend@example.com", "pw-friend-123")
        self.close.groups.add(Group.objects.get_or_create(name=CLOSE_GROUP)[0])
        self.admin = User.objects.create_superuser("root", "root@example.com", "pw-root-12345")
        self.post = Post.objects.create(title="Secret", excerpt="x", content="x", is_public=False)
        self.project = Project.objects.create(title="Caché", slug="cache", summary="x", is_public=False)

    def status(self, url, user=None):
        self.client.logout()
        if user:
            self.client.force_login(user)
        return self.client.get(url).status_code

    def test_visitor_is_sent_to_login_everywhere_private(self):
        for url in TOOL_PAGES + ["/cv/", "/baby/journal/", "/baby/export/events.csv", "/profil/"]:
            self.assertEqual(self.status(url), 302, url)

    def test_private_content_needs_close_level(self):
        urls = [reverse("post-detail-page", args=[self.post.slug]),
                reverse("project-detail", args=[self.project.slug])]
        for url in urls:
            self.assertEqual(self.status(url), 404)
            self.assertEqual(self.status(url, self.member), 404)
            self.assertEqual(self.status(url, self.close), 200)
        for page in ["/", "/posts", "/projects/"]:
            self.client.force_login(self.member)
            body = self.client.get(page).content.decode()
            self.assertNotIn("Secret", body, page)
            self.assertNotIn("Caché", body, page)

    def test_new_account_can_open_tools_but_not_cv(self):
        for url in TOOL_PAGES:
            self.assertEqual(self.status(url, self.member), 200, url)
        self.assertEqual(self.status("/cv/", self.member), 404)
        self.assertEqual(self.status("/cv/", self.close), 200)

    def test_level_is_changed_from_admin_settings(self):
        SectionAccess.objects.update_or_create(section="immo", defaults={"minimum": Level.ADMIN})
        self.assertEqual(self.status("/immo/properties/", self.close), 404)
        self.assertEqual(self.status("/immo/properties/new/", self.member), 404)
        self.assertEqual(self.status("/immo/properties/", self.admin), 200)
        SectionAccess.objects.update_or_create(section="cv", defaults={"minimum": Level.PUBLIC})
        self.assertEqual(self.status("/cv/"), 200)

    def test_links_follow_the_level(self):
        body = self.client.get("/").content.decode()
        for url in ["/cv/", "/reels/", "/immo/properties/", "/dividends/", "/baby/"]:
            self.assertNotIn(f'href="{url}"', body, url)
        self.assertNotIn("me.png", body)

    def test_admin_pages_work(self):
        self.client.force_login(self.admin)
        for url in ["/admin/access/sectionaccess/", "/admin/auth/user/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.client.post("/admin/auth/user/", {"action": "make_close", "_selected_action": [self.member.pk]})
        self.assertTrue(self.member.groups.filter(name=CLOSE_GROUP).exists())


class ArticlesHiddenTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("new", "new@example.com", "pw-new-12345")
        self.admin = User.objects.create_superuser("root", "root@example.com", "pw-root-12345")
        self.post = Post.objects.create(title="Mon article", excerpt="x", content="x", is_public=True)
        self.urls = ["/posts", f"/posts/{self.post.slug}", "/read-later", "/rss.xml"]

    def test_only_admin_sees_articles(self):
        for url in self.urls:
            self.assertEqual(self.client.get(url).status_code, 302, url)
        self.assertNotContains(self.client.get("/"), "Mon article")
        self.assertNotContains(self.client.get("/"), 'href="/posts"')
        self.client.force_login(self.member)
        for url in self.urls:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertNotContains(self.client.get("/"), "Mon article")
        self.client.force_login(self.admin)
        for url in self.urls:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertContains(self.client.get("/"), "Mon article")

    def test_can_be_reopened_from_admin(self):
        SectionAccess.objects.filter(section="articles").update(minimum=Level.PUBLIC)
        self.assertContains(self.client.get("/"), "Mon article")
