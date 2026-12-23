import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('aemtli', '0002_geloescht_entfallen'),
        ('wg', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='aemtli',
            name='intervall_wochen',
            field=models.PositiveSmallIntegerField(default=1, validators=[django.core.validators.MinValueValidator(1)]),
        ),
        migrations.AddConstraint(
            model_name='aemtli',
            constraint=models.CheckConstraint(condition=models.Q(('intervall_wochen__gte', 1)), name='intervall_mindestens_1'),
        ),
    ]
