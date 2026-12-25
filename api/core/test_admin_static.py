from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.templatetags.static import static
from django.test import TestCase, override_settings
from django.urls import reverse

from config import settings as production


class AdminStaticTests(TestCase):
    def test_admin_uses_versioned_files_from_an_existing_static_volume(self) -> None:
        with TemporaryDirectory() as directory, override_settings(
            DEBUG=False, STATIC_ROOT=directory, STORAGES=production.STORAGES,
        ):
            root = Path(directory)
            previous = root / 'previous.css'
            previous.write_text('/* previous release */', encoding='utf-8')
            call_command('collectstatic', interactive=False, verbosity=0)
            self.client.force_login(User.objects.create_superuser(username='admin'))
            response = self.client.get(reverse('admin:races_racependingchange_changelist'))
            for name in ('core/admin.css', 'unfold/js/alpine/alpine.focus.js'):
                url = static(name)
                self.assertNotEqual(url, settings.STATIC_URL + name)
                self.assertContains(response, url)
                self.assertGreater((root / url.removeprefix(settings.STATIC_URL)).stat().st_size, 0)
            self.assertTrue(previous.exists())
