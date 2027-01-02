"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from django.contrib.auth.views import LoginView
from django.contrib.auth import logout
from django.shortcuts import redirect
from membres.forms import ConnexionForm

from membres import views


def logout_view(request):
    logout(request)
    return redirect('login')

urlpatterns = [
    path('admin/logout/', logout_view),
    path('admin/', admin.site.urls),
    path(
        'connexion/',
        LoginView.as_view(
            template_name='membres/login.html',
            redirect_authenticated_user=True,
            authentication_form=ConnexionForm,
        ),
        name='login',
    ),
    path(
        'deconnexion/',
        logout_view,
        name='logout',
    ),
    path('inscription/', views.registration, name='registration'),
    path('inscription/succes/', views.registration_success, name='registration_success'),
    path(
        'administration/demandes/',
        views.pending_registrations,
        name='pending_registrations',
    ),
    path('cotisations/', views.cotisations, name='cotisations'),
    path('contrats/', views.contrats, name='contrats'),
    path('contrats/<int:pk>/', views.contrat_detail, name='contrat_detail'),
    path(
        'administration/types-contrats/',
        views.types_contrats,
        name='types_contrats',
    ),
    path(
        'cotisations/<int:pk>/payer/',
        views.cotisation_payer,
        name='cotisation_payer',
    ),
    path(
        'cotisations/<int:pk>/supprimer/',
        views.cotisation_supprimer,
        name='cotisation_supprimer',
    ),
    path('', views.dashboard, name='dashboard'),
]
