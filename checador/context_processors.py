from django.conf import settings


def company(request):
    return {
        'COMPANY_NAME': settings.COMPANY_NAME,
        'COMPANY_LOGO_URL': settings.COMPANY_LOGO_URL,
        'COMPANY_YEAR': settings.COMPANY_YEAR,
    }
