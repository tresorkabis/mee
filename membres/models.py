from django.contrib.auth.models import AbstractUser
from django.db import models


class Utilisateur(AbstractUser):
    """Utilisateur de la mutuelle ESFORCA : administrateur ou enseignant."""

    ROLE_CHOICES = [
        ("ADMINISTRATEUR", "Administrateur"),
        ("ENSEIGNANT", "Enseignant"),
    ]

    email = models.EmailField(unique=True)
    postnom = models.CharField(max_length=150, blank=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="ENSEIGNANT")
    matricule_esforca = models.CharField(
        max_length=20,
        unique=True,
        blank=True,
        null=True,
    )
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


class TypeContrat(models.Model):
    """Type de contrat annuel configuré par l'administrateur."""

    nom = models.CharField(max_length=100, unique=True)
    montant_mensuel = models.DecimalField(max_digits=10, decimal_places=2)
    description = models.TextField(blank=True)
    est_actif = models.BooleanField(default=True)

    class Meta:
        ordering = ["montant_mensuel", "nom"]
        verbose_name = "Type de contrat"
        verbose_name_plural = "Types de contrats"

    def __str__(self):
        return f"{self.nom} - {self.montant_mensuel} USD/mois"


class Contrat(models.Model):
    """Contrat annuel d'adhésion d'un enseignant à la mutuelle ESFORCA."""

    STATUT_CHOICES = [
        ("EN_COURS", "En cours"),
        ("EN_ATTENTE", "En attente"),
        ("SOLDE", "Soldé"),
        ("REPORTE", "Reporté"),
        ("RESILIE", "Résilié"),
    ]

    utilisateur = models.ForeignKey(
        Utilisateur,
        on_delete=models.CASCADE,
        limit_choices_to={"role": "ENSEIGNANT"},
        related_name="contrats",
    )
    numero_contrat = models.CharField(max_length=30, unique=True)
    annee = models.PositiveSmallIntegerField()
    type_contrat = models.ForeignKey(
        TypeContrat,
        on_delete=models.PROTECT,
        related_name="contrats",
        null=True,
        blank=True,
    )
    statut = models.CharField(max_length=20, choices=STATUT_CHOICES, default="EN_COURS")

    class Meta:
        ordering = ["-annee", "-id"]
        unique_together = ("utilisateur", "annee")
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
    montant_paye = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
    )
    reference_paiement = models.CharField(max_length=100, blank=True)

    class Meta:
        unique_together = ("contrat", "mois", "annee")
        ordering = ["-annee", "-mois"]
        verbose_name = "Cotisation"
        verbose_name_plural = "Cotisations"

    def __str__(self):
        periode = f"Report/{self.annee}" if self.mois == 0 else f"{self.mois:02d}/{self.annee}"
        return f"{periode} - {self.contrat.numero_contrat}"


class ClotureAnnee(models.Model):
    """Journal et verrouillage d'une clôture d'exercice annuel."""

    annee = models.PositiveSmallIntegerField(unique=True)
    date_cloture = models.DateTimeField(auto_now_add=True)
    cloturee_par = models.ForeignKey(
        Utilisateur,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="clotures_effectuees",
    )
    nb_soldes = models.PositiveIntegerField(default=0)
    nb_reportes = models.PositiveIntegerField(default=0)
    montant_reporte = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        ordering = ["-annee"]
        verbose_name = "Clôture d'année"
        verbose_name_plural = "Clôtures d'années"

    def __str__(self):
        return f"Clôture {self.annee} ({self.nb_soldes} soldé(s), {self.nb_reportes} reporté(s))"
