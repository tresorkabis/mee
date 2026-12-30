from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib import messages
from django.core.mail import send_mail
from django.conf import settings
import smtplib
from .models import (
    Utilisateur,
    Adresse,
    Contrat,
    Cotisation,
    Remboursement,
)


class AdresseInline(admin.TabularInline):
    model = Adresse
    extra = 1


@admin.register(Utilisateur)
class UtilisateurAdmin(UserAdmin):
    list_display = [
        "email",
        "nom_complet",
        "role",
        "matricule_esforca",
        "etablissement",
        "is_staff",
        "is_active",
    ]
    list_filter = ["role", "is_staff", "is_active", "date_embauche"]
    search_fields = ["email", "nom_complet", "matricule_esforca", "etablissement"]
    ordering = ["email"]

    fieldsets = UserAdmin.fieldsets + (
        ("Mutuelle ESFORCA", {
            "fields": ("role", "matricule_esforca", "telephone", "etablissement", "date_embauche")
        }),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Mutuelle ESFORCA", {
            "fields": ("role", "matricule_esforca", "telephone", "etablissement", "date_embauche")
        }),
    )

    inlines = [AdresseInline]

    @admin.action(description="Approuver les inscriptions sélectionnées")
    def approuver_enseignants(self, request, queryset):
        approved_count = 0
        email_failures = 0
        for utilisateur in queryset.filter(role="ENSEIGNANT", is_active=False):
            utilisateur.is_active = True
            utilisateur.save(update_fields=["is_active"])
            try:
                send_mail(
                    subject="Votre inscription à la Mutuelle ESFORCA a été approuvée",
                    message=(
                        f"Bonjour {utilisateur.nom_complet},\n\n"
                        "Votre inscription a été approuvée. "
                        "Vous pouvez maintenant vous connecter à l'application ESFORCA.\n\n"
                        "Cordialement,\nLa Mutuelle ESFORCA"
                    ),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[utilisateur.email],
                    fail_silently=False,
                )
                approved_count += 1
            except (smtplib.SMTPException, OSError):
                email_failures += 1
        self.message_user(
            request,
            f"{approved_count} inscription(s) approuvée(s).",
        )
        if email_failures:
            self.message_user(
                request,
                f"{email_failures} e-mail(s) d'approbation n'ont pas pu être envoyés.",
                level=messages.WARNING,
            )

    actions = ["approuver_enseignants"]


@admin.register(Adresse)
class AdresseAdmin(admin.ModelAdmin):
    list_display = ["utilisateur", "rue", "ville", "pays"]
    list_filter = ["pays"]
    search_fields = ["rue", "ville", "pays", "utilisateur__email"]
    ordering = ["-id"]


class CotisationInline(admin.TabularInline):
    model = Cotisation
    extra = 0


@admin.register(Contrat)
class ContratAdmin(admin.ModelAdmin):
    list_display = [
        "numero_contrat",
        "utilisateur",
        "date_debut",
        "date_fin",
        "montant_cotisation_mensuelle",
        "statut",
    ]
    list_filter = ["statut", "date_debut"]
    search_fields = ["numero_contrat", "utilisateur__email", "utilisateur__nom_complet"]
    inlines = [CotisationInline]


@admin.register(Cotisation)
class CotisationAdmin(admin.ModelAdmin):
    list_display = [
        "contrat",
        "mois",
        "annee",
        "montant",
        "date_echeance",
        "est_payee",
        "date_paiement",
    ]
    list_filter = ["est_payee", "annee", "mois"]
    search_fields = ["contrat__numero_contrat", "reference_paiement"]
    ordering = ["-annee", "-mois"]


@admin.register(Remboursement)
class RemboursementAdmin(admin.ModelAdmin):
    list_display = [
        "numero_demande",
        "utilisateur",
        "date_soins",
        "montant_demande",
        "montant_rembourse",
        "statut",
        "date_demande",
    ]
    list_filter = ["statut", "date_demande"]
    search_fields = [
        "numero_demande",
        "utilisateur__email",
        "utilisateur__nom_complet",
        "motif_refus",
    ]
    ordering = ["-date_demande"]
    readonly_fields = ["date_demande"]