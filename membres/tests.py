from django.db import OperationalError
from django.test import RequestFactory, TestCase

from membres.middleware import DatabaseUnavailableMiddleware
from membres.models import Utilisateur
from membres.forms import InscriptionEnseignantForm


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


class InscriptionEnseignantTests(TestCase):
    def test_registration_creates_inactive_teacher(self):
        form = InscriptionEnseignantForm(data={
            "first_name": "Marie",
            "last_name": "Kabila",
            "email": "marie@example.com",
            "matricule_esforca": "ENS-001",
            "telephone": "+243 000 000 000",
            "etablissement": "École Exemple",
            "date_embauche": "2026-01-01",
            "password1": "UnMotDePasse-Securise-123",
            "password2": "UnMotDePasse-Securise-123",
        })

        self.assertTrue(form.is_valid(), form.errors)
        utilisateur = form.save()
        self.assertFalse(utilisateur.is_active)
        self.assertEqual(utilisateur.role, "ENSEIGNANT")
        self.assertTrue(utilisateur.check_password("UnMotDePasse-Securise-123"))
