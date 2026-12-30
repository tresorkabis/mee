from django import forms
from django.contrib.auth.forms import SetPasswordMixin
from django.contrib.auth.forms import AuthenticationForm

from .models import Utilisateur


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
            "email",
            "matricule_esforca",
            "telephone",
            "etablissement",
            "date_embauche",
        ]
        widgets = {
            "date_embauche": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "first_name": "Prénom",
            "last_name": "Nom",
            "email": "Adresse e-mail",
            "matricule_esforca": "Matricule ESFORCA",
            "telephone": "Téléphone",
            "etablissement": "Établissement",
            "date_embauche": "Date d'embauche",
        }

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Utilisateur.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Cette adresse e-mail est déjà utilisée.")
        return email

    def clean_matricule_esforca(self):
        matricule = self.cleaned_data["matricule_esforca"].strip().upper()
        if Utilisateur.objects.filter(matricule_esforca__iexact=matricule).exists():
            raise forms.ValidationError("Ce matricule est déjà utilisé.")
        return matricule

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("Les mots de passe ne correspondent pas.")
        if password1:
            self.validate_password_for_user(password1, self.instance)
        return password2

    def save(self, commit=True):
        utilisateur = super().save(commit=False)
        utilisateur.username = utilisateur.email
        utilisateur.role = "ENSEIGNANT"
        utilisateur.is_active = False
        utilisateur.set_password(self.cleaned_data["password1"])
        if commit:
            utilisateur.save()
        return utilisateur
