from django.db import migrations

OLD = ('Pitch from data: ', 'Поле по данным: ')


def rename(apps, schema_editor):
    Venue = apps.get_model('zones', 'Venue')
    for v in Venue.objects.all():
        for prefix in OLD:
            if v.name.startswith(prefix):
                v.name = ('GPS · ' + v.name[len(prefix):])[:120]
                v.save(update_fields=['name'])


class Migration(migrations.Migration):
    dependencies = [('zones', '0001_initial')]
    operations = [migrations.RunPython(rename, migrations.RunPython.noop)]
