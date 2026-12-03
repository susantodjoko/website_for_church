from datetime import date

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import models as db_models
from django.forms.widgets import ClearableFileInput
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import path, reverse
from django_summernote.admin import SummernoteModelAdmin
from church_site.admin_sites import content_admin
from . import kalender
from .models import HeroSlide, SermonSeries, Sermon, Topic, Ministry, ServiceTime, Event, AboutPage, AboutValue, Pendeta, WartaJemaat, Album, Photo, ContactMessage, BacaanHarian, TemaBulan, KalenderKegiatan


class FileInputNoAccept(ClearableFileInput):
    """ClearableFileInput without accept="image/*" to prevent Windows file dialog freeze."""
    def build_attrs(self, base_attrs, extra_attrs=None):
        attrs = super().build_attrs(base_attrs, extra_attrs)
        attrs.pop('accept', None)
        return attrs


class HeroSlideAdmin(admin.ModelAdmin):
    list_display = ['headline', 'is_active']

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if isinstance(db_field, db_models.ImageField):
            kwargs['widget'] = FileInputNoAccept
        return super().formfield_for_dbfield(db_field, request, **kwargs)


class TopicAdmin(admin.ModelAdmin):
    list_display = ['name']


class SermonSeriesAdmin(admin.ModelAdmin):
    list_display = ['name']


class SermonAdmin(SummernoteModelAdmin):
    list_display = ['title', 'series', 'pastor', 'date', 'is_featured']
    list_filter = ['series', 'topic']
    search_fields = ['title', 'pastor']
    summernote_fields = ['description']


class MinistryAdmin(SummernoteModelAdmin):
    summernote_fields = ['description']
    list_display = ['name', 'order', 'show_on_home']
    list_editable = ['order', 'show_on_home']
    ordering = ['order', 'id']


class ServiceTimeAdmin(admin.ModelAdmin):
    list_display = ['campus_name', 'is_online']


class EventAdmin(admin.ModelAdmin):
    """Old events, kept read-only for the record. New activities go in Kalender Kegiatan."""
    list_display = ['title', 'date', 'time', 'is_published']
    list_filter = ['is_published', 'date']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class AboutValueInline(admin.StackedInline):
    """Sejarah: long text, so stacked (full-width) rather than a table row."""
    model = AboutValue
    extra = 0
    fields = ['title', 'body', 'image', 'image_caption', 'order']


class PendetaInline(admin.StackedInline):
    model = Pendeta
    extra = 1
    fields = ['nama', 'jabatan', 'bio', 'foto', 'order']


class AboutPageAdmin(SummernoteModelAdmin):
    summernote_fields = ['mission_statement']
    inlines = [PendetaInline, AboutValueInline]

    def has_add_permission(self, request):
        return not AboutPage.objects.exists()


class WartaJemaatAdmin(SummernoteModelAdmin):
    list_display = ['title', 'category', 'date', 'kegiatan', 'is_published']
    list_filter = ['category', 'is_published']
    search_fields = ['title']
    autocomplete_fields = ['kegiatan']
    summernote_fields = ['content']


class ImporKalenderForm(forms.Form):
    file = forms.FileField(
        label='File Excel (.xlsx) atau CSV',
        help_text='Kolom: Tanggal, Kegiatan, Keterangan, Warna Liturgi (Kategori, Waktu, Tempat opsional).',
    )
    tahun = forms.IntegerField(
        label='Tahun kalender', min_value=2000, max_value=2100,
        help_text='Dipakai bila kolom Tanggal hanya berisi tanggal dan bulan, mis. "3 Januari".',
    )


class KalenderKegiatanAdmin(SummernoteModelAdmin):
    summernote_fields = ['deskripsi']
    list_display = ['tanggal', 'hari', 'judul', 'kategori', 'warna_liturgi', 'ada_sakramen', 'is_published']
    list_display_links = ['tanggal', 'judul']
    list_filter = ['kategori', 'warna_liturgi', 'ada_sakramen', 'is_published']
    date_hierarchy = 'tanggal'
    search_fields = ['judul', 'keterangan', 'tempat']
    list_per_page = 100
    change_list_template = 'admin/website/kalenderkegiatan/change_list.html'
    fieldsets = [
        (None, {'fields': ['tanggal', 'judul', 'keterangan', 'kategori', 'warna_liturgi',
                           'ada_sakramen', 'is_published']}),
        ('Detail kegiatan khusus (opsional)', {
            'classes': ['collapse'],
            'description': 'Isi hanya untuk kegiatan dengan jam, tempat, poster atau pendaftaran.',
            'fields': ['waktu', 'tempat', 'gambar', 'deskripsi', 'tautan_pendaftaran'],
        }),
    ]

    @admin.display(description='Hari', ordering='tanggal')
    def hari(self, obj):
        return kalender.HARI[obj.tanggal.weekday()]

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if isinstance(db_field, db_models.ImageField):
            kwargs['widget'] = FileInputNoAccept
        if db_field.name == 'keterangan':
            kwargs['widget'] = forms.Textarea(attrs={'rows': 4, 'cols': 80})
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def get_urls(self):
        info = self.opts.app_label, self.opts.model_name
        return [
            path('impor/', self.admin_site.admin_view(self.impor_view), name='%s_%s_impor' % info),
            path('template-excel/', self.admin_site.admin_view(self.template_view), name='%s_%s_template' % info),
        ] + super().get_urls()

    def template_view(self, request):
        response = HttpResponse(
            kalender.template_workbook(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = 'attachment; filename="template-kalender-kegiatan.xlsx"'
        return response

    def impor_view(self, request):
        """Upload an Excel/CSV calendar, preview every row with its problems, then save."""
        if not self.has_add_permission(request):
            raise PermissionDenied
        context = {
            **self.admin_site.each_context(request),
            'opts': self.opts,
            'title': 'Impor Kalender Kegiatan',
            'template_url': reverse(f'{self.admin_site.name}:website_kalenderkegiatan_template'),
        }

        if request.method == 'POST' and request.POST.get('step') == 'simpan':
            stored = request.session.pop('kalender_impor', None)
            if not stored:
                messages.error(request, 'Data impor sudah kedaluwarsa. Silakan unggah ulang.')
                return redirect(request.path)
            added, skipped = kalender.save_rows(kalender.from_session(stored), KalenderKegiatan)
            messages.success(request, f'{added} kegiatan ditambahkan'
                             + (f', {skipped} dilewati karena sudah ada.' if skipped else '.'))
            return redirect(f'{self.admin_site.name}:website_kalenderkegiatan_changelist')

        if request.method == 'POST':
            form = ImporKalenderForm(request.POST, request.FILES)
            if form.is_valid():
                try:
                    rows = kalender.read_table(form.cleaned_data['file'])
                    parsed = kalender.parse_rows(rows, form.cleaned_data['tahun'])
                except Exception as exc:  # unreadable file or missing columns
                    form.add_error('file', str(exc))
                else:
                    choices_kat = dict(KalenderKegiatan.KATEGORI_CHOICES)
                    choices_warna = dict(KalenderKegiatan.WARNA_CHOICES)
                    to_save = []
                    for p in parsed:
                        p.exists = False
                        if p.data and not p.errors:
                            p.exists = KalenderKegiatan.objects.filter(
                                tanggal=p.data['tanggal'], judul=p.data['judul']).exists()
                            p.kategori_label = choices_kat[p.data['kategori']]
                            p.warna_label = choices_warna.get(p.data['warna_liturgi'], '')
                            if not p.exists:
                                to_save.append(p)
                    request.session['kalender_impor'] = kalender.to_session(to_save)
                    return render(request, 'admin/website/kalenderkegiatan/impor.html', {
                        **context,
                        'parsed': parsed,
                        'n_ok': len(to_save),
                        'n_error': sum(1 for p in parsed if p.errors),
                        'n_exists': sum(1 for p in parsed if p.exists),
                        'n_warning': sum(1 for p in parsed if p.warnings and not p.errors),
                    })
        else:
            today = date.today()
            form = ImporKalenderForm(initial={'tahun': today.year + 1 if today.month >= 10 else today.year})
        return render(request, 'admin/website/kalenderkegiatan/impor.html', {**context, 'form': form})


class PhotoInline(admin.TabularInline):
    model = Photo
    extra = 3


class AlbumAdmin(admin.ModelAdmin):
    list_display = ['title', 'date', 'is_published']
    list_filter = ['is_published']
    inlines = [PhotoInline]


class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ['name', 'message_type', 'submitted_at', 'is_read']
    list_filter = ['message_type', 'is_read']
    readonly_fields = ['name', 'email', 'message_type', 'message', 'submitted_at']


class BacaanHarianAdmin(admin.ModelAdmin):
    list_display = ['tanggal', 'keterangan', 'bacaan_1', 'tanggapan', 'bacaan_2', 'injil']
    date_hierarchy = 'tanggal'
    search_fields = ['keterangan', 'bacaan_1', 'tanggapan', 'bacaan_2', 'injil', 'tema']


class TemaBulanAdmin(admin.ModelAdmin):
    list_display = ['tahun', 'bulan', 'tema', 'keterangan']


# ── Default admin site (superusers) ──────────────────────────────────────────
admin.site.register(HeroSlide, HeroSlideAdmin)
admin.site.register(Topic, TopicAdmin)
admin.site.register(SermonSeries, SermonSeriesAdmin)
admin.site.register(Sermon, SermonAdmin)
admin.site.register(Ministry, MinistryAdmin)
admin.site.register(ServiceTime, ServiceTimeAdmin)
admin.site.register(Event, EventAdmin)  # retired, read-only archive
admin.site.register(KalenderKegiatan, KalenderKegiatanAdmin)
admin.site.register(AboutPage, AboutPageAdmin)
admin.site.register(WartaJemaat, WartaJemaatAdmin)
admin.site.register(Album, AlbumAdmin)
admin.site.register(ContactMessage, ContactMessageAdmin)
admin.site.register(BacaanHarian, BacaanHarianAdmin)
admin.site.register(TemaBulan, TemaBulanAdmin)

# ── Content admin site (content editors) ─────────────────────────────────────
content_admin.register(HeroSlide, HeroSlideAdmin)
content_admin.register(Topic, TopicAdmin)
content_admin.register(SermonSeries, SermonSeriesAdmin)
content_admin.register(Sermon, SermonAdmin)
content_admin.register(Ministry, MinistryAdmin)
content_admin.register(ServiceTime, ServiceTimeAdmin)
content_admin.register(KalenderKegiatan, KalenderKegiatanAdmin)
content_admin.register(AboutPage, AboutPageAdmin)
content_admin.register(WartaJemaat, WartaJemaatAdmin)
content_admin.register(Album, AlbumAdmin)
content_admin.register(ContactMessage, ContactMessageAdmin)
content_admin.register(BacaanHarian, BacaanHarianAdmin)
content_admin.register(TemaBulan, TemaBulanAdmin)
