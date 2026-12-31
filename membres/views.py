from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.core.mail import send_mail
from django.conf import settings
from django.contrib import messages
import smtplib
from decimal import Decimal
import uuid
import unicodedata
import re
from django.db.models import Sum
from django.shortcuts import render, get_object_or_404
from django.utils import timezone
from django.shortcuts import redirect
from django.urls import reverse

from .forms import (
    InscriptionEnseignantForm,
    CotisationForm,
    RepartitionCotisationsForm,
    ContratAnneeForm,
    TypeContratForm,
    AdministrateurContratForm,
)

from .models import Utilisateur, Contrat, Cotisation, TypeContrat


def generer_numero_contrat(utilisateur, annee, type_contrat):
    def normaliser(valeur):
        valeur = unicodedata.normalize("NFKD", valeur or "")
        valeur = valeur.encode("ascii", "ignore").decode("ascii")
        valeur = re.sub(r"[^A-Za-z0-9]+", "_", valeur)
        return valeur.strip("_").upper()

    prenom = normaliser(utilisateur.first_name)
    nom = normaliser(utilisateur.last_name)
    identifiant = "_".join(part for part in (prenom, nom) if part)
    if not identifiant:
        identifiant = normaliser(utilisateur.email.split("@")[0])

    type_slug = (
        normaliser(type_contrat.nom)
    )
    base_numero = f"{identifiant}_{type_slug}_{annee}"
    numero = base_numero
    suffix = 1
    while Contrat.objects.filter(numero_contrat=numero).exists():
        numero = f"{base_numero}-{suffix}"
        suffix += 1
    return numero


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


@staff_member_required
def pending_registrations(request):
    if not request.user.est_administrateur():
        return redirect("dashboard")

    demandes = Utilisateur.objects.filter(
        role="ENSEIGNANT",
        is_active=False,
    ).order_by("-date_joined")

    if request.method == "POST":
        utilisateur_ids = request.POST.getlist("utilisateur_ids")
        utilisateurs = demandes.filter(pk__in=utilisateur_ids)
        approuvés = 0

        for utilisateur in utilisateurs:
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
            except (smtplib.SMTPException, OSError):
                messages.warning(
                    request,
                    f"{utilisateur.email} approuvé, mais l'e-mail n'a pas pu être envoyé.",
                )
            approuvés += 1

        if approuvés:
            messages.success(
                request,
                f"{approuvés} demande(s) approuvée(s).",
            )
        return redirect("pending_registrations")

    return render(
        request,
        "membres/pending_registrations.html",
        {"demandes": demandes, "active_page": "demandes"},
    )


@login_required
def types_contrats(request):
    if not request.user.est_administrateur():
        return redirect("dashboard")

    type_a_modifier = None
    type_id = request.GET.get("edit")
    if type_id:
        type_a_modifier = get_object_or_404(TypeContrat, pk=type_id)
        form = TypeContratForm(instance=type_a_modifier)
    else:
        form = TypeContratForm()

    if request.method == "POST":
        if request.POST.get("delete_type_id"):
            type_a_supprimer = get_object_or_404(
                TypeContrat,
                pk=request.POST["delete_type_id"],
            )
            if type_a_supprimer.contrats.exists():
                messages.warning(
                    request,
                    "Ce type ne peut pas être supprimé car des contrats l'utilisent.",
                )
            else:
                type_a_supprimer.delete()
                messages.success(request, "Type de contrat supprimé.")
            return redirect("types_contrats")

        type_id = request.POST.get("type_id")
        if type_id:
            type_a_modifier = get_object_or_404(TypeContrat, pk=type_id)
            form = TypeContratForm(request.POST, instance=type_a_modifier)
        else:
            form = TypeContratForm(request.POST)

        if form.is_valid():
            form.save()
            messages.success(
                request,
                "Type de contrat enregistré.",
            )
            return redirect("types_contrats")

    types = TypeContrat.objects.all()
    return render(
        request,
        "membres/types_contrats.html",
        {
            "types": types,
            "form": form,
            "type_a_modifier": type_a_modifier,
            "active_page": "types",
        },
    )


@login_required
def contrats(request):
    is_admin = request.user.est_administrateur()
    contrats_queryset = Contrat.objects.select_related("utilisateur")
    types_queryset = TypeContrat.objects.all()
    type_form = TypeContratForm()
    contrat_admin_form = AdministrateurContratForm()
    if not is_admin:
        contrats_queryset = contrats_queryset.filter(utilisateur=request.user)

    if request.method == "POST":
        if is_admin:
            action = request.POST.get("action")
            if action == "supprimer":
                contrat = get_object_or_404(
                    Contrat,
                    pk=request.POST.get("contrat_id"),
                )
                if contrat.cotisations.exists():
                    messages.warning(
                        request,
                        "Ce contrat ne peut pas être supprimé car des cotisations y sont liées.",
                    )
                else:
                    contrat.delete()
                    messages.success(request, "Contrat supprimé.")
                return redirect("contrats")
            if action == "type":
                type_form = TypeContratForm(request.POST)
                if type_form.is_valid():
                    type_form.save()
                    messages.success(request, "Type de contrat ajouté.")
                    return redirect("contrats")
            elif action == "contrat":
                contrat_admin_form = AdministrateurContratForm(request.POST)
                if contrat_admin_form.is_valid():
                    contrat = contrat_admin_form.save(commit=False)
                    contrat.numero_contrat = generer_numero_contrat(
                        contrat.utilisateur,
                        contrat.annee,
                        contrat.type_contrat,
                    )
                    contrat.save()
                    messages.success(request, "Contrat enregistré.")
                    return redirect(f"{reverse('contrats')}?saved=1")
            elif action == "statut":
                contrat = get_object_or_404(
                    Contrat,
                    pk=request.POST.get("contrat_id"),
                )
                contrat.statut = request.POST.get("statut")
                contrat.save(update_fields=["statut"])
                messages.success(request, "Statut du contrat mis à jour.")
                return redirect("contrats")
        else:
            if request.POST.get("action") == "supprimer":
                contrat = get_object_or_404(
                    Contrat,
                    pk=request.POST.get("contrat_id"),
                    utilisateur=request.user,
                )
                if contrat.cotisations.exists():
                    messages.warning(
                        request,
                        "Ce contrat ne peut pas être supprimé car des cotisations y sont liées.",
                    )
                else:
                    contrat.delete()
                    messages.success(request, "Contrat supprimé.")
                return redirect("contrats")

            form = ContratAnneeForm(request.POST)
            form.utilisateur = request.user
            if form.is_valid():
                contrat = form.save(commit=False)
                contrat.utilisateur = request.user
                contrat.numero_contrat = generer_numero_contrat(
                    request.user,
                    contrat.annee,
                    contrat.type_contrat,
                )
                contrat.save()
                messages.success(request, "Contrat annuel ajouté.")
                return redirect(f"{reverse('contrats')}?saved=1")
    else:
        form = ContratAnneeForm()

    if is_admin:
        form = type_form

    return render(request, "membres/contrats.html", {
        "contrats": contrats_queryset,
        "types": types_queryset,
        "form": form,
        "type_form": type_form,
        "contrat_admin_form": contrat_admin_form,
        "is_admin": is_admin,
        "active_page": "contrats",
    })


@login_required
def cotisations(request):
    is_admin = request.user.est_administrateur()
    queryset = Cotisation.objects.select_related("contrat", "contrat__utilisateur")
    if not is_admin:
        queryset = queryset.filter(contrat__utilisateur=request.user)

    status = request.GET.get("status", "all")
    if status == "paid":
        queryset = queryset.filter(est_payee=True)
    elif status == "unpaid":
        queryset = queryset.filter(est_payee=False)

    annee = request.GET.get("annee")
    if annee:
        queryset = queryset.filter(annee=annee)

    search = request.GET.get("search", "").strip()
    if search:
        queryset = queryset.filter(
            contrat__numero_contrat__icontains=search
        )

    cotisation_a_modifier = None
    repartition_form = RepartitionCotisationsForm()
    if request.method == "POST" and is_admin:
        if request.POST.get("action") == "payer":
            repartition_form = RepartitionCotisationsForm(request.POST)
            if repartition_form.is_valid():
                contrat = repartition_form.cleaned_data["contrat"]
                montant_recu = repartition_form.cleaned_data["montant_recu"]
                reference = f"PAY-{timezone.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"
                impayees = Cotisation.objects.filter(
                    contrat=contrat,
                    mois__range=(1, 11),
                    est_payee=False,
                ).order_by("annee", "mois")

                total_du = sum(
                    (
                        cotisation.montant - cotisation.montant_paye
                        for cotisation in impayees
                    ),
                    Decimal("0"),
                )
                if montant_recu > total_du:
                    repartition_form.add_error(
                        "montant_recu",
                        f"Le montant reçu dépasse le solde dû de {total_du} USD.",
                    )
                else:
                    montant_restant = montant_recu
                    mois_payes = []
                    for cotisation in impayees:
                        if montant_restant <= 0:
                            break
                        solde = cotisation.montant - cotisation.montant_paye
                        applique = min(montant_restant, solde)
                        cotisation.montant_paye += applique
                        montant_restant -= applique
                        cotisation.est_payee = cotisation.montant_paye >= cotisation.montant
                        cotisation.date_paiement = timezone.now().date()
                        cotisation.reference_paiement = reference
                        cotisation.save(update_fields=[
                            "montant_paye",
                            "est_payee",
                            "date_paiement",
                            "reference_paiement",
                        ])
                        if cotisation.est_payee:
                            mois_payes.append(cotisation.mois)
                    if mois_payes:
                        messages.success(
                            request,
                            f"Montant réparti. Mois soldés : "
                            f"{', '.join(str(mois) for mois in mois_payes)}.",
                        )
                    else:
                        messages.success(request, "Paiement partiel enregistré.")
                    return redirect("cotisations")
        cotisation_id = request.POST.get("cotisation_id")
        if cotisation_id:
            cotisation_a_modifier = get_object_or_404(Cotisation, pk=cotisation_id)
            form = CotisationForm(request.POST, instance=cotisation_a_modifier)
        else:
            form = CotisationForm(request.POST)

        if form.is_valid():
            form.save()
            messages.success(request, "Cotisation enregistrée.")
            return redirect("cotisations")
    elif is_admin and request.GET.get("edit"):
        cotisation_a_modifier = get_object_or_404(
            Cotisation,
            pk=request.GET["edit"],
        )
        form = CotisationForm(instance=cotisation_a_modifier)
    else:
        form = CotisationForm()

    annees = Cotisation.objects.values_list("annee", flat=True).distinct().order_by("-annee")
    return render(request, "membres/cotisations.html", {
        "cotisations": queryset,
        "form": form,
        "repartition_form": repartition_form,
        "cotisation_a_modifier": cotisation_a_modifier,
        "is_admin": is_admin,
        "status": status,
        "annee_selectionnee": annee,
        "annees": annees,
        "search": search,
        "active_page": "cotisations",
    })


@login_required
def cotisation_supprimer(request, pk):
    if not request.user.est_administrateur():
        return redirect("cotisations")
    cotisation = get_object_or_404(Cotisation, pk=pk)
    if request.method == "POST":
        cotisation.delete()
        messages.success(request, "Cotisation supprimée.")
    return redirect("cotisations")


@login_required
def cotisation_payer(request, pk):
    cotisation = get_object_or_404(Cotisation, pk=pk)
    if not request.user.est_administrateur():
        return redirect("cotisations")
    if request.method == "POST":
        cotisation.est_payee = True
        cotisation.date_paiement = timezone.now().date()
        cotisation.montant_paye = cotisation.montant
        cotisation.reference_paiement = (
            f"PAY-{timezone.now().strftime('%Y%m%d-%H%M%S')}-"
            f"{uuid.uuid4().hex[:8].upper()}"
        )
        cotisation.save(update_fields=[
            "est_payee",
            "date_paiement",
            "montant_paye",
            "reference_paiement",
        ])
        messages.success(request, "Paiement enregistré.")
    return redirect("cotisations")


@login_required
def dashboard(request):
    """Dashboard de la mutuelle ESFORCA.

    Un administrateur voit toutes les données (enseignants, contrats,
    cotisations. Un enseignant ne voit que ses propres contrats et cotisations.
    """
    user = request.user
    is_admin = user.est_administrateur()

    if is_admin:
        enseignants = Utilisateur.objects.all()
        demandes_en_attente = Utilisateur.objects.filter(
            role="ENSEIGNANT",
            is_active=False,
        ).order_by("-date_joined")
        contrats = Contrat.objects.all()
        cotisations = Cotisation.objects.all()
    else:
        enseignants = Utilisateur.objects.filter(pk=user.pk)
        demandes_en_attente = Utilisateur.objects.none()
        contrats = Contrat.objects.filter(utilisateur=user)
        cotisations = Cotisation.objects.filter(contrat__utilisateur=user)

    # Statistiques générales
    today = timezone.now().date()
    # Comptes de cotisations
    nb_impayes = cotisations.filter(est_payee=False).count()
    nb_payees = cotisations.filter(est_payee=True).count()
    montant_impaye = cotisations.filter(est_payee=False).aggregate(
        total=Sum("montant")
    )["total"] or 0

    # Dernières cotisations (10)
    cotisations_recentes = cotisations.select_related("contrat").order_by("-annee", "-mois")[:10]

    context = {
        "user": user,
        "is_admin": is_admin,
        "today": today,
        "nb_enseignants": enseignants.count(),
        "nb_enseignants_actifs": enseignants.filter(is_active=True).count(),
        "nb_demandes_en_attente": demandes_en_attente.count(),
        "demandes_en_attente": demandes_en_attente,
        "active_page": "dashboard",
        "nb_contrats": contrats.count(),
        "nb_contrats_en_cours": contrats.filter(statut="EN_COURS").count(),
        "nb_impayes": nb_impayes,
        "nb_payees": nb_payees,
        "montant_impaye": montant_impaye,
        "cotisations_recentes": cotisations_recentes,
    }

    return render(request, "membres/dashboard.html", context)
