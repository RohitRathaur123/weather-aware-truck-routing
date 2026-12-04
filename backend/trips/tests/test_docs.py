from django.test import SimpleTestCase


class ApiDocsTests(SimpleTestCase):
    def test_schema_lists_every_endpoint(self):
        res = self.client.get("/api/schema/?format=json")
        self.assertEqual(res.status_code, 200)
        paths = res.json()["paths"]
        for endpoint in ("/api/plan/", "/api/geocode/", "/api/health/"):
            self.assertIn(endpoint, paths)
        self.assertIn("requestBody", paths["/api/plan/"]["post"])

    def test_swagger_page_loads(self):
        res = self.client.get("/api/docs/")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "swagger-ui")
