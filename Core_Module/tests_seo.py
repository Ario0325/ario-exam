"""SEO guards for public pages: metadata, canonicals, robots, sitemap and JSON-LD."""
import json
import re
import xml.etree.ElementTree as ET

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from Accounts_Module.models import User
from Exams_Module.models import Exam
from Questions_Module.models import Question
from Questions_Module.payloads import build_payload


def json_ld(html):
    blocks = re.findall(
        r'<script type="application/ld\+json">(.*?)</script>', html, flags=re.S
    )
    return [json.loads(block) for block in blocks]


def heading_tags(html):
    return re.findall(r"<h([1-6])\b", html)


class SeoBaseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.teacher = User.objects.create_user(
            email="seo.teacher@test.local",
            password="TestPass1404!",
            full_name="معلم سئو",
            role=User.Role.TEACHER,
        )
        cls.public_exams = []
        for index in range(11):
            cls.public_exams.append(
                Exam.objects.create(
                    teacher=cls.teacher,
                    slug=f"seo-exam-{index}",
                    title=f"آزمون سئو شماره {index}",
                    description="توضیح کوتاه آزمون برای آزمایش داده‌های ساخت‌یافته و متا.",
                    subject=(
                        Exam.Subject.MATH if index < 4 else Exam.Subject.PROGRAMMING
                    ),
                    level=Exam.Level.INTERMEDIATE,
                    duration_minutes=20,
                    status=Exam.Status.PUBLISHED,
                )
            )
        payload, answer_key = build_payload(
            {
                "type": "single",
                "options": [{"text": "درست", "correct": True}, {"text": "نادرست"}],
            }
        )
        Question.objects.create(
            exam=cls.public_exams[0],
            client_id="seo-q1",
            type="single",
            stem="پرسش آزمایشی سئو",
            points=5,
            position=1,
            payload=payload,
            answer_key=answer_key,
        )
        cls.archived = Exam.objects.create(
            teacher=cls.teacher,
            slug="seo-archived",
            title="آزمون بایگانی‌شده",
            description="آزمون بایگانی‌شده برای بررسی noindex.",
            duration_minutes=20,
            status=Exam.Status.PUBLISHED,
            is_archived=True,
            archived_at=timezone.now(),
        )
        cls.private = Exam.objects.create(
            teacher=cls.teacher,
            slug="seo-private",
            title="آزمون خصوصی",
            description="آزمون خصوصی با کد ورود.",
            duration_minutes=20,
            status=Exam.Status.PUBLISHED,
            is_private=True,
            access_code="ABC123",
        )
        cls.draft = Exam.objects.create(
            teacher=cls.teacher,
            slug="seo-draft",
            title="آزمون پیش‌نویس",
            description="پیش‌نویس منتشرنشده.",
            duration_minutes=20,
            status=Exam.Status.DRAFT,
        )


class HomeSeoTests(SeoBaseTests):
    def test_home_meta_canonical_and_social_tags(self):
        response = self.client.get(reverse("core:home"))
        html = response.content.decode("utf-8")
        self.assertEqual(response.status_code, 200)
        self.assertIn(f'<link rel="canonical" href="{settings.SITE_URL}/">', html)
        self.assertIn('<meta name="robots" content="index, follow">', html)
        self.assertIn('<meta property="og:locale" content="fa_IR">', html)
        self.assertIn('<meta property="og:image:width" content="1200">', html)
        self.assertIn('<meta property="og:image:height" content="630">', html)
        self.assertIn('<meta name="twitter:title"', html)
        self.assertIn('<meta name="twitter:image"', html)
        self.assertIn(f'<meta property="og:url" content="{settings.SITE_URL}/">', html)
        self.assertIn(
            '<meta name="theme-color" content="#070c18" media="(prefers-color-scheme: dark)">',
            html,
        )

    def test_home_structured_data(self):
        html = self.client.get(reverse("core:home")).content.decode("utf-8")
        blocks = json_ld(html)
        self.assertEqual(len(blocks), 1)
        graph = blocks[0]["@graph"]
        types = [item["@type"] for item in graph]
        self.assertEqual(types, ["WebSite", "Organization"])
        action = graph[0]["potentialAction"]
        self.assertEqual(action["@type"], "SearchAction")
        self.assertIn(
            f"{settings.SITE_URL}/exams/?q={{search_term_string}}",
            action["target"]["urlTemplate"],
        )
        self.assertTrue(graph[1]["logo"]["url"].endswith("img/logo-mark.svg"))

    def test_home_heading_order_and_faq_accuracy(self):
        html = self.client.get(reverse("core:home")).content.decode("utf-8")
        tags = heading_tags(html)
        self.assertEqual(tags[0], "1")
        self.assertEqual(tags.count("1"), 1)
        self.assertNotIn("ورود به حساب برای دانشجویان اختیاری است", html)
        self.assertNotIn("در نسخه‌ی نهایی، سیاست‌های دسترسی", html)


class CatalogSeoTests(SeoBaseTests):
    def _html(self, query=""):
        response = self.client.get(reverse("exams:list") + query)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    def test_first_page_is_indexable_with_clean_canonical(self):
        html = self._html()
        self.assertIn(f'<link rel="canonical" href="{settings.SITE_URL}/exams/">', html)
        self.assertIn('<meta name="robots" content="index, follow">', html)

    def test_second_page_is_self_canonical_with_unique_title_and_description(self):
        first = self._html()
        second = self._html("?page=2")
        self.assertIn(
            f'<link rel="canonical" href="{settings.SITE_URL}/exams/?page=2">', second
        )
        self.assertIn("صفحه‌ی ۲", second)
        self.assertNotEqual(
            re.search(r"<title>(.*?)</title>", first, re.S).group(1),
            re.search(r"<title>(.*?)</title>", second, re.S).group(1),
        )

    def test_paginated_item_list_matches_the_visible_exams(self):
        blocks = json_ld(self._html("?page=2"))
        item_list = blocks[0]["mainEntity"]
        self.assertEqual(item_list["numberOfItems"], len(item_list["itemListElement"]))
        self.assertEqual(
            [row["position"] for row in item_list["itemListElement"]],
            list(range(1, len(item_list["itemListElement"]) + 1)),
        )
        self.assertEqual(len(item_list["itemListElement"]), 2)

    def test_facets_canonicalise_to_the_clean_catalog(self):
        html = self._html("?subject=math")
        self.assertIn(f'<link rel="canonical" href="{settings.SITE_URL}/exams/">', html)
        self.assertIn('<meta name="robots" content="index, follow">', html)

    def test_search_results_are_noindex_without_canonical(self):
        html = self._html("?q=python")
        self.assertIn('<meta name="robots" content="noindex, follow">', html)
        self.assertNotIn('rel="canonical"', html)

    def test_personal_saved_filter_is_noindex_without_canonical(self):
        html = self._html("?saved=1")
        self.assertIn('<meta name="robots" content="noindex, follow">', html)
        self.assertNotIn('rel="canonical"', html)

    def test_catalog_jsonld_is_valid_and_contains_exam_urls(self):
        blocks = json_ld(self._html())
        self.assertEqual(blocks[0]["@type"], "CollectionPage")
        urls = [
            row["item"]["url"]
            for row in blocks[0]["mainEntity"]["itemListElement"]
        ]
        self.assertTrue(urls)
        self.assertTrue(all(url.startswith(settings.SITE_URL) for url in urls))
        self.assertIn(f"{settings.SITE_URL}/exams/", blocks[0]["url"])


class ExamDetailSeoTests(SeoBaseTests):
    def test_public_exam_has_canonical_robots_and_rich_structured_data(self):
        exam = self.public_exams[0]
        html = self.client.get(exam.get_absolute_url()).content.decode("utf-8")
        self.assertIn(
            f'<link rel="canonical" href="{settings.SITE_URL}{exam.get_absolute_url()}">',
            html,
        )
        self.assertIn('<meta name="robots" content="index, follow">', html)
        blocks = json_ld(html)
        graph = blocks[0]["@graph"]
        self.assertEqual(
            [item["@type"] for item in graph], ["LearningResource", "BreadcrumbList"]
        )
        resource, breadcrumbs = graph
        self.assertEqual(resource["name"], exam.title)
        self.assertEqual(resource["url"], f"{settings.SITE_URL}{exam.get_absolute_url()}")
        self.assertTrue(resource["image"].endswith("img/art/og-cover.jpg"))
        self.assertIn("datePublished", resource)
        self.assertIn("dateModified", resource)
        self.assertEqual(resource["inLanguage"], "fa-IR")
        self.assertEqual(len(breadcrumbs["itemListElement"]), 3)

    def test_archived_exam_is_noindex_follow(self):
        html = self.client.get(self.archived.get_absolute_url()).content.decode("utf-8")
        self.assertIn('<meta name="robots" content="noindex, follow">', html)

    def test_private_exam_gate_is_noindex_and_has_no_canonical(self):
        response = self.client.get(self.private.get_absolute_url())
        html = response.content.decode("utf-8")
        self.assertEqual(response.status_code, 200)
        self.assertIn('<meta name="robots" content="noindex, nofollow">', html)
        self.assertNotIn('rel="canonical"', html)
        self.assertIn("ورود به آزمون", html)

    def test_draft_is_hidden_from_anonymous_and_noindex_for_its_teacher(self):
        self.assertEqual(self.client.get(self.draft.get_absolute_url()).status_code, 404)
        self.client.force_login(self.teacher)
        html = self.client.get(self.draft.get_absolute_url()).content.decode("utf-8")
        self.assertIn('<meta name="robots" content="noindex, nofollow">', html)


class VerifySeoTests(SeoBaseTests):
    def test_verify_landing_page_is_indexable_with_canonical(self):
        html = self.client.get(reverse("attempts:verify")).content.decode("utf-8")
        self.assertIn(
            f'<link rel="canonical" href="{settings.SITE_URL}/verify/">', html
        )
        self.assertIn('<meta name="robots" content="index, follow">', html)
        self.assertIn("استعلام گواهی پایان دوره", html)

    def test_verify_lookup_is_noindex_without_canonical(self):
        html = self.client.get(
            reverse("attempts:verify") + "?code=ABCDEFGHJK"
        ).content.decode("utf-8")
        self.assertIn('<meta name="robots" content="noindex, nofollow">', html)
        self.assertNotIn('rel="canonical"', html)


class CrawlFilesSeoTests(SeoBaseTests):
    def test_robots_txt_blocks_private_areas_and_allows_noindex_pages(self):
        response = self.client.get(reverse("core:robots"))
        body = response.content.decode("utf-8")
        self.assertEqual(response.status_code, 200)
        for path in [
            "/admin/",
            "/dashboard/",
            "/teacher/",
            "/results/",
            "/attempts/",
            "/practice/",
            "/classes/",
            "/exams/*/take/",
            "/settings/",
            "/notifications/",
            "/healthz/",
            "/readyz/",
            "/media/uploads/",
        ]:
            self.assertIn(f"Disallow: {path}", body)
        # Auth pages carry a noindex meta tag, so crawlers must be able to fetch
        # them and see it instead of being blocked by robots.txt.
        for path in ["/login/", "/register/", "/forgot-password/"]:
            self.assertNotIn(f"Disallow: {path}", body)
        self.assertIn(f"Sitemap: {settings.SITE_URL}/sitemap.xml", body)

    def test_sitemap_uses_canonical_domain_and_public_urls_only(self):
        response = self.client.get(reverse("sitemap"))
        self.assertEqual(response.status_code, 200)
        root = ET.fromstring(response.content)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [node.text for node in root.findall("sm:url/sm:loc", ns)]
        self.assertTrue(locs)
        self.assertTrue(all(loc.startswith(settings.SITE_URL + "/") for loc in locs))
        self.assertIn(f"{settings.SITE_URL}/", locs)
        self.assertIn(f"{settings.SITE_URL}/exams/", locs)
        self.assertIn(f"{settings.SITE_URL}/verify/", locs)
        self.assertIn(f"{settings.SITE_URL}/exams/seo-exam-0/", locs)
        for hidden in [self.archived, self.private, self.draft]:
            self.assertNotIn(f"{settings.SITE_URL}{hidden.get_absolute_url()}", locs)

    def test_health_endpoints_are_noindex(self):
        for name in ("core:healthz", "core:readyz"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")

    def test_manifest_uses_current_brand_colours(self):
        response = self.client.get(reverse("core:manifest"))
        manifest = json.loads(response.content)
        self.assertEqual(manifest["background_color"], "#F5F7FC")
        self.assertEqual(manifest["theme_color"], "#1F4BFF")


class TemplateSeoGuardTests(SeoBaseTests):
    PUBLIC_PAGES = ["/", "/exams/", "/verify/", "/login/", "/register/", "/forgot-password/"]

    def test_public_pages_have_one_h1_and_no_heading_before_it(self):
        for path in self.PUBLIC_PAGES:
            with self.subTest(path=path):
                html = self.client.get(path).content.decode("utf-8")
                tags = heading_tags(html)
                self.assertEqual(tags.count("1"), 1, path)
                self.assertEqual(tags[0], "1", path)

    def test_every_rendered_image_has_alt_and_dimensions(self):
        exam = self.public_exams[0]
        for path in ["/", "/exams/", exam.get_absolute_url(), "/verify/"]:
            with self.subTest(path=path):
                html = self.client.get(path).content.decode("utf-8")
                for tag in re.findall(r"<img\b[^>]*>", html):
                    self.assertIn("alt=", tag)
                    self.assertIn("width=", tag)
                    self.assertIn("height=", tag)

    def test_anonymous_footer_links_only_public_pages(self):
        html = self.client.get(reverse("core:home")).content.decode("utf-8")
        self.assertNotIn('href="/notifications/"', html)
        self.assertNotIn('href="/settings/"', html)
        self.assertIn('href="/verify/"', html)

    def test_auth_pages_are_noindex_and_have_unique_titles(self):
        titles = set()
        for name in ["accounts:login", "accounts:register", "accounts:password_reset"]:
            html = self.client.get(reverse(name)).content.decode("utf-8")
            self.assertIn('<meta name="robots" content="noindex, follow">', html)
            titles.add(re.search(r"<title>(.*?)</title>", html, re.S).group(1))
        self.assertEqual(len(titles), 3)

    def test_404_page_is_noindex_and_returns_404(self):
        response = self.client.get("/definitely-not-a-real-seo-page/")
        html = response.content.decode("utf-8")
        self.assertEqual(response.status_code, 404)
        self.assertIn('<meta name="robots" content="noindex, follow">', html)
        self.assertEqual(heading_tags(html).count("1"), 1)
