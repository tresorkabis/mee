import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.test import Client
from membres.models import Utilisateur

# Créer un superutilisateur admin si pas déjà existant
u = Utilisateur.objects.filter(email='admin@esforca.cd').first()
if u is None:
    u = Utilisateur.objects.create_superuser(
        'admin@esforca.cd', 'admin123', role='ADMINISTRATEUR', matricule_esforca='ADM001'
    )

c = Client()
c.force_login(u)
resp = c.get('/')
print('Status:', resp.status_code)
content = resp.content.decode()
print('Dashboard title found:', 'Mutuelle ESFORCA' in content)
print('Nb enseignants:', 'Enseignants' in content)
print('Tableau cotisations présent:', 'Cotisations récentes' in content)
print('Tableau remboursements présent:', 'Remboursements récents' in content)
if resp.status_code != 200:
    print(content[:2000])