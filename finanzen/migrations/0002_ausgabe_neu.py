# Ersetzt das Platzhalter-Modell Ausgabe aus 0001 durch das vollständige Finanzen-Modell (F3, F4).
# Die alte Ausgabe hatte nie eine View, daher gibt es keine Daten zu übernehmen: löschen und neu anlegen
# ist einfacher als Pflichtfelder mit erfundenen Standardwerten nachzurüsten.

import django.core.validators
import django.db.models.deletion
from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('finanzen', '0001_initial'),
        ('wg', '0001_initial'),
    ]

    operations = [
        migrations.DeleteModel(name='Ausgabe'),
        migrations.CreateModel(
            name='Ausgabe',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('beschreibung', models.CharField(max_length=200)),
                ('betrag', models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('datum', models.DateField()),
                ('erfasst_am', models.DateTimeField(auto_now_add=True)),
                ('bezahlt_von', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='bezahlte_ausgaben', to='wg.mitgliedschaft')),
                ('erfasst_von', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='erfasste_ausgaben', to='wg.mitgliedschaft')),
            ],
            options={
                'ordering': ['-datum', '-erfasst_am'],
            },
        ),
        migrations.CreateModel(
            name='Artikel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('bezeichnung', models.CharField(max_length=100)),
                ('menge', models.CharField(blank=True, max_length=50)),
                ('erfasst_am', models.DateTimeField(auto_now_add=True)),
                ('gekauft_am', models.DateTimeField(blank=True, null=True)),
                ('gekauft_von', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='gekaufte_artikel', to='wg.mitgliedschaft')),
                ('wg', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='artikel', to='wg.wg')),
                ('ausgabe', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='artikel', to='finanzen.ausgabe')),
            ],
            options={
                'verbose_name_plural': 'Artikel',
                'ordering': ['erfasst_am', 'id'],
            },
        ),
        migrations.CreateModel(
            name='Ausgabenanteil',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('betrag', models.DecimalField(decimal_places=2, max_digits=10)),
                ('ausgabe', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='anteile', to='finanzen.ausgabe')),
                ('schuldner', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='anteile', to='wg.mitgliedschaft')),
            ],
        ),
        migrations.CreateModel(
            name='Rueckzahlung',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('betrag', models.DecimalField(decimal_places=2, max_digits=10, validators=[django.core.validators.MinValueValidator(Decimal('0.01'))])),
                ('datum', models.DateField()),
                ('erfasst_am', models.DateTimeField(auto_now_add=True)),
                ('an', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='erhaltene_rueckzahlungen', to='wg.mitgliedschaft')),
                ('von', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='geleistete_rueckzahlungen', to='wg.mitgliedschaft')),
            ],
            options={
                'ordering': ['-datum', '-erfasst_am'],
            },
        ),
        migrations.AddConstraint(
            model_name='ausgabe',
            constraint=models.CheckConstraint(condition=models.Q(('betrag__gt', 0)), name='ausgabe_betrag_positiv'),
        ),
        migrations.AddConstraint(
            model_name='ausgabenanteil',
            constraint=models.UniqueConstraint(fields=('ausgabe', 'schuldner'), name='ein_anteil_pro_person'),
        ),
        migrations.AddConstraint(
            model_name='ausgabenanteil',
            constraint=models.CheckConstraint(condition=models.Q(('betrag__gte', 0)), name='anteil_nicht_negativ'),
        ),
        migrations.AddConstraint(
            model_name='rueckzahlung',
            constraint=models.CheckConstraint(condition=models.Q(('betrag__gt', 0)), name='rueckzahlung_betrag_positiv'),
        ),
        migrations.AddConstraint(
            model_name='rueckzahlung',
            constraint=models.CheckConstraint(condition=models.Q(('von', models.F('an')), _negated=True), name='rueckzahlung_nicht_an_sich_selbst'),
        ),
    ]
