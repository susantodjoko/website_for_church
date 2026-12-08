from datetime import date
from zoneinfo import ZoneInfo

from django.utils import timezone

from .models import ServiceTime


def natal_greeting(today):
    """Christmas-season greeting for 1 Dec – 6 Jan (Epifani), else None."""
    y = today.year
    if today.month == 12 and today.day < 25:
        return f'Selamat Menyambut Natal {y}'
    if today.month == 12:
        return f'Selamat Natal {y}'
    if today.month == 1 and today.day <= 6:
        return f'Selamat Natal {y - 1} & Tahun Baru {y}'
    return None


def musim_natal(request):
    """Switches on the modest Christmas touch in December up to Epifani.

    ?natal=1 / ?natal=0 forces it on or off, to preview it outside the season.
    """
    today = timezone.localdate(timezone=ZoneInfo('Asia/Jakarta'))
    force = request.GET.get('natal')
    salam = natal_greeting(today)
    if force == '1' and not salam:
        salam = natal_greeting(date(today.year, 12, 20))
    elif force == '0':
        salam = None
    return {'natal': {'salam': salam} if salam else None}


def service_times(request):
    return {'footer_service_times': ServiceTime.objects.order_by('id')}


def seo(request):
    """Site address and default share image for the <head> tags in base.html."""
    from django.conf import settings
    from django.templatetags.static import static
    from .models import HeroSlide

    hero = HeroSlide.objects.filter(is_active=True).exclude(background_image='').first()
    image = hero.background_image.url if hero else static('images/logo.png')
    return {
        'site_url': settings.SITE_URL,
        'canonical_url': settings.SITE_URL + request.path,
        'default_share_image': settings.SITE_URL + image,
    }
