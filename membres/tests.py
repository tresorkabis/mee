from django.db import OperationalError
from django.test import RequestFactory, TestCase

from membres.middleware import DatabaseUnavailableMiddleware


class DatabaseUnavailableMiddlewareTests(TestCase):
    def test_operational_error_returns_503_page(self):
        request = RequestFactory().get("/")
        middleware = DatabaseUnavailableMiddleware(lambda request: None)

        response = middleware.process_exception(
            request,
            OperationalError("database unavailable"),
        )

        self.assertEqual(response.status_code, 503)
        self.assertContains(response, "Connexion à la base de données interrompue")
