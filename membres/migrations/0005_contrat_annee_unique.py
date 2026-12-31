from django.db import migrations, models


def populate_annee(apps, schema_editor):
    Contrat = apps.get_model("membres", "Contrat")
    for contrat in Contrat.objects.all().iterator():
        contrat.annee = (
            contrat.date_debut.year
            if contrat.date_debut
            else 2026
        )
        contrat.save(update_fields=["annee"])


class Migration(migrations.Migration):
    dependencies = [
        ("membres", "0004_alter_utilisateur_matricule_esforca"),
    ]

    operations = [
        migrations.AddField(
            model_name="contrat",
            name="annee",
            field=models.PositiveSmallIntegerField(default=2026),
            preserve_default=False,
        ),
        migrations.RunPython(populate_annee, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="contrat",
            name="date_debut",
        ),
        migrations.RemoveField(
            model_name="contrat",
            name="date_fin",
        ),
        migrations.AlterUniqueTogether(
            name="contrat",
            unique_together={("utilisateur", "annee")},
        ),
    ]
