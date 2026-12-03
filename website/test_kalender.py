import io
from datetime import date, time
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from . import kalender
from .models import KalenderKegiatan


class KalenderHelpersTest(TestCase):
    def test_weeks_start_on_sunday(self):
        self.assertEqual(kalender.sunday_of(date(2027, 1, 23)), date(2027, 1, 17))  # Saturday
        self.assertEqual(kalender.sunday_of(date(2027, 1, 17)), date(2027, 1, 17))  # Sunday itself
        self.assertEqual(kalender.month_weeks(2027, 1)[0], date(2026, 12, 27))     # holds 1–2 Jan
        self.assertEqual(len(kalender.year_weeks(2027)), 53)

    def test_easter_and_seasons(self):
        self.assertEqual(kalender.easter(2027), date(2027, 3, 28))
        self.assertEqual(kalender.easter(2026), date(2026, 4, 5))
        self.assertEqual(kalender.masa(date(2027, 1, 17)), 'Masa Epifani')
        self.assertEqual(kalender.masa(date(2027, 2, 10)), 'Masa Pra-Paskah')  # Rabu Abu
        self.assertEqual(kalender.masa(date(2027, 5, 16)), 'Masa Paskah')      # Pentakosta
        self.assertEqual(kalender.masa(date(2027, 7, 4)), 'Masa Biasa')
        self.assertEqual(kalender.masa(date(2027, 11, 28)), 'Masa Adven')
        self.assertEqual(kalender.masa(date(2027, 12, 26)), 'Masa Natal')

    def test_short_labels(self):
        cases = {
            'Minggu II setelah Epifani': 'Epifani II',
            'Minggu I setelah Epifani · Minggu Pembaptisan Tuhan': 'Epifani I',
            'Minggu Pra-Paskah III': 'Pra-Paskah III',
            'Minggu Adven I (Tahun Baru Liturgi)': 'Adven I',
            'Minggu Biasa: Bulan Keluarga II': 'Keluarga II',
            'Minggu Palmarum': 'Palmarum',
        }
        for judul, label in cases.items():
            self.assertEqual(kalender.short_label(judul), label)


class KalenderImportParseTest(TestCase):
    HEADER = ['Tanggal', 'Kegiatan', 'Keterangan', 'Warna Liturgi']

    def test_reads_word_style_rows(self):
        rows = [
            self.HEADER,
            ['17 Januari', 'Minggu II setelah Epifani',
             '● Pelayanan Sakramen Perjamuan Awal Tahun di Induk & Pepanthan (I)', 'Hijau'],
            ['26 Maret', 'Ibadah JUMAT AGUNG', '', 'Hitam/ Ungu Tua'],
        ]
        a, b = kalender.parse_rows(rows, 2027)
        self.assertEqual(a.data['tanggal'], date(2027, 1, 17))
        self.assertEqual(a.data['kategori'], 'minggu')
        self.assertEqual(a.data['warna_liturgi'], 'hijau')
        self.assertTrue(a.data['ada_sakramen'])
        self.assertEqual(a.data['keterangan'], 'Pelayanan Sakramen Perjamuan Awal Tahun di Induk & Pepanthan (I)')
        self.assertEqual(b.data['warna_liturgi'], 'hitam_ungu')
        self.assertEqual(b.data['kategori'], 'hari_raya')
        self.assertEqual(a.warnings + b.warnings, [])

    def test_row_without_date_joins_the_previous_one(self):
        rows = [
            self.HEADER,
            ['31 Oktober', 'Minggu Biasa', 'Penutupan Bulan Keluarga 2027', 'Hijau'],
            ['', 'Hari Reformasi Gereja', 'Minggu V Intergenerasional', ''],
        ]
        (p,) = kalender.parse_rows(rows, 2027)
        self.assertEqual(p.data['judul'], 'Minggu Biasa · Hari Reformasi Gereja')
        self.assertEqual(p.data['keterangan'], 'Penutupan Bulan Keluarga 2027\nMinggu V Intergenerasional')

    def test_warnings_and_errors(self):
        rows = [
            self.HEADER,
            ['31 Oktober', 'Minggu Biasa', 'Penutupan Bulan Keluarga 2026', 'Hijau'],
            ['18 Oktober', 'Minggu Biasa', '', 'Biru'],
            ['3 Januari', 'Minggu II setelah Natal', 'Pelerehan periode 1 Januari 2024 – 31 Desember 2026', 'Putih'],
            ['bukan tanggal', 'Rapat', '', ''],
        ]
        wrong_year, not_sunday, periode_ok, bad_date = kalender.parse_rows(rows, 2027)
        self.assertIn('2026', wrong_year.warnings[0])
        self.assertTrue(any('tidak dikenal' in w for w in not_sunday.warnings))
        self.assertTrue(any('hari Senin' in w for w in not_sunday.warnings))
        self.assertEqual(periode_ok.warnings, [])
        self.assertTrue(bad_date.errors)

    def test_missing_columns(self):
        with self.assertRaises(ValueError):
            kalender.parse_rows([['Tanggal', 'Judul']], 2027)


class KalenderPageTest(TestCase):
    def setUp(self):
        mk = KalenderKegiatan.objects.create
        self.sunday = mk(tanggal=date(2027, 1, 17), judul='Minggu II setelah Epifani', kategori='minggu',
                         warna_liturgi='hijau', ada_sakramen=True,
                         keterangan='Pelayanan Sakramen Perjamuan Awal Tahun di Induk & Pepanthan (I)')
        mk(tanggal=date(2027, 1, 18), judul='Persidangan Majelis Gereja', kategori='persidangan')
        mk(tanggal=date(2027, 1, 23), judul='Retret Pemuda', waktu=time(8, 0), tempat='Kopeng')  # Saturday
        mk(tanggal=date(2027, 1, 24), judul='Minggu III setelah Epifani', kategori='minggu', warna_liturgi='hijau')
        mk(tanggal=date(2027, 1, 19), judul='Rahasia', is_published=False)

    def get(self, query):
        return self.client.get(reverse('website:kalender') + query)

    def test_week_runs_sunday_to_saturday(self):
        r = self.get('?minggu=2027-01-20')
        self.assertEqual([e.judul for e in r.context['entries']],
                         ['Minggu II setelah Epifani', 'Persidangan Majelis Gereja', 'Retret Pemuda'])
        self.assertContains(r, '17–23 Januari 2027')
        self.assertContains(r, 'Masa Epifani')
        self.assertContains(r, 'Pukul 08.00 WIB')
        self.assertNotContains(r, 'Rahasia')

    def test_filters(self):
        r = self.get('?minggu=2027-01-17&f=sakramen')
        self.assertEqual([e.judul for e in r.context['entries']], ['Minggu II setelah Epifani'])
        r = self.get('?minggu=2027-01-17&f=persidangan')
        self.assertEqual([e.judul for e in r.context['entries']], ['Persidangan Majelis Gereja'])

    def test_month_and_year_views(self):
        r = self.get('?tampilan=bulan&bulan=2027-01')
        self.assertContains(r, 'Januari 2027')
        self.assertContains(r, 'Minggu III setelah Epifani')
        r = self.get('?tampilan=tahun&bulan=2027-01&f=minggu')
        self.assertContains(r, 'Setahun 2027')
        self.assertContains(r, 'Minggu II setelah Epifani')
        self.assertNotContains(r, 'Retret Pemuda')

    def test_ribbon_marks_the_week_and_its_colour(self):
        r = self.get('?minggu=2027-01-17&bulan=2027-01')
        self.assertEqual(len(r.context['ribbon']), 53)
        current = [w for w in r.context['ribbon'] if w['current']]
        self.assertEqual(len(current), 1)
        self.assertEqual(current[0]['color'], kalender.WARNA_CSS['hijau'])
        self.assertTrue(current[0]['sakramen'])

    def test_bad_parameters_fall_back(self):
        self.assertEqual(self.get('?minggu=kemarin&bulan=x&tampilan=aneh&f=lain').status_code, 200)

    def test_points_later_year_when_this_year_is_empty(self):
        r = self.get('?bulan=2026-12')
        self.assertContains(r, 'Lihat Kalender 2027')

    def test_old_events_url_redirects_permanently(self):
        r = self.client.get('/events/')
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r['Location'], reverse('website:kalender'))

    def test_sitemap_lists_kalender(self):
        self.assertContains(self.client.get('/sitemap.xml'), '/kalender/')

    def test_home_strip_shows_this_week(self):
        with mock.patch('website.views._jakarta_today', return_value=date(2027, 1, 19)):
            r = self.client.get(reverse('website:home'))
        self.assertContains(r, 'Kalender Minggu Ini')
        self.assertContains(r, 'Persidangan Majelis Gereja')


class KalenderAdminImportTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin', 'a@example.com', 'pw')
        self.client.force_login(self.admin)
        self.url = reverse('content_admin:website_kalenderkegiatan_impor')

    def test_upload_preview_then_save(self):
        csv_text = ('Tanggal,Kegiatan,Keterangan,Warna Liturgi\n'
                    '2027-01-17,Minggu II setelah Epifani,Pelayanan Sakramen Perjamuan,Hijau\n'
                    '2027-01-18,Persidangan Majelis Gereja,,\n')
        upload = SimpleUploadedFile('kalender.csv', csv_text.encode('utf-8'), content_type='text/csv')
        r = self.client.post(self.url, {'file': upload, 'tahun': 2027})
        self.assertContains(r, 'Siap disimpan: <strong>2</strong>', html=False)
        self.assertEqual(KalenderKegiatan.objects.count(), 0)  # preview only

        r = self.client.post(self.url, {'step': 'simpan'})
        self.assertRedirects(r, reverse('content_admin:website_kalenderkegiatan_changelist'))
        self.assertEqual(KalenderKegiatan.objects.count(), 2)
        self.assertTrue(KalenderKegiatan.objects.get(tanggal=date(2027, 1, 17)).ada_sakramen)

        # Importing the same file again skips what is already there
        upload = SimpleUploadedFile('kalender.csv', csv_text.encode('utf-8'), content_type='text/csv')
        r = self.client.post(self.url, {'file': upload, 'tahun': 2027})
        self.assertContains(r, 'Sudah ada (dilewati): <strong>2</strong>', html=False)

    def test_xlsx_upload(self):
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.append(['Tanggal', 'Kegiatan', 'Keterangan', 'Warna Liturgi'])
        wb.active.append([date(2027, 3, 28), 'MINGGU PASKAH', '', 'Putih'])
        buf = io.BytesIO()
        wb.save(buf)
        upload = SimpleUploadedFile('kalender.xlsx', buf.getvalue())
        r = self.client.post(self.url, {'file': upload, 'tahun': 2027})
        self.assertContains(r, 'MINGGU PASKAH')
        self.assertContains(r, 'Siap disimpan: <strong>1</strong>', html=False)

    def test_template_download(self):
        r = self.client.get(reverse('content_admin:website_kalenderkegiatan_template'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('spreadsheetml', r['Content-Type'])

    def test_changelist_has_import_button(self):
        r = self.client.get(reverse('content_admin:website_kalenderkegiatan_changelist'))
        self.assertContains(r, 'Impor dari Excel')

    def test_edit_form_has_optional_event_details(self):
        r = self.client.get(reverse('content_admin:website_kalenderkegiatan_add'))
        self.assertContains(r, 'Detail kegiatan khusus (opsional)')
        self.assertContains(r, 'tautan_pendaftaran')

    def test_old_events_are_read_only_and_gone_from_content_editor(self):
        self.assertEqual(self.client.get('/admin/website/event/add/').status_code, 403)
        self.assertEqual(self.client.get('/konten/website/event/').status_code, 404)
