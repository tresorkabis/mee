from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import render
from django.utils import timezone
from django.shortcuts import redirect

from .forms import InscriptionEnseignantForm

from .models import Utilisateur, Contrat, Cotisation, Remboursement


def registration(request):
    if request.method == "POST":
        form = InscriptionEnseignantForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("registration_success")
    else:
        form = InscriptionEnseignantForm()
    return render(request, "membres/registration.html", {"form": form})


def registration_success(request):
    return render(request, "membres/registration_success.html")


@login_required
def dashboard(request):
    """Dashboard de la mutuelle ESFORCA.

    Un administrateur voit toutes les données (enseignants, contrats,
    cotisations, remboursements). Un enseignant ne voit que ses propres
    contrats, cotisations et remboursements.
    """
    user = request.user
    is_admin = user.est_administrateur()

    if is_admin:
        enseignants = Utilisateur.objects.all()
        contrats = Contrat.objects.all()
        cotisations = Cotisation.objects.all()
        remboursements = Remboursement.objects.all()
    else:
        enseignants = Utilisateur.objects.filter(pk=user.pk)
        contrats = Contrat.objects.filter(utilisateur=user)
        cotisations = Cotisation.objects.filter(contrat__utilisateur=user)
        remboursements = Remboursement.objects.filter(utilisateur=user)

    # Statistiques générales
    today = timezone.now().date()
    annee_en_cours = today.year

    # Comptes de cotisations
    nb_impayes = cotisations.filter(est_payee=False).count()
    nb_payees = cotisations.filter(est_payee=True).count()
    montant_impaye = cotisations.filter(est_payee=False).aggregate(
        total=Sum("montant")
    )["total"] or 0

    remboursements_en_attente = remboursements.filter(statut="EN_ATTENTE")
    nb_en_attente = remboursements_en_attente.count()
    nb_remboursements_traites = remboursements.filter(statut="TRAITE").count()
    nb_remboursements_refuses = remboursements.filter(statut="REFUSE").count()
    montant_en_attente = remboursements_en_attente.aggregate(
        total=Sum("montant_demande")
    )["total"] or 0

    # Remboursements traités pour l'année en cours
    remboursements_annee = remboursements.filter(
        date_demande__year=annee_en_cours
    )
    nb_remboursements_annee = remboursements_annee.count()
    montant_rembourse_annee = remboursements_annee.filter(
        statut="TRAITE"
    ).aggregate(total=Sum("montant_rembourse"))["total"] or 0

    # Dernières cotisations (10)
    cotisations_recentes = cotisations.select_related("contrat").order_by("-annee", "-mois")[:10]

    # Derniers remboursements (10)
    remboursements_recents = remboursements.select_related("utilisateur", "contrat").order_by("-date_demande")[:10]

    context = {
        "user": user,
        "is_admin": is_admin,
        "today": today,
        "nb_enseignants": enseignants.count(),
        "nb_enseignants_actifs": enseignants.filter(is_active=True).count(),
        "nb_contrats": contrats.count(),
        "nb_contrats_en_cours": contrats.filter(statut="EN_COURS").count(),
        "nb_impayes": nb_impayes,
        "nb_payees": nb_payees,
        "montant_impaye": montant_impaye,
        "nb_en_attente": nb_en_attente,
        "nb_remboursements_traites": nb_remboursements_traites,
        "nb_remboursements_refuses": nb_remboursements_refuses,
        "montant_en_attente": montant_en_attente,
        "nb_remboursements_annee": nb_remboursements_annee,
        "montant_rembourse_annee": montant_rembourse_annee,
        "cotisations_recentes": cotisations_recentes,
        "remboursements_recents": remboursements_recents,
    }

    return render(request, "membres/dashboard.html", context)
