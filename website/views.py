import re
from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render, get_object_or_404
from django.templatetags.static import static
from django.utils.safestring import mark_safe
import json
from django.db.models import Prefetch, Q
from .models import HeroSlide, Sermon, Topic, Ministry, ServiceTime, AboutPage, SermonSeries, WartaJemaat, Album, BacaanHarian, TemaBulan, KalenderKegiatan
from . import kalender as kal
from urllib.parse import urlencode
from django.core.paginator import Paginator
from django.urls import reverse
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from django.utils import timezone
from members.models import Member


def home(request):
    hero = HeroSlide.objects.filter(is_active=True).first()
    featured_sermons = Sermon.objects.filter(is_featured=True)[:3]
    all_ministries = Ministry.objects.all()
    # Staff pick up to 6 for the home page; fall back to the first 6 by order
    ministries = all_ministries.filter(show_on_home=True)[:6] or all_ministries[:6]
    service_times = ServiceTime.objects.all()
    today = date.today()
    jkt_today = _jakarta_today()
    week_start = kal.sunday_of(jkt_today)
    kalender_minggu_ini = [
        {'entry': e, 'hari': kal.HARI[e.tanggal.weekday()][:3], 'color': kal.WARNA_CSS.get(e.warna_liturgi, '')}
        for e in KalenderKegiatan.objects.filter(
            is_published=True, tanggal__range=(week_start, week_start + timedelta(days=6)))[:4]
    ]
    advent = _advent_band(jkt_today)
    if request.GET.get('natal') == '1' and not advent:
        advent = _advent_band(date(jkt_today.year, 12, 8))  # preview outside the season
    elif request.GET.get('natal') == '0':
        advent = None
    # Special activities with a poster still get cards on the home page
    upcoming_events = KalenderKegiatan.objects.filter(
        is_published=True, tanggal__gte=jkt_today).exclude(gambar='')[:3]
    published = WartaJemaat.objects.filter(is_published=True)
    latest_news = published.filter(category='berita')[:3]
    # Newest weekly warta and liturgy, shown as a compact link row
    weekly_docs = [
        doc for doc in (
            published.filter(category='warta').first(),
            published.filter(category='liturgi').first(),
        ) if doc
    ]

    week_dates = [today + timedelta(days=i) for i in range(7)]
    birthdays = []
    for d in week_dates:
        for m in Member.objects.filter(
            tanggal_lahir__month=d.month,
            tanggal_lahir__day=d.day,
        ).exclude(kewargaan='Meninggal'):
            birthdays.append({'member': m, 'date': d, 'is_today': d == today})
    return render(request, 'website/home.html', {
        'hero': hero,
        'featured_sermons': featured_sermons,
        'ministries': ministries,
        'ministry_total': all_ministries.count(),
        'service_times': service_times,
        'upcoming_events': upcoming_events,
        'kalender_minggu_ini': kalender_minggu_ini,
        'advent': advent,
        'latest_news': latest_news,
        'weekly_docs': weekly_docs,
        'birthdays': birthdays,
        'bacaan_today': BacaanHarian.objects.filter(tanggal=_jakarta_today()),
        'church_json_ld': _church_json_ld(service_times),
    })


LILIN_KE = ['', 'pertama', 'kedua', 'ketiga', 'keempat']


def _advent_band(today):
    """Home-page Advent wreath: one more candle each Advent Sunday, all of them
    (and the Christ candle) from Christmas to Epifani. None outside that season."""
    from .context_processors import natal_greeting
    if not natal_greeting(today):
        return None
    year = today.year if today.month == 12 else today.year - 1
    sundays = kal.advent_sundays(year)
    christmas = date(year, 12, 25)
    is_natal = today >= christmas
    lit = 4 if is_natal else sum(1 for s in sundays if s <= today)
    featured = christmas if is_natal else max([s for s in sundays if s <= today] or sundays[:1])
    entry = BacaanHarian.objects.filter(tanggal=featured).order_by('urutan').first()
    tema_bulan = TemaBulan.objects.filter(tahun=featured.year, bulan=featured.month).first()
    days_left = (christmas - today).days
    weeks = [
        {'label': f'Adven {"I II III IV".split()[i]}', 'date': f'{s.day} {BULAN[s.month - 1][:3]}',
         'rose': i == 2, 'current': not is_natal and s == featured}
        for i, s in enumerate(sundays)
    ]
    return {
        'is_natal': is_natal,
        'lit': lit,
        'label': ('Natal · semua lilin menyala' if is_natal
                  else f'Masa Adven · lilin {LILIN_KE[lit]} menyala' if lit else 'Masa Adven'),
        'heading': 'Kristus Lahir bagi Kita' if is_natal else (
            entry.keterangan if entry and entry.keterangan else weeks[0]['label'].replace('Adven', 'Minggu Adven')),
        'date_line': (f'{HARI[featured.weekday()]}, ' if is_natal else '')
                     + f'{featured.day} {BULAN[featured.month - 1]} {featured.year}',
        'tema': entry.tema if entry else '',
        'readings': entry.readings() if entry else [],
        'weeks': weeks,
        'natal_date': f'25 {BULAN[11][:3]}',
        'countdown': f'{days_left} hari lagi' if days_left > 0 else 'hari ini' if days_left == 0 else '',
        'tema_bulan': tema_bulan,
        'bulan_nama': BULAN[featured.month - 1],
        'bacaan_url': f"{reverse('website:bacaan')}?minggu={featured.isoformat()}",
    }


def _church_json_ld(service_times):
    """schema.org "Church" data so search engines can show name, address and links."""
    data = {
        '@context': 'https://schema.org',
        '@type': 'Church',
        'name': 'GKJ Salatiga',
        'alternateName': 'Gereja Kristen Jawa Salatiga',
        'url': settings.SITE_URL + '/',
        'logo': settings.SITE_URL + static('images/logo.png'),
        'sameAs': [
            'https://www.instagram.com/gkjsalatiga/',
            'https://www.youtube.com/@MultimediaGKJSalatiga',
        ],
    }
    main = next((st for st in service_times if not st.is_online), None)
    if main:
        data['address'] = {
            '@type': 'PostalAddress',
            'streetAddress': main.address,
            'addressLocality': 'Salatiga',
            'addressRegion': 'Jawa Tengah',
            'addressCountry': 'ID',
        }
        data['description'] = ' '.join(main.times.split())
    # Escape "<" so content can never close the <script> tag
    return mark_safe(json.dumps(data, ensure_ascii=False).replace('<', '\\u003c'))


def sermon_list(request):
    try:
        topic_id = int(request.GET.get('topic', ''))
    except (ValueError, TypeError):
        topic_id = None
    query = request.GET.get('q', '')
    sermons = Sermon.objects.all()
    if topic_id:
        sermons = sermons.filter(topic_id=topic_id)
    if query:
        sermons = sermons.filter(
            Q(title__icontains=query) | Q(pastor__icontains=query) | Q(description__icontains=query)
        )
    paginator = Paginator(sermons, 12)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'website/sermons.html', {
        'page': page,
        'topic': topic_id,
        'query': query,
        'topics': Topic.objects.all(),
    })


def sermon_detail(request, slug):
    sermon = get_object_or_404(Sermon, slug=slug)
    video_id = _extract_youtube_id(sermon.youtube_url)
    related = Sermon.objects.exclude(pk=sermon.pk)
    if sermon.series:
        related = related.filter(series=sermon.series)
    elif sermon.topic:
        related = related.filter(topic=sermon.topic)
    related = related[:3]
    return render(request, 'website/sermon_detail.html', {
        'sermon': sermon,
        'video_id': video_id,
        'related': related,
    })


def _published_kegiatan():
    reports = Prefetch(
        'laporan',
        queryset=WartaJemaat.objects.filter(is_published=True, category='berita'),
        to_attr='published_reports',
    )
    return KalenderKegiatan.objects.filter(is_published=True).prefetch_related(reports)


def _matches(entry, f):
    if f == 'semua':
        return True
    if f == 'minggu':
        return entry.tanggal.weekday() == 6 and entry.kategori in ('minggu', 'hari_raya')
    if f == 'sakramen':
        return entry.ada_sakramen
    return entry.kategori == f


def kalender(request):
    """Kalender Kegiatan: a year ribbon, a month calendar and one week (Sunday–Saturday)."""
    today = _jakarta_today()
    f = request.GET.get('f', 'semua')
    if f not in dict(kal.FILTERS):
        f = 'semua'
    tampilan = request.GET.get('tampilan', 'minggu')
    if tampilan not in ('minggu', 'bulan', 'tahun'):
        tampilan = 'minggu'
    try:
        chosen = date.fromisoformat(request.GET.get('minggu', ''))
    except ValueError:
        chosen = None
    try:
        y, m = (int(x) for x in request.GET.get('bulan', '').split('-'))
        date(y, m, 1)
    except ValueError:
        base = chosen or today
        y, m = base.year, base.month
    if chosen:
        week = kal.sunday_of(chosen)
    else:
        weeks_here = kal.month_weeks(y, m)
        this_week = kal.sunday_of(today)
        week = this_week if this_week in weeks_here else next(
            (s for s in weeks_here if s.month == m), weeks_here[0])

    def link(**kw):
        """Query string for this page, keeping the current view and filter; defaults are left out."""
        params = {'tampilan': tampilan, 'f': f, **kw}
        if params['tampilan'] == 'minggu':
            del params['tampilan']
        if params['f'] == 'semua':
            del params['f']
        return '?' + urlencode({k: v for k, v in params.items() if v})

    def bulan_of(s):
        """Month a week opens in. A week that straddles New Year stays in the year being viewed."""
        if s + timedelta(days=6) >= date(y, 1, 1) and s <= date(y, 12, 31):
            s = min(max(s, date(y, 1, 1)), date(y, 12, 31))
        return f'{s.year}-{s.month:02d}'

    def week_link(s):
        return link(tampilan='minggu', minggu=s.isoformat(), bulan=bulan_of(s))

    year_weeks = kal.year_weeks(y)
    start = min(year_weeks[0], week)
    end = max(year_weeks[-1], week) + timedelta(days=6)
    by_date = {}
    for e in _published_kegiatan().filter(tanggal__range=(start, end)):
        e.bar = kal.WARNA_CSS.get(e.warna_liturgi) or kal.KATEGORI_CSS[e.kategori]
        by_date.setdefault(e.tanggal, []).append(e)

    def week_entries(s, only_month=None):
        out = []
        for i in range(7):
            d = s + timedelta(days=i)
            if only_month and (d.year, d.month) != only_month:
                continue
            out += [e for e in by_date.get(d, []) if _matches(e, f)]
        return out

    def sunday_entry(s):
        return next((e for e in by_date.get(s, []) if e.kategori in ('minggu', 'hari_raya')), None)

    ribbon = []
    this_sunday = kal.sunday_of(today)
    for s in year_weeks:
        sun = sunday_entry(s)
        warna = sun.warna_liturgi if sun else ''
        ribbon.append({
            'href': week_link(s),
            'color': kal.WARNA_CSS.get(warna, 'transparent'),
            'outline': warna in ('', 'putih'),
            'sakramen': any(e.ada_sakramen for i in range(7) for e in by_date.get(s + timedelta(days=i), [])),
            'current': tampilan == 'minggu' and s == week,
            'today': s == this_sunday,
            'title': f'{kal.week_label(s)}' + (f': {sun.judul}' if sun else ''),
        })
    ribbon_months = [
        {'name': kal.BULAN[i][:3], 'col': next(n for n, s in enumerate(year_weeks)
                                               if s + timedelta(days=6) >= date(y, i + 1, 1)) + 1}
        for i in range(12)
    ]

    weeks_in_month = kal.month_weeks(y, m)
    mini = []
    for s in weeks_in_month:
        days = []
        for i in range(7):
            d = s + timedelta(days=i)
            hits = [e for e in by_date.get(d, []) if _matches(e, f)]
            days.append({'day': d.day, 'out': d.month != m, 'dot': hits[0].bar if hits else '', 'today': d == today})
        mini.append({'href': week_link(s), 'days': days, 'current': tampilan != 'tahun' and s == week})
    chips = []
    for s in weeks_in_month:
        sun = sunday_entry(s)
        chips.append({
            'href': week_link(s), 'current': tampilan == 'minggu' and s == week,
            'date': f'{s.day} {kal.BULAN[s.month - 1][:3]}',
            'label': kal.short_label(sun.judul) if sun else '',
            'color': kal.WARNA_CSS.get(sun.warna_liturgi, '') if sun else '',
        })

    prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
    next_m = (y + 1, 1) if m == 12 else (y, m + 1)
    week_index = (week - this_sunday).days // 7
    context = {
        'tampilan': tampilan, 'f': f, 'year': y, 'month_name': kal.BULAN[m - 1],
        'filters': [{'key': k, 'label': t, 'href': link(f=k, minggu=chosen and week.isoformat(), bulan=f'{y}-{m:02d}'),
                     'current': k == f} for k, t in kal.FILTERS],
        'views': [{'key': k, 'label': t, 'current': k == tampilan,
                   'href': link(tampilan=k, minggu=week.isoformat() if k == 'minggu' else '', bulan=f'{y}-{m:02d}')}
                  for k, t in (('minggu', 'Per minggu'), ('bulan', 'Sebulan'), ('tahun', 'Setahun'))],
        'ribbon': ribbon, 'ribbon_cols': len(year_weeks), 'ribbon_months': ribbon_months,
        'legend': [(label, kal.WARNA_CSS[key]) for key, label in KalenderKegiatan.WARNA_CHOICES if key != 'hitam_ungu'],
        'mini': mini, 'chips': chips,
        'month_chips': [{'name': kal.BULAN[i][:3], 'current': i + 1 == m,
                         'href': link(bulan=f'{y}-{i + 1:02d}')} for i in range(12)],
        'prev_month': link(bulan=f'{prev_m[0]}-{prev_m[1]:02d}'),
        'next_month': link(bulan=f'{next_m[0]}-{next_m[1]:02d}'),
        'today_href': link(),
        'is_this_week': week == this_sunday,
        'years': [d.year for d in KalenderKegiatan.objects.filter(is_published=True).dates('tanggal', 'year')],
    }
    context['year_links'] = [{'year': yr, 'current': yr == y, 'href': link(bulan=f'{yr}-01')}
                             for yr in context['years']]

    if tampilan == 'minggu':
        sun_entries = by_date.get(week, [])
        context.update({
            'week_title': kal.week_label(week),
            'week_tema': kal.tema_minggu(sun_entries, week),
            'week_note': 'Minggu ini' if week_index == 0 else 'Minggu depan' if week_index == 1 else 'Minggu lalu' if week_index == -1 else '',
            'entries': week_entries(week),
            'prev_week': week_link(week - timedelta(days=7)),
            'next_week': week_link(week + timedelta(days=7)),
        })
    elif tampilan == 'bulan':
        context['groups'] = [
            {'title': kal.week_label(s), 'href': week_link(s),
             'label': kal.short_label(sunday_entry(s).judul) if sunday_entry(s) else '',
             'entries': week_entries(s, only_month=(y, m))}
            for s in weeks_in_month
        ]
    else:
        context['groups'] = [
            {'title': kal.BULAN[i], 'href': link(tampilan='bulan', bulan=f'{y}-{i + 1:02d}'),
             'entries': [e for d in sorted(by_date) if d.year == y and d.month == i + 1
                         for e in by_date[d] if _matches(e, f)]}
            for i in range(12)
        ]
        context['groups'] = [g for g in context['groups'] if g['entries']]
    context['has_any'] = any(by_date.get(d) for d in by_date if d.year == y)
    context['later_year'] = next((yr for yr in context['years'] if yr > y), None) if not context['has_any'] else None
    if context['later_year']:
        context['later_year_href'] = link(bulan=f"{context['later_year']}-01")
    return render(request, 'website/kalender.html', context)


def ministry_list(request):
    return render(request, 'website/ministries.html', {'ministries': Ministry.objects.all()})


def ministry_detail(request, pk):
    ministry = get_object_or_404(Ministry, pk=pk)
    return render(request, 'website/ministry_detail.html', {
        'ministry': ministry,
        'video_id': _extract_youtube_id(ministry.youtube_url),
    })


def about(request):
    about_page = AboutPage.objects.first()
    return render(request, 'website/about.html', {'about': about_page})


def visit(request):
    service_times = ServiceTime.objects.all()
    return render(request, 'website/visit.html', {'service_times': service_times})



_YOUTUBE_ID_RE = re.compile(
    r'(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/|v/)|youtu\.be/)'
    r'([A-Za-z0-9_-]+)'
)


def _extract_youtube_id(url):
    """Return the video ID from any common YouTube URL, or ''."""
    match = _YOUTUBE_ID_RE.search(url or '')
    return match.group(1) if match else ''



def series_list(request):
    series = SermonSeries.objects.all()
    return render(request, 'website/series_list.html', {'series': series})


def series_detail(request, pk):
    series = get_object_or_404(SermonSeries, pk=pk)
    sermons = Sermon.objects.filter(series=series)
    return render(request, 'website/series_detail.html', {
        'series': series,
        'sermons': sermons,
    })


def warta_list(request):
    query = request.GET.get('q', '')
    category = request.GET.get('category', '')
    warta_qs = WartaJemaat.objects.filter(is_published=True)
    if query:
        warta_qs = warta_qs.filter(title__icontains=query)
    if category:
        warta_qs = warta_qs.filter(category=category)
    paginator = Paginator(warta_qs, 9)
    page = paginator.get_page(request.GET.get('page'))
    return render(request, 'website/warta.html', {
        'page': page,
        'query': query,
        'category': category,
        'categories': WartaJemaat.CATEGORY_CHOICES,
    })


def warta_detail(request, slug):
    warta = get_object_or_404(WartaJemaat, slug=slug)
    return render(request, 'website/warta_detail.html', {
        'warta': warta,
        'video_id': _extract_youtube_id(warta.youtube_url),
    })

def gallery(request):
    albums = Album.objects.filter(is_published=True)
    return render(request, 'website/gallery.html', {'albums': albums})


def album_detail(request, slug):
    album = get_object_or_404(Album, slug=slug)
    photos = album.photos.all()
    return render(request, 'website/album_detail.html', {
        'album': album,
        'photos': photos,
    })

def giving(request):
    return render(request, 'website/giving.html')


def contact(request):
    # The message form is switched off; visitors reach the office via WhatsApp.
    return render(request, 'website/contact.html')


HARI = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
BULAN = ['Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli',
         'Agustus', 'September', 'Oktober', 'November', 'Desember']


def _jakarta_today():
    # The server clock is UTC; the daily reading should turn over at midnight WIB
    return timezone.localdate(timezone=ZoneInfo('Asia/Jakarta'))


def bacaan(request):
    today = _jakarta_today()
    try:
        chosen = date.fromisoformat(request.GET.get('minggu', ''))
    except ValueError:
        chosen = today
    monday = chosen - timedelta(days=chosen.weekday())
    sunday = monday + timedelta(days=6)

    by_date = {}
    for entry in BacaanHarian.objects.filter(tanggal__range=(monday, sunday)):
        by_date.setdefault(entry.tanggal, []).append(entry)
    days = []
    for i in range(7):
        d = monday + timedelta(days=i)
        days.append({
            'date': d,
            'hari': HARI[i],
            'tanggal': f'{d.day} {BULAN[d.month - 1]} {d.year}',
            'entries': by_date.get(d, []),
            'is_today': d == today,
        })

    months = {(monday.year, monday.month), (sunday.year, sunday.month)}
    themes = [
        {'bulan': BULAN[t.bulan - 1], 'tema': t.tema, 'keterangan': t.keterangan}
        for t in TemaBulan.objects.all()
        if (t.tahun, t.bulan) in months
    ]
    if monday.month == sunday.month:
        range_label = f'{monday.day}–{sunday.day} {BULAN[sunday.month - 1]} {sunday.year}'
    else:
        range_label = (f'{monday.day} {BULAN[monday.month - 1]} – '
                       f'{sunday.day} {BULAN[sunday.month - 1]} {sunday.year}')

    return render(request, 'website/bacaan.html', {
        'days': days,
        'has_entries': bool(by_date),
        'themes': themes,
        'range_label': range_label,
        'is_this_week': monday <= today <= sunday,
        'prev_week': monday - timedelta(days=7),
        'next_week': monday + timedelta(days=7),
    })


def robots_txt(request):
    # Staff areas stay out of search results
    lines = [
        'User-agent: *',
        'Disallow: /admin/',
        'Disallow: /konten/',
        'Disallow: /jemaat/',
        'Disallow: /members/',
        'Disallow: /summernote/',
        '',
        f'Sitemap: {settings.SITE_URL}/sitemap.xml',
    ]
    return HttpResponse('\n'.join(lines) + '\n', content_type='text/plain')
