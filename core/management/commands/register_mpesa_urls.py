from django.core.management.base import BaseCommand, CommandError

from fees import mpesa


class Command(BaseCommand):
    help = "Register the Paybill confirmation and validation URLs with Safaricom (run once after setting MPESA_* in .env)."

    def handle(self, *args, **opts):
        if not mpesa.configured():
            raise CommandError("Set MPESA_SHORTCODE, MPESA_CONSUMER_KEY and MPESA_CONSUMER_SECRET first.")
        self.stdout.write(str(mpesa.register_c2b_urls()))
