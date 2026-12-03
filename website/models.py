from django.db import models
from django.utils.text import slugify
from PIL import Image as PilImage
import os
import re
from urllib.parse import quote

def shrink_image(field, max_width=1200):
    """Resize an uploaded image in place so it is at most `max_width` px wide."""
    if not field:
        return
    img = PilImage.open(field.path)
    if img.width > max_width:
        ratio = max_width / img.width
        img = img.resize((max_width, int(img.height * ratio)), PilImage.LANCZOS)
        if img.mode not in ('RGB', 'L') and field.path.lower().endswith(('.jpg', '.jpeg')):
            img = img.convert('RGB')
        img.save(field.path, optimize=True, quality=85)


class HeroSlide(models.Model):
    headline = models.CharField(max_length=200)
    subheadline = models.CharField(max_length=300)
    cta_primary_text = models.CharField(max_length=100)
    cta_primary_url = models.CharField(max_length=200)
    cta_secondary_text = models.CharField(max_length=100, blank=True)
    cta_secondary_url = models.CharField(max_length=200, blank=True)
    background_image = models.ImageField(upload_to='hero/', blank=True)
    is_active = models.BooleanField(default=False)

    def __str__(self):
        return self.headline


class SermonSeries(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    thumbnail = models.ImageField(upload_to='series/', blank=True)

    class Meta:
        verbose_name_plural = 'Sermon Series'

    def __str__(self):
        return self.name


class Topic(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Sermon(models.Model):
    title = models.CharField(max_length=200)
    series = models.ForeignKey(
        SermonSeries, null=True, blank=True, on_delete=models.SET_NULL
    )
    pastor = models.CharField(max_length=100)
    date = models.DateField()
    description = models.TextField()
    youtube_url = models.URLField(blank=True)
    thumbnail = models.ImageField(upload_to='sermons/', blank=True)
    is_featured = models.BooleanField(default=False)
    topic = models.ForeignKey(
        Topic, null=True, blank=True, on_delete=models.SET_NULL, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    slug = models.SlugField(max_length=220, unique=True, blank=True)

    class Meta:
        ordering = ['-date']

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(f"{self.title}-{self.date}")
            slug = base
            counter = 1
            while Sermon.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class Ministry(models.Model):
    name = models.CharField(max_length=100)
    description = models.TextField()
    image = models.ImageField(upload_to='ministry/', blank=True)
    youtube_url = models.URLField(
        'Link YouTube', blank=True,
        help_text='Opsional. Tempel link video YouTube (mis. https://www.youtube.com/watch?v=...). Video akan tampil di halaman.',
    )
    order = models.PositiveIntegerField(default=0)
    show_on_home = models.BooleanField(
        'Tampilkan di Beranda', default=False,
        help_text='Beranda menampilkan maksimal 6 komisi yang dicentang.',
    )

    class Meta:
        ordering = ['order', 'id']
        verbose_name_plural = 'Ministries'

    def __str__(self):
        return self.name


class ServiceTime(models.Model):
    campus_name = models.CharField(max_length=100)
    address = models.TextField()
    times = models.TextField()
    is_online = models.BooleanField(default=False)
    link_label = models.CharField(max_length=100)
    link_url = models.CharField(max_length=200)
    youtube_live_url = models.URLField(blank=True)
    is_live_now = models.BooleanField(default=False)

    def __str__(self):
        return self.campus_name


class Event(models.Model):
    title = models.CharField(max_length=200)
    date = models.DateField()
    time = models.TimeField()
    location = models.CharField(max_length=200)
    description = models.TextField()
    image = models.ImageField(upload_to='events/', blank=True)
    registration_url = models.URLField(blank=True)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        ordering = ['date']

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        shrink_image(self.image)


class KalenderKegiatan(models.Model):
    """One date on the church's yearly activity calendar (Kalender Kegiatan).

    Replaces Event on the public site. Most entries are just a date, a title and a
    few notes; special events can also carry a time, place, poster and sign-up link.
    """
    KATEGORI_CHOICES = [
        ('minggu', 'Ibadah Minggu'),
        ('hari_raya', 'Hari Raya & Ibadah Khusus'),
        ('persidangan', 'Persidangan Majelis'),
        ('lainnya', 'Kegiatan Lain'),
    ]
    WARNA_CHOICES = [
        ('putih', 'Putih'),
        ('hijau', 'Hijau'),
        ('ungu_tua', 'Ungu Tua'),
        ('ungu_muda', 'Ungu Muda'),
        ('merah', 'Merah'),
        ('merah_muda', 'Merah Muda'),
        ('hitam', 'Hitam'),
        ('hitam_ungu', 'Hitam / Ungu Tua'),
    ]

    tanggal = models.DateField(db_index=True)
    judul = models.CharField(
        'Kegiatan', max_length=200,
        help_text='Mis. "Minggu II setelah Epifani" atau "Persidangan Majelis Gereja".',
    )
    keterangan = models.TextField(
        blank=True,
        help_text='Satu baris = satu poin. Mis. "Pelayanan Sakramen Perjamuan di Induk & Pepanthan (I)".',
    )
    kategori = models.CharField(max_length=20, choices=KATEGORI_CHOICES, default='lainnya', db_index=True)
    warna_liturgi = models.CharField(max_length=20, choices=WARNA_CHOICES, blank=True)
    ada_sakramen = models.BooleanField(
        'Ada Sakramen Perjamuan', default=False,
        help_text='Centang bila pada tanggal ini ada Pelayanan Sakramen Perjamuan.',
    )
    waktu = models.TimeField(null=True, blank=True, help_text='Opsional, untuk kegiatan khusus.')
    tempat = models.CharField(max_length=200, blank=True, help_text='Opsional, untuk kegiatan khusus.')
    gambar = models.ImageField(
        'Poster / gambar', upload_to='kalender/', blank=True,
        help_text='Opsional. Otomatis diperkecil ke lebar 1200px.',
    )
    deskripsi = models.TextField(blank=True, help_text='Opsional. Penjelasan lengkap kegiatan khusus.')
    tautan_pendaftaran = models.URLField('Link pendaftaran', blank=True)
    is_published = models.BooleanField('Tampilkan di website', default=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        ordering = ['tanggal', 'waktu', 'id']
        verbose_name = 'Kalender Kegiatan'
        verbose_name_plural = 'Kalender Kegiatan'

    def __str__(self):
        return f'{self.tanggal:%d-%m-%Y} {self.judul}'

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        shrink_image(self.gambar)

    def get_absolute_url(self):
        from django.urls import reverse
        return f"{reverse('website:kalender')}?minggu={self.tanggal.isoformat()}"

    # Indonesian names (the site's LANGUAGE_CODE is en-us, so |date would print English)
    @property
    def hari(self):
        from .kalender import HARI
        return HARI[self.tanggal.weekday()]

    @property
    def bulan_pendek(self):
        from .kalender import BULAN
        return BULAN[self.tanggal.month - 1][:3]

    @property
    def tanggal_lengkap(self):
        from .kalender import tanggal_label
        return f'{self.hari}, {tanggal_label(self.tanggal)}'

    @property
    def poin(self):
        """Keterangan as a list of bullet points, one per non-empty line."""
        return [line.strip() for line in self.keterangan.splitlines() if line.strip()]

    @property
    def is_khusus(self):
        """A special event: it has details beyond date, title and notes."""
        return bool(self.waktu or self.tempat or self.gambar or self.deskripsi or self.tautan_pendaftaran)


class AboutPage(models.Model):
    mission_statement = models.TextField()

    def __str__(self):
        return 'About Page'


class AboutValue(models.Model):
    """One part of the Sejarah (history) article on the About page."""
    page = models.ForeignKey(AboutPage, on_delete=models.CASCADE, related_name='values')
    title = models.CharField('Judul bagian', max_length=100)
    body = models.TextField('Isi')
    image = models.ImageField(
        'Foto (opsional)', upload_to='about/sejarah/', blank=True,
        help_text='Mis. foto gedung gereja lama atau jemaat mula-mula. Otomatis diperkecil ke lebar 1200px.',
    )
    image_caption = models.CharField(
        'Keterangan foto', max_length=200, blank=True,
        help_text='Mis. "Gedung gereja tahun 1950-an".',
    )
    order = models.PositiveIntegerField('Urutan', default=0)

    class Meta:
        ordering = ['order']
        verbose_name = 'Bagian Sejarah'
        verbose_name_plural = 'Sejarah Gereja'

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        shrink_image(self.image)
    

class Pendeta(models.Model):
    page = models.ForeignKey(AboutPage, on_delete=models.CASCADE, related_name='pendeta')
    nama = models.CharField(max_length=100)
    jabatan = models.CharField(max_length=100, default='Gembala Jemaat')
    bio = models.TextField(blank=True)
    foto = models.ImageField(upload_to='about/', blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return self.nama


class WartaJemaat(models.Model):
    CATEGORY_CHOICES = [
        ('warta', 'Warta Mingguan'),
        ('berita', 'Berita'),
        ('liturgi', 'Liturgi'),
        ('bahan', 'Bahan'),
    ]

    title = models.CharField(max_length=200)
    date = models.DateField()
    content = models.TextField(blank=True)
    image = models.ImageField(upload_to='warta/', blank=True)
    pdf_file = models.FileField(upload_to='warta_pdf/', blank=True)
    youtube_url = models.URLField(
        'Link YouTube', blank=True,
        help_text='Opsional. Tempel link video YouTube (mis. https://www.youtube.com/watch?v=...). Video akan tampil di halaman.',
    )
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='warta', db_index=True)
    kegiatan = models.ForeignKey(
        KalenderKegiatan, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='laporan', verbose_name='Kegiatan terkait',
        help_text='Untuk Berita: kegiatan yang diliput. Muncul sebagai "Baca laporan" di Kalender Kegiatan.',
    )
    album = models.ForeignKey(
        'Album', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='news_posts', verbose_name='Album foto',
        help_text='Untuk Berita: album Galeri berisi foto kegiatan.',
    )
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    slug = models.SlugField(max_length=220, unique=True, blank=True)

    class Meta:
        ordering = ['-date']
        verbose_name_plural = 'Warta Jemaat'

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(f"{self.title}-{self.date}")
            slug = base
            counter = 1
            while WartaJemaat.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.get_category_display()} — {self.title}'


class Album(models.Model):
    title = models.CharField(max_length=200)
    date = models.DateField()
    cover_image = models.ImageField(upload_to='gallery/')
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    slug = models.SlugField(max_length=220, unique=True, blank=True)

    class Meta:
        ordering = ['-date']

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(f"{self.title}-{self.date}")
            slug = base
            counter = 1
            while Album.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class Photo(models.Model):
    album = models.ForeignKey(Album, on_delete=models.CASCADE, related_name='photos')
    image = models.ImageField(upload_to='gallery/')
    caption = models.CharField(max_length=200, blank=True)

    def __str__(self):
        return self.caption or str(self.album)

class ContactMessage(models.Model):
    TYPE_CHOICES = [
        ('contact', 'Kontak Umum'),
        ('prayer', 'Permintaan Doa'),
    ]
    name = models.CharField(max_length=100)
    email = models.EmailField()
    message_type = models.CharField(max_length=10, choices=TYPE_CHOICES, default='contact')
    message = models.TextField()
    submitted_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ['-submitted_at']

    def __str__(self):
        return f'{self.name} — {self.get_message_type_display()}'


SABDA_PASSAGE_URL = 'https://alkitab.sabda.org/passage.php?passage='
# Books with a single chapter, written without a chapter number ("3 Yohanes 9-12")
SINGLE_CHAPTER_BOOKS = ('Obaja', 'Filemon', '2 Yohanes', '3 Yohanes', 'Yudas')


def sabda_url(ref):
    """Link to a passage on alkitab.sabda.org, e.g. 'Yohanes 1: (1-9), 10-18'."""
    ref = ref.replace('Kisah Pr. Rasul', 'Kisah Para Rasul')
    ref = re.sub(r'\s*\(', ',', ref).replace(')', '')
    ref = re.sub(r':,', ':', ref)
    ref = re.sub(r',+', ',', ref)
    ref = re.sub(r'\s*([,;:])\s*', r'\1', ref)
    ref = re.sub(r',(\d+:)', r';\1', ref)  # "3:16-22, 4:18-20": new chapter after the comma
    ref = re.sub(r'(\d)[ab]\b', r'\1', ref)
    for book in SINGLE_CHAPTER_BOOKS:
        if ref.startswith(book + ' ') and ':' not in ref:
            ref = ref.replace(book + ' ', book + ' 1:', 1)
    return SABDA_PASSAGE_URL + quote(ref.strip(), safe=':,;-')


class BacaanHarian(models.Model):
    """One entry of the Sinode GKJ daily Bible reading list (Daftar Bacaan Harian)."""
    tanggal = models.DateField(db_index=True)
    urutan = models.PositiveSmallIntegerField(
        default=0, help_text='Urutan bila ada lebih dari satu ibadah pada tanggal yang sama.',
    )
    keterangan = models.CharField(
        max_length=200, blank=True, help_text='Mis. "Minggu Adven I" atau "Paskah Sore".',
    )
    warna = models.CharField('Warna liturgi', max_length=50, blank=True)
    bacaan_1 = models.CharField('Bacaan I', max_length=200, blank=True)
    tanggapan = models.CharField(max_length=200, blank=True)
    bacaan_2 = models.CharField('Bacaan II', max_length=200, blank=True)
    injil = models.CharField('Bacaan Injil', max_length=200, blank=True)
    tema = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ['tanggal', 'urutan']
        verbose_name = 'Bacaan Harian'
        verbose_name_plural = 'Bacaan Harian'

    def __str__(self):
        return f'{self.tanggal} {self.keterangan}'.strip()

    def readings(self):
        """[(label, [(ref, url), ...]), ...]; "A atau B" becomes two choices.

        The psalm (tanggapan) is stored but not shown on the site.
        """
        fields = [
            ('Bacaan I', self.bacaan_1),
            ('Bacaan II', self.bacaan_2),
            ('Injil', self.injil),
        ]
        return [
            (label, [(ref, sabda_url(ref)) for ref in text.split(' atau ')])
            for label, text in fields if text
        ]


class TemaBulan(models.Model):
    tahun = models.PositiveSmallIntegerField()
    bulan = models.PositiveSmallIntegerField()
    tema = models.CharField(max_length=300)
    keterangan = models.CharField(max_length=200, blank=True, help_text='Mis. "Bulan Keluarga".')

    class Meta:
        ordering = ['tahun', 'bulan']
        unique_together = [('tahun', 'bulan')]
        verbose_name = 'Tema Bulan'
        verbose_name_plural = 'Tema Bulan'

    def __str__(self):
        return f'{self.bulan}/{self.tahun}: {self.tema}'
