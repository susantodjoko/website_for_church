from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from website import kalender
from website.models import KalenderKegiatan


class Command(BaseCommand):
    help = (
        'Import a Kalender Kegiatan from .xlsx or .csv (columns: Tanggal, Kegiatan, '
        'Keterangan, Warna Liturgi, optional Kategori, Waktu, Tempat). Rows whose date '
        'and title already exist are skipped, so it is safe to run again. Staff can do '
        'the same from the editor with "Impor dari Excel".'
    )

    def add_arguments(self, parser):
        parser.add_argument('path', help='e.g. website/data/kalender_2027.csv')
        parser.add_argument('--tahun', type=int, required=True,
                            help='Calendar year, used for dates written without a year')
        parser.add_argument('--dry-run', action='store_true', help='Check the file without saving')

    @transaction.atomic
    def handle(self, *args, **options):
        path = options['path']
        try:
            with open(path, 'rb') as f:
                parsed = kalender.parse_rows(kalender.read_table(f, name=path), options['tahun'])
        except (OSError, ValueError) as exc:
            raise CommandError(str(exc))

        for p in parsed:
            for msg in p.errors:
                self.stdout.write(self.style.ERROR(f'  baris {p.line}: {msg}'))
            for msg in p.warnings:
                self.stdout.write(self.style.WARNING(f'  baris {p.line}: {msg}'))
        valid = [p for p in parsed if p.data and not p.errors]
        n_error = len(parsed) - len(valid)

        if options['dry_run']:
            self.stdout.write(f'{len(valid)} rows OK, {n_error} with errors. Nothing saved (--dry-run).')
            return
        added, skipped = kalender.save_rows([p.data for p in valid], KalenderKegiatan)
        self.stdout.write(self.style.SUCCESS(
            f'{added} kegiatan imported, {skipped} skipped (already there), {n_error} rows with errors.'
        ))
