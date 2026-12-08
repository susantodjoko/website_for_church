"""Turn the Sinode GKJ "Daftar Bacaan Alkitab" .docx (2027 layout) into the two
CSV files that `manage.py import_bacaan` reads. Needs only Python, not Word.

    python -I scripts/bacaan/docx_to_csv.py "<list>.docx" 2027 \
        website/data/bacaan_2027.csv website/data/tema_bulan_2027.csv

2027 layout: each month starts with paragraphs "Januari 2027 (Bulan X)" and
"Tema: ...", followed by a table HARI, TANGGAL | BACAAN I | TANGGAPAN | BACAAN II
| BACAAN INJIL | TEMA. The first cell holds the date, then the occasion and the
week name, with the liturgical colour in brackets. (The 2026 list had a different
layout; it was converted with dump_word_tables.ps1 + cells_to_csv.py.)

Every correction is printed so it can be checked by eye. YEAR_FIXES holds the
ones that only apply to one year's list.
"""
import csv
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
MONTHS = ['januari', 'februari', 'maret', 'april', 'mei', 'juni', 'juli',
          'agustus', 'september', 'oktober', 'november', 'desember']
DAYS = ['senin', 'selasa', 'rabu', 'kamis', 'jumat', 'sabtu', 'minggu']
DATE_RE = re.compile(r'^(\w+)[.,]?\s+(\d{1,2})\s+(\w+)\s+(\d{4})$')
MONTH_RE = re.compile(r'^(\w+)\s+(\d{4})\s*(?:\((.+)\))?$')
COLOUR_RE = re.compile(r'\s*\(?\s*((?:Putih|Hijau|Ungu|Merah|Hitam|Emas|Muda|Tua|/|\s)+)\)\s*$', re.I)
WEEK_RE = re.compile(r'^Minggu,?\s+(.*setelah|Prapaskah|Paskah|Adven|Pentakosta|Kristus Raja)', re.I)
EMPTY_THEMES = {'', '(LPPS)', '(KesPel)', '(Keesaan)'}

# Corrections for one year's list: {(iso date, column): (wrong, right, reason)}.
# Columns: label, bacaan_1, tanggapan, bacaan_2, injil.
YEAR_FIXES = {
    2027: {
        ('2027-03-28', 'bacaan_2'): ('1 Korintus 15:11-11', '1 Korintus 15:1-11', 'verse range'),
        ('2027-04-30', 'bacaan_2'): ('Kisah Para Rasul 34-43', 'Kisah Para Rasul 10:34-43', 'chapter missing; 29 Apr is 10:1-34'),
        ('2027-05-01', 'injil'): ('Markus 10:4', 'Markus 10:42-45', 'verse range cut off'),
        ('2027-05-03', 'bacaan_2'): ('Timotius 6:11-12', '1 Timotius 6:11-12', '1 or 2 Timotius missing'),
        ('2027-05-04', 'bacaan_2'): ('Timotius 6:13-16', '1 Timotius 6:13-16', '1 or 2 Timotius missing'),
        ('2027-11-20', 'injil'): ('Yohanes 3:31-46', 'Yohanes 3:31-36', 'Yohanes 3 has 36 verses'),
        ('2027-11-20', 'tanggapan'): ('', 'Mazmur 93', 'psalm missing; Thu–Sun that week use Mazmur 93'),
        ('2027-12-24', 'bacaan_2'): ('Titus 2:11-24', 'Titus 2:11-14', 'Titus 2 has 15 verses'),
        ('2027-12-21', 'bacaan_2'): ('Roma', '', 'chapter and verses missing; left empty, ask the Sinode'),
        ('2027-08-17', 'label'): ('HUT Kemerdekaan RI ke-81', 'HUT Kemerdekaan RI ke-82', '1945 + 82 = 2027'),
        # Not fixed: Sunday numbers after Pentakosta jump from IX (18 Jul) to XX (25 Jul) and
        # stay 10 too high, except 5 Sep (XVI) and 3 Okt (XX), which match the true count.
        # Left as printed; to be confirmed with the Sinode.
    },
}

log = []


def para_text(p):
    out = []
    for node in p.iter():
        if node.tag == W + 't' and node.text:
            out.append(node.text)
        elif node.tag in (W + 'br', W + 'cr'):
            out.append('\n')
        elif node.tag == W + 'tab':
            out.append(' ')
    return ''.join(out).strip()


def cell_lines(tc):
    lines = []
    for p in tc.findall(W + 'p'):
        lines += [x.strip() for x in para_text(p).split('\n') if x.strip()]
    return lines


def clean_ref(lines):
    """One reading cell -> "A" or "A atau B"."""
    parts = [x.strip() for line in lines for x in line.split('/')]
    out = []
    for t in parts:
        t = re.sub(r'\s+', ' ', t).strip().rstrip(';').strip()
        if t in ('', '-'):
            continue
        t = t.replace('—', '-').replace('–', '-')
        t = re.sub(r'^(Masmur|Mamur)\b', 'Mazmur', t)
        t = t.replace('Kejadiann', 'Kejadian').replace('Raja-Raja', 'Raja-raja').replace('Hakim-Hakim', 'Hakim-hakim')
        t = re.sub(r'^Kisah\.? (Pr\.?|Para) ?[Rr]asul ?', 'Kisah Para Rasul ', t)
        t = re.sub(r'^III ', '3 ', t)
        t = re.sub(r'^II ', '2 ', t)
        t = re.sub(r'^I ', '1 ', t)
        t = re.sub(r'^([A-Za-z]+):(\d)', r'\1 \2', t)            # Yesaya:38 -> Yesaya 38
        t = re.sub(r'(\d+):(\d+):(\d+)$', r'\1:\2-\3', t)         # 119:169:176 -> 119:169-176
        t = re.sub(r'(\d+):-(\d)', r'\1:1-\2', t)                 # 92:-4 -> 92:1-4
        out.append(t)
    return ' atau '.join(out)


def split_first_cell(lines):
    """First cell -> (date, [labels], colour). Lines after the date are the occasion
    and the week name; a bracketed colour can end any of them."""
    joined = ' '.join(lines)
    m = re.match(r'^(\w+[.,]?\s+\d{1,2}\s+\w+\s+\d{4})\s*(.*)$', lines[0]) if lines else None
    if not m:
        return None, [], ''
    head, rest = m.groups()
    labels, colour = [], ''
    for line in ([rest] if rest else []) + lines[1:]:
        cm = COLOUR_RE.search(line)
        if cm and re.search(r'putih|hijau|ungu|merah|hitam|emas', cm.group(1), re.I):
            colour = re.sub(r'\s*/\s*', ' atau ', cm.group(1).strip()).title().replace(' Atau ', ' atau ')
            line = line[:cm.start()].strip()
        if line:
            labels.append(line)
    return head, labels, colour


def parse_date(head, year):
    m = DATE_RE.match(head)
    if not m:
        raise ValueError(f'cannot read date {head!r}')
    day_name, day, month, y = m.groups()
    month_l = month.lower()
    if month_l not in MONTHS:  # "Msret"
        month_l = next(x for x in MONTHS if x[0] == month_l[0] and x[-2:] == month_l[-2:])
        log.append(f'  date: month {month!r} read as {month_l.title()}')
    d = date(int(y), MONTHS.index(month_l) + 1, int(day))
    if d.year != year:
        raise ValueError(f'{head!r} is not in {year}')
    if DAYS[d.weekday()] != day_name.lower():
        raise ValueError(f'weekday mismatch: {head!r} is a {DAYS[d.weekday()]}')
    return d


def main(docx_path, year, readings_out, themes_out):
    year = int(year)
    fixes = YEAR_FIXES.get(year, {})
    used_fixes = set()
    with zipfile.ZipFile(docx_path) as z:
        body = ET.fromstring(z.read('word/document.xml')).find(W + 'body')

    themes, readings = [], []
    month_info = None  # [month, keterangan]
    for el in body:
        if el.tag == W + 'p':
            for line in para_text(el).split('\n'):
                line = line.strip()
                mm = MONTH_RE.match(line)
                if mm and mm.group(1).lower() in MONTHS and int(mm.group(2)) == year:
                    month_info = [MONTHS.index(mm.group(1).lower()) + 1, (mm.group(3) or '').strip()]
                elif line.lower().startswith('tema:') and month_info:
                    themes.append([year, month_info[0], line[5:].strip(), month_info[1]])
                    month_info = None
            continue
        if el.tag != W + 'tbl':
            continue
        for tr in el.findall(W + 'tr'):
            cells = [cell_lines(tc) for tc in tr.findall(W + 'tc')]
            if not cells or (cells[0] and cells[0][0].startswith('HARI, TANGGAL')):
                continue
            cells += [[]] * (6 - len(cells))
            refs = dict(zip(('bacaan_1', 'tanggapan', 'bacaan_2', 'injil'),
                            (clean_ref(c) for c in cells[1:5])))
            tema = re.sub(r'^Tema:\s*', '', ' '.join(cells[5])).strip()
            tema = '' if tema in EMPTY_THEMES else tema.strip('"').strip()

            head, labels, colour = split_first_cell(cells[0])
            if head is None:
                # A second set of readings for the date above (Natal 25 Des)
                prev = readings[-1]
                label = f"{prev['keterangan'] or 'Ibadah'} (bacaan alternatif)"
                readings.append({**prev, 'keterangan': label, 'tema': tema, **refs})
                log.append(f"  row without a date -> second entry on {prev['tanggal']}: {label!r}")
                continue
            d = parse_date(head, year)
            if d.weekday() != 6:
                # Weekdays: drop the week name ("Minggu II setelah Natal"), keep occasions ("Epifani")
                labels = [x for x in labels if not WEEK_RE.match(x)]
                if not labels:
                    colour = ''
            elif colour == '' and labels:
                log.append(f'  {d}: Sunday without a colour: {labels}')
            row = {'tanggal': d, 'keterangan': ' · '.join(labels), 'warna': colour, **refs, 'tema': tema}

            for (iso, col), (wrong, right, why) in fixes.items():
                if iso != d.isoformat():
                    continue
                if col == 'label':
                    new = row['keterangan'].replace(wrong, right)
                    if new != row['keterangan']:
                        row['keterangan'] = new
                        used_fixes.add((iso, col))
                        log.append(f'  fix {iso} label: {wrong!r} -> {right!r} ({why})')
                elif row[col] == wrong or (wrong and wrong in row[col].split(' atau ')):
                    row[col] = ' atau '.join(right if x == wrong else x for x in row[col].split(' atau ')) if wrong else right
                    used_fixes.add((iso, col))
                    log.append(f'  fix {iso} {col}: {wrong!r} -> {right!r} ({why})')
            if d.month == 12 and d.day == 25 and not row['warna']:
                row['warna'] = 'Putih'
                log.append(f'  {d}: Natal has no colour in the list; set to Putih')
            readings.append(row)

    for key in set(fixes) - used_fixes:
        log.append(f'  WARNING: fix {key} did not match anything')

    order = defaultdict(int)
    with open(readings_out, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        cols = ['keterangan', 'warna', 'bacaan_1', 'tanggapan', 'bacaan_2', 'injil', 'tema']
        w.writerow(['tanggal', 'urutan', *cols])
        for r in readings:
            d = r['tanggal']
            w.writerow([d.isoformat(), order[d], *(r[c] for c in cols)])
            order[d] += 1
    with open(themes_out, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['tahun', 'bulan', 'tema', 'keterangan'])
        w.writerows(themes)

    dates = sorted(order)
    expected = (date(year, 12, 31) - date(year, 1, 1)).days + 1
    missing = [date.fromordinal(n) for n in range(date(year, 1, 1).toordinal(), date(year, 12, 31).toordinal() + 1)
               if date.fromordinal(n) not in order]
    print(f'{len(readings)} readings over {len(dates)} of {expected} days '
          f'({dates[0]} .. {dates[-1]}), {len(themes)} monthly themes')
    print('Missing days:', ', '.join(map(str, missing)) or 'none')
    print('Corrections applied:')
    print('\n'.join(log) or '  none')


if __name__ == '__main__':
    main(*sys.argv[1:5])
