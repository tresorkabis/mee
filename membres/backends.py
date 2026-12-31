from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class EmailBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None:
            username = kwargs.get("email")
        if username is None or password is None:
            return None

        Utilisateur = get_user_model()
        try:
            utilisateur = Utilisateur.objects.get(email__iexact=username.strip())
        except Utilisateur.DoesNotExist:
            return None

        if utilisateur.check_password(password) and self.user_can_authenticate(utilisateur):
            return utilisateur
        return None
