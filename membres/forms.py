from django import forms
from django.contrib.auth.forms import SetPasswordMixin
from django.contrib.auth.forms import AuthenticationForm
from django.utils import timezone

from .models import Utilisateur, Contrat, Cotisation, TypeContrat, ClotureAnnee


class ConnexionForm(AuthenticationForm):
    username = forms.EmailField(
        label="Adresse e-mail",
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "prenom.nom@exemple.com",
            }
        ),
    )


class InscriptionEnseignantForm(SetPasswordMixin, forms.ModelForm):
    password1 = forms.CharField(
        label="Mot de passe",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirmer le mot de passe",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = Utilisateur
        fields = [
            "first_name",
            "last_name",
            "postnom",
            "email",
            "telephone",
        ]
        labels = {
            "first_name": "Prénom",
            "last_name": "Nom",
            "postnom": "Postnom",
            "email": "Adresse e-mail",
            "telephone": "Téléphone",
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Utilisateur.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return email

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("Les mots de passe ne correspondent pas.")
        return password2

    def _post_clean(self):
        super()._post_clean()
        self.validate_password_for_user(self.instance)

    def save(self, commit=True):
        utilisateur = super().save(commit=False)
        utilisateur.username = utilisateur.email
        utilisateur.role = "ENSEIGNANT"
        utilisateur.is_active = False
        utilisateur.matricule_esforca = None
        utilisateur.set_password(self.cleaned_data["password1"])
        if commit:
            utilisateur.save()
        return utilisateur


class RepartitionCotisationsForm(forms.Form):
    contrat = forms.ModelChoiceField(
        queryset=Contrat.objects.none(),
        label="Contrat",
    )
    montant_recu = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=0.01,
        label="Montant reçu",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        queryset = Contrat.objects.select_related(
            "utilisateur",
            "type_contrat",
        ).order_by("-annee")
        self.fields["contrat"].queryset = queryset
        self.fields["contrat"].empty_label = "Sélectionner un contrat"
        self.fields["contrat"].initial = None
        choix = list(queryset.values_list("pk", "numero_contrat"))
        self.fields["contrat"].choices = [
            ("", "Sélectionner un contrat"),
            *[(pk, numero) for pk, numero in choix],
        ]
        self.fields["montant_recu"].widget.attrs.update({
            "min": "0",
            "step": "0.01",
        })


class CotisationForm(forms.ModelForm):
    class Meta:
        model = Cotisation
        fields = [
            "contrat",
            "mois",
            "annee",
            "montant",
            "montant_paye",
            "date_echeance",
            "est_payee",
            "date_paiement",
        ]
        widgets = {
            "date_echeance": forms.DateInput(attrs={"type": "date"}),
            "date_paiement": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "contrat": "Contrat",
            "mois": "Mois",
            "annee": "Année",
            "montant": "Montant",
            "montant_paye": "Montant payé",
            "date_echeance": "Date d'échéance",
            "est_payee": "Cotisation payée",
            "date_paiement": "Date de paiement",
        }

    def clean(self):
        cleaned_data = super().clean()
        est_payee = cleaned_data.get("est_payee")
        date_paiement = cleaned_data.get("date_paiement")
        montant = cleaned_data.get("montant")
        if est_payee and montant is not None:
            cleaned_data["montant_paye"] = montant
        if est_payee and not date_paiement:
            cleaned_data["date_paiement"] = timezone.now().date()
        return cleaned_data


class ContratAnneeForm(forms.ModelForm):
    class Meta:
        model = Contrat
        fields = ["annee", "type_contrat"]
        labels = {
            "annee": "Année du contrat",
            "type_contrat": "Type de contrat",
        }
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        annee_actuelle = timezone.now().year
        annees = [
            ("", "Sélectionner une année"),
            (annee_actuelle, str(annee_actuelle)),
            (annee_actuelle + 1, str(annee_actuelle + 1)),
        ]
        self.fields["annee"].widget = forms.Select(choices=annees)
        self.fields["annee"].widget.choices = annees
        self.fields["annee"].required = True
        types = list(
            TypeContrat.objects.filter(est_actif=True).values_list("pk", "nom", "montant_mensuel")
        )
        self.fields["type_contrat"].choices = [
            ("", "Sélectionner un type de contrat"),
            *[(pk, f"{nom} - {montant} USD/mois") for pk, nom, montant in types],
        ]

    def clean_annee(self):
        annee = self.cleaned_data["annee"]
        if ClotureAnnee.objects.filter(annee=annee).exists():
            raise forms.ValidationError(
                f"L'année {annee} est déjà clôturée. Impossible d'ajouter un contrat sur cet exercice."
            )
        utilisateur = getattr(self, "utilisateur", None)
        if utilisateur and Contrat.objects.filter(
            utilisateur=utilisateur,
            annee=annee,
        ).exists():
            raise forms.ValidationError(
                "Vous avez déjà un contrat pour cette année."
            )
        return annee


class TypeContratForm(forms.ModelForm):
    class Meta:
        model = TypeContrat
        fields = ["nom", "montant_mensuel", "description", "est_actif"]
        labels = {
            "nom": "Nom de la formule",
            "montant_mensuel": "Montant mensuel (USD)",
            "description": "Description",
            "est_actif": "Formule active",
        }
        widgets = {
            "nom": forms.TextInput(
                attrs={
                    "placeholder": "Ex. Standard, Famille, Premium",
                    "autocomplete": "off",
                }
            ),
            "montant_mensuel": forms.NumberInput(
                attrs={
                    "min": "0",
                    "step": "0.01",
                    "inputmode": "decimal",
                    "placeholder": "0.00",
                }
            ),
            "description": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Précisez la couverture, les conditions ou le public concerné...",
                }
            ),
        }


class AdministrateurContratForm(forms.ModelForm):
    class Meta:
        model = Contrat
        fields = [
            "utilisateur",
            "annee",
            "type_contrat",
            "statut",
        ]
        labels = {
            "utilisateur": "Enseignant",
            "annee": "Année",
            "type_contrat": "Type de contrat",
            "statut": "Statut",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        annee_actuelle = timezone.now().year
        annees = [("", "Sélectionner une année"), (annee_actuelle, str(annee_actuelle)), (annee_actuelle + 1, str(annee_actuelle + 1))]
        self.fields["annee"].widget = forms.Select(choices=annees)
        self.fields["annee"].widget.choices = annees
        enseignants = list(
            Utilisateur.objects.filter(
                role="ENSEIGNANT",
                is_active=True,
            ).values_list("pk", "email")
        )
        self.fields["utilisateur"].choices = [
            ("", "Sélectionner un enseignant"),
            *[(pk, email) for pk, email in enseignants],
        ]
        types = list(
            TypeContrat.objects.filter(est_actif=True).values_list("pk", "nom", "montant_mensuel")
        )
        self.fields["type_contrat"].choices = [
            ("", "Sélectionner un type de contrat"),
            *[(pk, f"{nom} - {montant} USD/mois") for pk, nom, montant in types],
        ]
        self.fields["statut"].initial = None
        self.fields["statut"].choices = [
            ("", "Sélectionner un statut"),
            *list(self.fields["statut"].choices),
        ]

    def clean_annee(self):
        annee = self.cleaned_data["annee"]
        if ClotureAnnee.objects.filter(annee=annee).exists():
            raise forms.ValidationError(
                f"L'année {annee} est déjà clôturée. Impossible d'ajouter un contrat sur cet exercice."
            )
        return annee
