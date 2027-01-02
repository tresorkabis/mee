from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.core.mail import send_mail
from django.conf import settings
from django.contrib import messages
import smtplib
from decimal import Decimal
import calendar
import uuid
import unicodedata
import re
from datetime import date
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import render, get_object_or_404
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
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

from .models import Utilisateur, Contrat, Cotisation, TypeContrat, ClotureAnnee


MOIS_COTISATION = range(1, 12)  # Janvier à novembre
MOIS_COTISATION_REPARTITION = range(0, 12)  # 0 = report année précédente, 1..11 = janv.–nov.


def calculer_solde_contrat(contrat):
    """Calcule le solde restant dû d'un contrat (en prenant ses cotisations ou sa formule si aucune)."""
    cotisations_list = list(contrat.cotisations.all())
    if cotisations_list:
        return sum(
            (max(c.montant - c.montant_paye, Decimal("0")) for c in cotisations_list),
            Decimal("0"),
        )
    if contrat.type_contrat_id:
        return contrat.type_contrat.montant_mensuel * len(MOIS_COTISATION)
    return Decimal("0")


def cloturer_annee(annee, auteur):
    """Clôture un exercice annuel : soldés -> SOLDE, non soldés -> REPORTE vers annee + 1."""
    with transaction.atomic():
        if ClotureAnnee.objects.filter(annee=annee).exists():
            return None, "Cette année est déjà clôturée."

        contrats_a_cloturer = list(
            Contrat.objects.select_for_update()
            .select_related("utilisateur", "type_contrat")
            .filter(annee=annee, statut__in=("EN_COURS", "EN_ATTENTE"))
            .order_by("id")
        )
        if not contrats_a_cloturer:
            return None, f"Aucun contrat actif ou en attente trouvé pour l'année {annee}."

        nb_soldes = 0
        nb_reportes = 0
        montant_total_reporte = Decimal("0")
        annee_suivante = annee + 1

        for contrat in contrats_a_cloturer:
            # S'assure que l'exercice N dispose de ses échéances avant de calculer le solde
            if not contrat.cotisations.filter(mois__in=MOIS_COTISATION).exists():
                generer_cotisations_contrat(contrat)

            cotisations_n = list(
                Cotisation.objects.select_for_update().filter(contrat=contrat)
            )
            solde_restant = sum(
                (max(c.montant - c.montant_paye, Decimal("0")) for c in cotisations_n),
                Decimal("0"),
            )

            if solde_restant == 0:
                contrat.statut = "SOLDE"
                contrat.save(update_fields=["statut"])
                nb_soldes += 1
            else:
                contrat.statut = "REPORTE"
                contrat.save(update_fields=["statut"])

                contrat_suivant = (
                    Contrat.objects.select_for_update()
                    .filter(utilisateur=contrat.utilisateur, annee=annee_suivante)
                    .first()
                )
                if contrat_suivant is None:
                    numero = (
                        generer_numero_contrat(
                            contrat.utilisateur,
                            annee_suivante,
                            contrat.type_contrat,
                        )
                        if contrat.type_contrat_id
                        else f"REPORT_{contrat.utilisateur_id}_{annee_suivante}"
                    )
                    contrat_suivant = Contrat.objects.create(
                        utilisateur=contrat.utilisateur,
                        numero_contrat=numero,
                        annee=annee_suivante,
                        type_contrat=contrat.type_contrat,
                        statut="EN_COURS",
                    )
                    generer_cotisations_contrat(contrat_suivant)
                elif not contrat_suivant.cotisations.filter(mois__in=MOIS_COTISATION).exists():
                    generer_cotisations_contrat(contrat_suivant)

                ligne_report, created = Cotisation.objects.get_or_create(
                    contrat=contrat_suivant,
                    mois=0,
                    annee=annee_suivante,
                    defaults={
                        "montant": solde_restant,
                        "date_echeance": date(annee_suivante, 1, 31),
                        "est_payee": False,
                        "montant_paye": Decimal("0"),
                    },
                )
                if not created:
                    ligne_report.montant += solde_restant
                    ligne_report.est_payee = (
                        ligne_report.montant_paye >= ligne_report.montant
                    )
                    ligne_report.save(update_fields=["montant", "est_payee"])

                nb_reportes += 1
                montant_total_reporte += solde_restant

        cloture = ClotureAnnee.objects.create(
            annee=annee,
            cloturee_par=auteur,
            nb_soldes=nb_soldes,
            nb_reportes=nb_reportes,
            montant_reporte=montant_total_reporte,
        )
        return cloture, None


def generer_cotisations_contrat(contrat):
    """Crée les appels de cotisation mensuels (janvier à novembre) manquants."""
    if not contrat.type_contrat_id:
        return 0

    montant = contrat.type_contrat.montant_mensuel
    creees = 0
    for mois in MOIS_COTISATION:
        dernier_jour = calendar.monthrange(contrat.annee, mois)[1]
        _, created = Cotisation.objects.get_or_create(
            contrat=contrat,
            mois=mois,
            annee=contrat.annee,
            defaults={
                "montant": montant,
                "date_echeance": date(contrat.annee, mois, dernier_jour),
            },
        )
        if created:
            creees += 1
    return creees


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

    types = list(TypeContrat.objects.annotate(nb_contrats=Count("contrats")))
    nb_types_actifs = sum(1 for item in types if item.est_actif)
    nb_types_inactifs = len(types) - nb_types_actifs
    total_contrats_lies = sum(item.nb_contrats for item in types)
    return render(
        request,
        "membres/types_contrats.html",
        {
            "types": types,
            "nb_types_actifs": nb_types_actifs,
            "nb_types_inactifs": nb_types_inactifs,
            "total_contrats_lies": total_contrats_lies,
            "form": form,
            "type_a_modifier": type_a_modifier,
            "active_page": "types",
        },
    )


@login_required
def contrats(request):
    is_admin = request.user.est_administrateur()
    contrats_queryset = Contrat.objects.select_related(
        "utilisateur",
        "type_contrat",
    ).annotate(nb_cotisations=Count("cotisations"))
    types_queryset = TypeContrat.objects.all()
    type_form = TypeContratForm()
    contrat_admin_form = AdministrateurContratForm()
    if not is_admin:
        contrats_queryset = contrats_queryset.filter(utilisateur=request.user)

    if request.method == "POST":
        if is_admin:
            action = request.POST.get("action")
            if action == "cloturer_annee":
                raw_annee = request.POST.get("annee", "")
                try:
                    annee_a_cloturer = int(raw_annee)
                except (TypeError, ValueError):
                    messages.warning(request, "Année invalide.")
                    return redirect("contrats")

                cloture, erreur = cloturer_annee(annee_a_cloturer, request.user)
                if erreur:
                    messages.warning(request, erreur)
                else:
                    messages.success(
                        request,
                        f"Année {cloture.annee} clôturée : "
                        f"{cloture.nb_soldes} contrat(s) soldé(s), "
                        f"{cloture.nb_reportes} reporté(s) vers {cloture.annee + 1} "
                        f"({cloture.montant_reporte:.2f} USD).",
                    )
                return redirect("contrats")
            if action == "supprimer":
                contrat = get_object_or_404(
                    Contrat,
                    pk=request.POST.get("contrat_id"),
                )
                if ClotureAnnee.objects.filter(annee=contrat.annee).exists():
                    messages.warning(
                        request,
                        f"L'année {contrat.annee} est clôturée : ce contrat ne peut plus être supprimé.",
                    )
                elif contrat.cotisations.exists():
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
                    generer_cotisations_contrat(contrat)
                    messages.success(request, "Contrat enregistré.")
                    return redirect(f"{reverse('contrats')}?saved=1")
            elif action == "statut":
                contrat = get_object_or_404(
                    Contrat,
                    pk=request.POST.get("contrat_id"),
                )
                if ClotureAnnee.objects.filter(annee=contrat.annee).exists():
                    messages.warning(
                        request,
                        f"L'année {contrat.annee} est clôturée : le statut ne peut plus être modifié.",
                    )
                    return redirect("contrats")
                nouveau_statut = request.POST.get("statut")
                statuts_valides = {code for code, _ in Contrat.STATUT_CHOICES}
                if nouveau_statut in statuts_valides:
                    contrat.statut = nouveau_statut
                    contrat.save(update_fields=["statut"])
                    messages.success(request, "Statut du contrat mis à jour.")
                else:
                    messages.warning(request, "Statut de contrat invalide.")
                return redirect("contrats")
        else:
            if request.POST.get("action") == "supprimer":
                contrat = get_object_or_404(
                    Contrat,
                    pk=request.POST.get("contrat_id"),
                    utilisateur=request.user,
                )
                if ClotureAnnee.objects.filter(annee=contrat.annee).exists():
                    messages.warning(
                        request,
                        f"L'année {contrat.annee} est clôturée : ce contrat ne peut plus être supprimé.",
                    )
                elif contrat.cotisations.exists():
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
                generer_cotisations_contrat(contrat)
                messages.success(request, "Contrat annuel ajouté.")
                return redirect(f"{reverse('contrats')}?saved=1")
    else:
        form = ContratAnneeForm()

    if is_admin:
        form = type_form

    clotures = list(ClotureAnnee.objects.select_related("cloturee_par"))
    annees_cloturees = {c.annee for c in clotures}

    annees_ouvertes = []
    if is_admin:
        contrats_ouverts = (
            Contrat.objects.select_related("type_contrat")
            .prefetch_related("cotisations")
            .filter(statut__in=("EN_COURS", "EN_ATTENTE"))
            .exclude(annee__in=annees_cloturees)
            .order_by("annee")
        )
        par_annee = {}
        for item in contrats_ouverts:
            stats = par_annee.setdefault(
                item.annee,
                {
                    "annee": item.annee,
                    "nb_contrats": 0,
                    "nb_soldes": 0,
                    "nb_reportes": 0,
                    "montant_reporte": Decimal("0"),
                },
            )
            stats["nb_contrats"] += 1
            solde = calculer_solde_contrat(item)
            if solde == 0:
                stats["nb_soldes"] += 1
            else:
                stats["nb_reportes"] += 1
                stats["montant_reporte"] += solde
        annees_ouvertes = list(par_annee.values())

    return render(request, "membres/contrats.html", {
        "contrats": contrats_queryset,
        "types": types_queryset,
        "form": form,
        "type_form": type_form,
        "contrat_admin_form": contrat_admin_form,
        "is_admin": is_admin,
        "clotures": clotures,
        "annees_cloturees": annees_cloturees,
        "annees_ouvertes": annees_ouvertes,
        "statut_choices": Contrat.STATUT_CHOICES,
        "active_page": "contrats",
    })


@login_required
def contrat_detail(request, pk):
    is_admin = request.user.est_administrateur()
    queryset = Contrat.objects.select_related("utilisateur", "type_contrat")
    if not is_admin:
        queryset = queryset.filter(utilisateur=request.user)
    contrat = get_object_or_404(queryset, pk=pk)

    annee_cloturee = ClotureAnnee.objects.filter(annee=contrat.annee).exists()

    if request.method == "POST" and is_admin:
        action = request.POST.get("action")
        if annee_cloturee:
            messages.warning(
                request,
                f"L'année {contrat.annee} est clôturée : ce contrat est en lecture seule.",
            )
            return redirect("contrat_detail", pk=contrat.pk)
        if action == "statut":
            nouveau_statut = request.POST.get("statut")
            statuts_valides = {code for code, _ in Contrat.STATUT_CHOICES}
            if nouveau_statut in statuts_valides:
                contrat.statut = nouveau_statut
                contrat.save(update_fields=["statut"])
                messages.success(request, "Statut du contrat mis à jour.")
            else:
                messages.warning(request, "Statut de contrat invalide.")
            return redirect("contrat_detail", pk=contrat.pk)
        if action == "generer_cotisations":
            creees = generer_cotisations_contrat(contrat)
            if creees:
                messages.success(
                    request,
                    f"{creees} échéance(s) générée(s) automatiquement (janvier–novembre).",
                )
            elif not contrat.type_contrat_id:
                messages.warning(
                    request,
                    "Associez d'abord un type de contrat pour générer les échéances.",
                )
            else:
                messages.info(
                    request,
                    "Toutes les échéances de janvier à novembre existent déjà.",
                )
            return redirect("contrat_detail", pk=contrat.pk)

    cotisations_list = list(contrat.cotisations.order_by("annee", "mois"))
    for item in cotisations_list:
        item.solde_restant = max(item.montant - item.montant_paye, Decimal("0"))

    total_prevu = sum((item.montant for item in cotisations_list), Decimal("0"))
    total_paye = sum((item.montant_paye for item in cotisations_list), Decimal("0"))
    solde_restant = max(total_prevu - total_paye, Decimal("0"))
    nb_payees = sum(1 for item in cotisations_list if item.est_payee)
    nb_partielles = sum(
        1 for item in cotisations_list if not item.est_payee and item.montant_paye > 0
    )
    nb_total = len(cotisations_list)
    taux_paiement = int(round((total_paye / total_prevu) * 100)) if total_prevu > 0 else 0
    contrat_suivant = None
    if contrat.statut == "REPORTE":
        contrat_suivant = Contrat.objects.filter(
            utilisateur=contrat.utilisateur,
            annee=contrat.annee + 1,
        ).first()

    return render(
        request,
        "membres/contrat_detail.html",
        {
            "contrat": contrat,
            "cotisations": cotisations_list,
            "total_prevu": total_prevu,
            "total_paye": total_paye,
            "solde_restant": solde_restant,
            "nb_payees": nb_payees,
            "nb_partielles": nb_partielles,
            "nb_total": nb_total,
            "taux_paiement": taux_paiement,
            "is_admin": is_admin,
            "annee_cloturee": annee_cloturee,
            "contrat_suivant": contrat_suivant,
            "statut_choices": Contrat.STATUT_CHOICES,
            "active_page": "contrats",
        },
    )


@login_required
def cotisations(request):
    is_admin = request.user.est_administrateur()
    queryset = Cotisation.objects.select_related("contrat", "contrat__utilisateur")
    if not is_admin:
        queryset = queryset.filter(contrat__utilisateur=request.user)

    status = request.GET.get("status", "paid")
    if status == "paid":
        queryset = queryset.filter(Q(est_payee=True) | Q(montant_paye__gt=0))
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
    form = CotisationForm()
    if request.method == "POST" and is_admin:
        if request.POST.get("action") == "payer":
            repartition_form = RepartitionCotisationsForm(request.POST)
            if repartition_form.is_valid():
                contrat = repartition_form.cleaned_data["contrat"]
                if ClotureAnnee.objects.filter(annee=contrat.annee).exists():
                    repartition_form.add_error(
                        "contrat",
                        f"L'année {contrat.annee} est clôturée : aucun paiement ne peut y être enregistré.",
                    )
                else:
                    montant_recu = repartition_form.cleaned_data["montant_recu"]
                    reference = f"PAY-{timezone.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"

                    with transaction.atomic():
                        existantes = Cotisation.objects.filter(
                            contrat=contrat,
                            mois__in=MOIS_COTISATION,
                        ).exists()
                        creees = 0
                        if not existantes:
                            creees = generer_cotisations_contrat(contrat)

                        impayees = list(
                            Cotisation.objects.select_for_update()
                            .filter(
                                contrat=contrat,
                                mois__in=MOIS_COTISATION_REPARTITION,
                                est_payee=False,
                            )
                            .order_by("annee", "mois")
                        )

                        total_du = sum(
                            (
                                cotisation.montant - cotisation.montant_paye
                                for cotisation in impayees
                            ),
                            Decimal("0"),
                        )

                        if not contrat.type_contrat_id and not impayees:
                            repartition_form.add_error(
                                "contrat",
                                "Ce contrat n'a aucun type de contrat associé permettant de générer ses cotisations.",
                            )
                        elif total_du == 0:
                            repartition_form.add_error(
                                "montant_recu",
                                "Toutes les cotisations de janvier à novembre pour ce contrat sont déjà soldées (solde dû : 0 USD).",
                            )
                        elif montant_recu > total_du:
                            repartition_form.add_error(
                                "montant_recu",
                                f"Le montant reçu dépasse le solde dû de {total_du:.2f} USD.",
                            )
                        else:
                            montant_restant = montant_recu
                            mois_payes = []
                            today = timezone.now().date()
                            for cotisation in impayees:
                                if montant_restant <= 0:
                                    break
                                solde = cotisation.montant - cotisation.montant_paye
                                applique = min(montant_restant, solde)
                                cotisation.montant_paye += applique
                                montant_restant -= applique
                                cotisation.est_payee = cotisation.montant_paye >= cotisation.montant
                                cotisation.date_paiement = today
                                cotisation.reference_paiement = reference
                                cotisation.save(update_fields=[
                                    "montant_paye",
                                    "est_payee",
                                    "date_paiement",
                                    "reference_paiement",
                                ])
                                if cotisation.est_payee:
                                    mois_payes.append(
                                        "Report" if cotisation.mois == 0 else str(cotisation.mois)
                                    )

                            prefixe = (
                                f"{creees} échéance(s) générée(s) automatiquement (janvier–novembre). "
                                if creees
                                else ""
                            )
                            if mois_payes:
                                messages.success(
                                    request,
                                    f"{prefixe}Montant réparti. Mois soldés : "
                                    f"{', '.join(str(mois) for mois in mois_payes)}.",
                                )
                            else:
                                messages.success(
                                    request,
                                    f"{prefixe}Paiement partiel enregistré.",
                                )
                            return redirect("cotisations")
        else:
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

    annees_qs = Cotisation.objects.all()
    if not is_admin:
        annees_qs = annees_qs.filter(contrat__utilisateur=request.user)
    annees = annees_qs.values_list("annee", flat=True).distinct().order_by("-annee")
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
        if ClotureAnnee.objects.filter(annee=cotisation.contrat.annee).exists():
            messages.warning(
                request,
                f"L'année {cotisation.contrat.annee} est clôturée : cette cotisation ne peut plus être supprimée.",
            )
            return redirect("cotisations")
        cotisation.delete()
        messages.success(request, "Cotisation supprimée.")
    return redirect("cotisations")


@login_required
def cotisation_payer(request, pk):
    cotisation = get_object_or_404(Cotisation, pk=pk)
    if not request.user.est_administrateur():
        return redirect("cotisations")
    if request.method == "POST":
        if ClotureAnnee.objects.filter(annee=cotisation.contrat.annee).exists():
            messages.warning(
                request,
                f"L'année {cotisation.contrat.annee} est clôturée : aucun paiement ne peut y être enregistré.",
            )
            return redirect("cotisations")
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
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return redirect(next_url)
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
    cotisations_recentes = cotisations.select_related(
        "contrat",
        "contrat__utilisateur",
    ).order_by("-annee", "-mois")[:10]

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
