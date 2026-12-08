"""Kalender Kegiatan helpers: week maths, liturgical seasons and file import.

Weeks run Sunday to Saturday, like the "Jadwal Kegiatan Sepekan" in Warta Jemaat.
"""
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

BULAN = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli',
         'Agustus', 'September', 'Oktober', 'November', 'Desember']
HARI = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']  # date.weekday() order

# Swatch colours for the liturgical colours (keys match KalenderKegiatan.WARNA_CHOICES)
WARNA_CSS = {
    'putih': '#f7f2e8',
    'hijau': '#4f8a3a',
    'ungu_tua': '#4a2c6b',
    'ungu_muda': '#9b7fc4',
    'merah': '#c0392b',
    'merah_muda': '#e48fb0',
    'hitam': '#1f1f1f',
    'hitam_ungu': 'linear-gradient(90deg, #1f1f1f 50%, #4a2c6b 50%)',
}
KATEGORI_CSS = {'persidangan': '#c99a2e', 'lainnya': '#7a8c6a', 'hari_raya': '#b8704a', 'minggu': '#7a8c6a'}

FILTERS = [
    ('semua', 'Semua'),
    ('minggu', 'Ibadah Minggu'),
    ('hari_raya', 'Hari Raya'),
    ('sakramen', 'Sakramen Perjamuan'),
    ('persidangan', 'Persidangan Majelis'),
    ('lainnya', 'Lainnya'),
]


def sunday_of(d):
    """The Sunday that starts d's week."""
    return d - timedelta(days=(d.weekday() + 1) % 7)


def year_weeks(year):
    """Sundays of every week that holds at least one day of `year`."""
    s, last = sunday_of(date(year, 1, 1)), date(year, 12, 31)
    weeks = []
    while s <= last:
        weeks.append(s)
        s += timedelta(days=7)
    return weeks


def month_weeks(year, month):
    """Sundays of every week that holds at least one day of the month."""
    first = date(year, month, 1)
    last = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1))
    s, weeks = sunday_of(first), []
    while s <= last:
        weeks.append(s)
        s += timedelta(days=7)
    return weeks


def tanggal_label(d, with_year=True):
    return f'{d.day} {BULAN[d.month - 1]}' + (f' {d.year}' if with_year else '')


def week_label(sunday):
    end = sunday + timedelta(days=6)
    if sunday.year != end.year:
        return f'{tanggal_label(sunday)} – {tanggal_label(end)}'
    if sunday.month != end.month:
        return f'{tanggal_label(sunday, False)} – {tanggal_label(end)}'
    return f'{sunday.day}–{end.day} {BULAN[end.month - 1]} {end.year}'


def easter(year):
    """Western Easter Sunday (anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def advent_sundays(year):
    """The four Sundays of Advent before Christmas of `year`."""
    advent_4 = sunday_of(date(year, 12, 24))
    return [advent_4 - timedelta(days=7 * (3 - i)) for i in range(4)]


def masa(d):
    """Name of the liturgical season that d falls in."""
    y = d.year
    christmas = date(y, 12, 25)
    advent_1 = advent_sundays(y)[0]
    e = easter(y)
    ash_wednesday = e - timedelta(days=46)
    pentecost = e + timedelta(days=49)
    if d >= christmas or d <= date(y, 1, 5):
        return 'Masa Natal'
    if d >= advent_1:
        return 'Masa Adven'
    if d < ash_wednesday:
        return 'Masa Epifani'
    if d < e:
        return 'Masa Pra-Paskah'
    if d <= pentecost:
        return 'Masa Paskah'
    return 'Masa Biasa'


_BULAN_TEMA = re.compile(r'Bulan\s+(.+?)\s+[IVX]+\s*$')


def tema_minggu(sunday_entries, sunday):
    """Theme shown in the week header: "Bulan Keluarga" when a Sunday title says so,
    otherwise the liturgical season."""
    for e in sunday_entries:
        m = _BULAN_TEMA.search(e.judul)
        if m:
            return f'Bulan {m.group(1)}'
    return masa(sunday)


_SETELAH = re.compile(r'^Minggu\s+([IVXL]+)\s+setelah\s+(\S+)', re.I)
_BERNOMOR = re.compile(r'^Minggu\s+(Pra-Paskah|Paskah|Adven)\s+([IVX]+)', re.I)


def short_label(judul):
    """Short name for a week chip: "Minggu II setelah Epifani" -> "Epifani II"."""
    t = re.split(r'\s+·\s+|\s+\(', judul)[0].strip()
    m = _SETELAH.match(t)
    if m:
        return f'{m.group(2)} {m.group(1)}'
    m = _BERNOMOR.match(t)
    if m:
        return f'{m.group(1)} {m.group(2)}'
    t = re.sub(r'^Minggu\s+Biasa\s*:\s*', '', t)
    t = re.sub(r'^Bulan\s+', '', t)
    t = re.sub(r'^Minggu\s*:?\s*', '', t)
    return t or judul


# ── Import ──────────────────────────────────────────────────────────────────

COLUMNS = ['Tanggal', 'Kegiatan', 'Keterangan', 'Warna Liturgi', 'Kategori', 'Waktu', 'Tempat']

_WARNA_NAMES = {
    'putih': 'putih', 'hijau': 'hijau', 'ungu tua': 'ungu_tua', 'ungu muda': 'ungu_muda',
    'merah': 'merah', 'merah muda': 'merah_muda', 'hitam': 'hitam',
    'hitam/ungu tua': 'hitam_ungu', 'hitam / ungu tua': 'hitam_ungu', 'hitam/ ungu tua': 'hitam_ungu',
}
_KATEGORI_NAMES = {
    'minggu': 'minggu', 'ibadah minggu': 'minggu',
    'hari raya': 'hari_raya', 'hari_raya': 'hari_raya', 'ibadah khusus': 'hari_raya',
    'persidangan': 'persidangan', 'persidangan majelis': 'persidangan', 'rapat': 'persidangan',
    'lainnya': 'lainnya', 'lain': 'lainnya', 'kegiatan lain': 'lainnya',
}
_BULLET = re.compile(r'^[\s●•\-\*•]+')


@dataclass
class ParsedRow:
    line: int
    data: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


def read_table(upload, name=None):
    """Rows (lists of cell values) from an uploaded .xlsx or .csv file, header included."""
    name = (name or getattr(upload, 'name', '') or '').lower()
    if name.endswith('.xlsx'):
        from openpyxl import load_workbook
        wb = load_workbook(upload, read_only=True, data_only=True)
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    if name.endswith('.csv'):
        raw = upload.read()
        text = raw.decode('utf-8-sig') if isinstance(raw, bytes) else raw
        sample = text[:2000]
        delimiter = ';' if sample.count(';') > sample.count(',') else ','
        return list(csv.reader(io.StringIO(text), delimiter=delimiter))
    raise ValueError('Format file tidak dikenal. Gunakan Excel (.xlsx) atau .csv.')


def _parse_date(value, tahun):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or '').strip()
    if not text:
        raise ValueError('Tanggal kosong')
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        pass
    m = re.match(r'^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$', text)
    if m:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    m = re.match(r'^(\d{1,2})\s+([A-Za-z]+)(?:\s+(\d{4}))?$', text)
    if m:
        nama = m.group(2).lower()
        for i, b in enumerate(BULAN):
            if b.lower().startswith(nama[:3]):
                return date(int(m.group(3) or tahun), i + 1, int(m.group(1)))
    raise ValueError(f'Tanggal "{text}" tidak dikenali (contoh: 3 Januari 2027 atau 2027-01-03)')


def _parse_time(value):
    if value in (None, ''):
        return None
    if isinstance(value, time):
        return value
    if isinstance(value, datetime):
        return value.time()
    m = re.search(r'(\d{1,2})[.:](\d{2})', str(value))
    if not m:
        raise ValueError(f'Waktu "{value}" tidak dikenali (contoh: 17.00)')
    return time(int(m.group(1)), int(m.group(2)))


def _clean_lines(value):
    lines = []
    for line in str(value or '').replace('\r', '\n').split('\n'):
        line = _BULLET.sub('', line).strip()
        if line:
            lines.append(line)
    return lines


def guess_kategori(tanggal, judul):
    j = judul.lower()
    if 'persidangan' in j or 'rapat' in j or 'raker' in j:
        return 'persidangan' if 'persidangan' in j else 'lainnya'
    if j.startswith('minggu'):  # on a weekday this triggers the "not a Sunday" warning
        return 'minggu'
    if j.startswith('ibadah') or j.startswith('hari') or 'paskah' in j or 'pentakosta' in j:
        return 'hari_raya'
    return 'lainnya'


def parse_rows(rows, tahun):
    """Check and convert table rows into KalenderKegiatan field values.

    The header row decides the column order, so the office can reorder or skip
    optional columns. Rows without a date continue the previous row (a calendar
    row that broke across two pages in Word).
    """
    if not rows:
        return []
    header = [str(c or '').strip().lower() for c in rows[0]]
    idx = {col: header.index(col.lower()) for col in COLUMNS if col.lower() in header}
    missing = [c for c in ('Tanggal', 'Kegiatan') if c not in idx]
    if missing:
        raise ValueError('Kolom wajib tidak ada: ' + ', '.join(missing) +
                         '. Baris pertama harus berisi judul kolom: ' + ', '.join(COLUMNS))

    def cell(row, col):
        i = idx.get(col)
        return row[i] if i is not None and i < len(row) else None

    parsed = []
    for n, row in enumerate(rows[1:], start=2):
        if not any(str(c or '').strip() for c in row):
            continue
        raw_date = cell(row, 'Tanggal')
        judul_lines = _clean_lines(cell(row, 'Kegiatan'))
        notes = _clean_lines(cell(row, 'Keterangan'))
        if not str(raw_date or '').strip() and parsed:
            prev = parsed[-1]
            prev.data['judul'] = ' · '.join([prev.data.get('judul', '')] + judul_lines).strip(' ·')
            prev.data['keterangan'] = '\n'.join(filter(None, [prev.data.get('keterangan', '')] + notes))
            prev.warnings.append(f'Baris {n} tanpa tanggal digabung ke baris ini.')
            continue

        p = ParsedRow(line=n)
        parsed.append(p)
        try:
            tanggal = _parse_date(raw_date, tahun)
        except ValueError as exc:
            p.errors.append(str(exc))
            continue
        judul = ' · '.join(judul_lines)
        if not judul:
            p.errors.append('Kolom Kegiatan kosong')
            continue

        warna_raw = str(cell(row, 'Warna Liturgi') or '').strip()
        warna = _WARNA_NAMES.get(re.sub(r'\s+', ' ', warna_raw.lower()), '')
        if warna_raw and not warna:
            p.warnings.append(f'Warna "{warna_raw}" tidak dikenal, dikosongkan.')

        kat_raw = str(cell(row, 'Kategori') or '').strip().lower()
        kategori = _KATEGORI_NAMES.get(kat_raw) or guess_kategori(tanggal, judul)
        if kat_raw and kat_raw not in _KATEGORI_NAMES:
            p.warnings.append(f'Kategori "{kat_raw}" tidak dikenal, ditebak: {kategori}.')

        try:
            waktu = _parse_time(cell(row, 'Waktu'))
        except ValueError as exc:
            p.warnings.append(str(exc) + ', dikosongkan.')
            waktu = None

        if tanggal.year != tahun:
            p.warnings.append(f'Tanggal di luar tahun {tahun}.')
        if kategori == 'minggu' and tanggal.weekday() != 6:
            p.warnings.append(f'Kategori Ibadah Minggu, tetapi {tanggal_label(tanggal)} jatuh pada hari {HARI[tanggal.weekday()]}.')
        if kategori == 'minggu' and not warna:
            p.warnings.append('Ibadah Minggu tanpa warna liturgi.')
        # A year other than this one is suspicious ("Penutupan Bulan Keluarga 2026" in
        # the 2027 calendar), except inside a term of office ("periode 2024 – 2026").
        text = re.sub(r'periode[^;\n]*', '', '\n'.join([judul] + notes), flags=re.I)
        other_years = sorted({y for y in re.findall(r'\b(20\d\d)\b', text) if int(y) not in (tahun, tahun + 1)})
        if other_years:
            p.warnings.append(f'Menyebut tahun {", ".join(other_years)}, padahal kalender {tahun}. Benarkah?')

        p.data = {
            'tanggal': tanggal,
            'judul': judul[:200],
            'keterangan': '\n'.join(notes),
            'kategori': kategori,
            'warna_liturgi': warna,
            'ada_sakramen': any(re.search(r'pelayanan sakramen', x, re.I) for x in notes + judul_lines),
            'waktu': waktu,
            'tempat': str(cell(row, 'Tempat') or '').strip()[:200],
        }
    return parsed


def to_session(parsed):
    """JSON-safe copy of the valid rows, to keep between preview and save."""
    out = []
    for p in parsed:
        if p.errors or not p.data:
            continue
        d = dict(p.data)
        d['tanggal'] = d['tanggal'].isoformat()
        d['waktu'] = d['waktu'].strftime('%H:%M') if d['waktu'] else None
        out.append(d)
    return out


def from_session(rows):
    out = []
    for d in rows:
        d = dict(d)
        d['tanggal'] = date.fromisoformat(d['tanggal'])
        d['waktu'] = time.fromisoformat(d['waktu']) if d['waktu'] else None
        out.append(d)
    return out


def save_rows(rows, model):
    """Create entries, skipping any whose date and title already exist. Returns (added, skipped)."""
    added = skipped = 0
    for d in rows:
        if model.objects.filter(tanggal=d['tanggal'], judul=d['judul']).exists():
            skipped += 1
            continue
        model.objects.create(**d)
        added += 1
    return added, skipped


def template_workbook():
    """An .xlsx template with the expected columns, two example rows and instructions."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = 'Kalender'
    ws.append(COLUMNS)
    ws.append(['3 Januari 2027', 'Minggu II setelah Natal',
               'Peneguhan Penatua & Diaken periode 2027 – 2029\nPelerehan Penatua & Diaken periode 2024 – 2026',
               'Putih', 'Ibadah Minggu', '', ''])
    ws.append(['4 Januari 2027', 'Persidangan Majelis Gereja', 'Sensuramorum', '', 'Persidangan Majelis', '', ''])
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill('solid', fgColor='F0E8DC')
    for col, width in zip('ABCDEFG', (16, 40, 55, 16, 20, 10, 24)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical='top')

    info = wb.create_sheet('Petunjuk')
    for line in [
        'Cara mengisi Kalender Kegiatan',
        '',
        'Tanggal: mis. "3 Januari 2027", "3 Januari" (tahun diambil dari form impor) atau 2027-01-03.',
        'Kegiatan: nama kegiatan / nama Minggu. Wajib.',
        'Keterangan: satu baris per poin (Alt+Enter untuk baris baru di Excel).',
        'Warna Liturgi: Putih, Hijau, Ungu Tua, Ungu Muda, Merah, Merah Muda, Hitam, Hitam/Ungu Tua.',
        'Kategori (boleh kosong, akan ditebak): Ibadah Minggu, Hari Raya, Persidangan Majelis, Lainnya.',
        'Waktu dan Tempat: opsional, untuk kegiatan khusus. Waktu mis. 17.00.',
        '',
        '"Pelayanan Sakramen Perjamuan" di Keterangan otomatis ditandai sebagai Sakramen.',
        'Baris yang tanggal dan kegiatannya sudah ada di website akan dilewati.',
    ]:
        info.append([line])
    info['A1'].font = Font(bold=True, size=13)
    info.column_dimensions['A'].width = 100

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
