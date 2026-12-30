from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class Utilisateur(AbstractUser):
    """Utilisateur de la mutuelle ESFORCA : administrateur ou enseignant."""

    ROLE_CHOICES = [
        ("ADMINISTRATEUR", "Administrateur"),
        ("ENSEIGNANT", "Enseignant"),
    ]

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="ENSEIGNANT")
    matricule_esforca = models.CharField(max_length=20, unique=True, blank=True)
    telephone = models.CharField(max_length=20, blank=True)
    etablissement = models.CharField(max_length=200, blank=True)
    date_embauche = models.DateField(null=True, blank=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username", "role"]

    class Meta:
        verbose_name = "Utilisateur"
        verbose_name_plural = "Utilisateurs"

    def __str__(self):
        return f"{self.email} ({self.get_role_display()})"

    @property
    def nom_complet(self):
        return f"{self.first_name} {self.last_name}".strip() or self.email

    def est_administrateur(self):
        return self.role == "ADMINISTRATEUR"

    def est_enseignant(self):
        return self.role == "ENSEIGNANT"


class Adresse(models.Model):
    """Adresse postale d'un utilisateur."""

    utilisateur = models.ForeignKey(
        Utilisateur, on_delete=models.CASCADE, related_name="adresses"
    )
    rue = models.CharField(max_length=200)
    complement = models.CharField(max_length=100, blank=True)
    ville = models.CharField(max_length=100)
    pays = models.CharField(max_length=100, default="Congo-Kinshasa")

    class Meta:
        verbose_name = "Adresse"
        verbose_name_plural = "Adresses"

    def __str__(self):
        return f"{self.rue}, {self.ville}, {self.pays}"


class Contrat(models.Model):
    """Contrat d'adhésion d'un enseignant à la mutuelle ESFORCA."""

    STATUT_CHOICES = [
        ("EN_COURS", "En cours"),
        ("RESILIE", "Résilié"),
        ("EN_ATTENTE", "En attente"),
    ]

    utilisateur = models.ForeignKey(
        Utilisateur,
        on_delete=models.CASCADE,
        limit_choices_to={"role": "ENSEIGNANT"},
        related_name="contrats",
    )
    numero_contrat = models.CharField(max_length=30, unique=True)
    date_debut = models.DateField()
    date_fin = models.DateField(null=True, blank=True)
    montant_cotisation_mensuelle = models.DecimalField(max_digits=10, decimal_places=2)
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default="EN_COURS")

    class Meta:
        ordering = ["-date_debut"]
        verbose_name = "Contrat"
        verbose_name_plural = "Contrats"

    def __str__(self):
        return f"{self.numero_contrat} - {self.utilisateur.nom_complet}"


class Cotisation(models.Model):
    """Appel de cotisation mensuelle lié à un contrat."""

    contrat = models.ForeignKey(
        Contrat, on_delete=models.CASCADE, related_name="cotisations"
    )
    mois = models.PositiveSmallIntegerField()
    annee = models.PositiveSmallIntegerField()
    montant = models.DecimalField(max_digits=10, decimal_places=2)
    date_echeance = models.DateField()
    date_paiement = models.DateField(null=True, blank=True)
    est_payee = models.BooleanField(default=False)
    mode_paiement = models.CharField(max_length=50, blank=True)
    reference_paiement = models.CharField(max_length=100, blank=True)

    class Meta:
        unique_together = ("contrat", "mois", "annee")
        ordering = ["-annee", "-mois"]
        verbose_name = "Cotisation"
        verbose_name_plural = "Cotisations"

    def __str__(self):
        return f"{self.mois:02d}/{self.annee} - {self.contrat.numero_contrat}"


class Remboursement(models.Model):
    """Demande de remboursement de soins d'un enseignant."""

    STATUT_CHOICES = [
        ("EN_ATTENTE", "En attente"),
        ("TRAITE", "Traité"),
        ("REFUSE", "Refusé"),
    ]

    utilisateur = models.ForeignKey(
        Utilisateur,
        on_delete=models.CASCADE,
        limit_choices_to={"role": "ENSEIGNANT"},
        related_name="remboursements",
    )
    contrat = models.ForeignKey(
        Contrat, on_delete=models.CASCADE, related_name="remboursements"
    )
    date_soins = models.DateField()
    date_demande = models.DateField(default=timezone.now)
    montant_demande = models.DecimalField(max_digits=10, decimal_places=2)
    montant_rembourse = models.DecimalField(
        max_digits=10, decimal_places=2, default=0
    )
    statut = models.CharField(
        max_length=20, choices=STATUT_CHOICES, default="EN_ATTENTE"
    )
    motif_refus = models.TextField(blank=True)
    numero_demande = models.CharField(max_length=30, unique=True)

    class Meta:
        ordering = ["-date_demande"]
        verbose_name = "Remboursement"
        verbose_name_plural = "Remboursements"

    def __str__(self):
        return f"{self.numero_demande} - {self.montant_demande} €"