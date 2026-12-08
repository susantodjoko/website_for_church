from datetime import date
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from .context_processors import natal_greeting

TODAY = 'website.context_processors.timezone.localdate'


class NatalGreetingTest(TestCase):
    def test_season_runs_from_december_to_epifani(self):
        self.assertIsNone(natal_greeting(date(2026, 11, 30)))
        self.assertEqual(natal_greeting(date(2026, 12, 1)), 'Selamat Menyambut Natal 2026')
        self.assertEqual(natal_greeting(date(2026, 12, 24)), 'Selamat Menyambut Natal 2026')
        self.assertEqual(natal_greeting(date(2026, 12, 25)), 'Selamat Natal 2026')
        self.assertEqual(natal_greeting(date(2027, 1, 6)), 'Selamat Natal 2026 & Tahun Baru 2027')
        self.assertIsNone(natal_greeting(date(2027, 1, 7)))


class AdventBandTest(TestCase):
    def setUp(self):
        from .models import BacaanHarian
        BacaanHarian.objects.create(tanggal=date(2026, 12, 6), keterangan='Minggu Adven II', warna='Ungu',
                                    bacaan_1='Yesaya 40:1-11', injil='Markus 1:1-8',
                                    tema='Persiapkan Yang Terbaik BagiNya')
        BacaanHarian.objects.create(tanggal=date(2026, 12, 25), keterangan='Natal', warna='Putih',
                                    bacaan_1='Yesaya 52:7-10', tema='Sang Firman Yang Meraga dan Membumi')

    def band(self, today):
        from .views import _advent_band
        return _advent_band(today)

    def test_advent_sundays(self):
        from .kalender import advent_sundays
        self.assertEqual(advent_sundays(2026), [date(2026, 11, 29), date(2026, 12, 6), date(2026, 12, 13), date(2026, 12, 20)])
        self.assertEqual(advent_sundays(2028)[-1], date(2028, 12, 24))  # Christmas Eve on a Sunday

    def test_one_candle_more_each_sunday(self):
        b = self.band(date(2026, 12, 8))
        self.assertEqual(b['lit'], 2)
        self.assertFalse(b['is_natal'])
        self.assertEqual(b['heading'], 'Minggu Adven II')
        self.assertEqual(b['tema'], 'Persiapkan Yang Terbaik BagiNya')
        self.assertEqual(b['countdown'], '17 hari lagi')
        self.assertEqual([w['current'] for w in b['weeks']], [False, True, False, False])
        self.assertEqual(self.band(date(2026, 12, 13))['lit'], 3)

    def test_christmas_lights_everything_until_epifani(self):
        b = self.band(date(2026, 12, 25))
        self.assertTrue(b['is_natal'])
        self.assertEqual(b['lit'], 4)
        self.assertEqual(b['date_line'], 'Jumat, 25 Desember 2026')
        self.assertEqual(b['countdown'], 'hari ini')
        self.assertTrue(self.band(date(2027, 1, 3))['is_natal'])
        self.assertIsNone(self.band(date(2027, 1, 7)))
        self.assertIsNone(self.band(date(2026, 11, 30)))

    def test_home_shows_wreath_and_lanterns(self):
        with mock.patch(TODAY, return_value=date(2026, 12, 8)), \
             mock.patch('website.views._jakarta_today', return_value=date(2026, 12, 8)):
            r = self.client.get(reverse('website:home'))
        self.assertContains(r, 'Masa Adven · lilin kedua menyala')
        self.assertContains(r, 'natal-lantern--b')
        self.assertContains(r, '2 dari 4 lilin menyala')


class NatalPagesTest(TestCase):
    def test_home_shows_greeting_in_season(self):
        with mock.patch(TODAY, return_value=date(2026, 12, 25)):
            r = self.client.get(reverse('website:home'))
        self.assertContains(r, 'class="musim-natal"')
        self.assertContains(r, 'Selamat Natal 2026')
        self.assertContains(r, 'natal-sky')

    def test_other_pages_get_only_the_menu_touch(self):
        with mock.patch(TODAY, return_value=date(2026, 12, 25)):
            r = self.client.get(reverse('website:kalender'))
        self.assertContains(r, 'class="musim-natal"')
        self.assertContains(r, 'natal-star')
        self.assertNotContains(r, 'natal-salam')

    def test_off_season_and_preview_switch(self):
        with mock.patch(TODAY, return_value=date(2027, 3, 1)):
            self.assertNotContains(self.client.get(reverse('website:home')), 'musim-natal')
            self.assertContains(self.client.get(reverse('website:home') + '?natal=1'), 'Selamat Menyambut Natal 2027')
        with mock.patch(TODAY, return_value=date(2026, 12, 25)):
            self.assertNotContains(self.client.get(reverse('website:home') + '?natal=0'), 'musim-natal')
