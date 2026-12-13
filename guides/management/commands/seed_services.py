from django.core.management.base import BaseCommand

from guides.services import seed_services


class Command(BaseCommand):
    help = "Load the service catalog and cancel guides. Safe to run more than once."

    def handle(self, *args, **options):
        services, guides = seed_services()
        self.stdout.write(
            self.style.SUCCESS(f"Catalog ready: {services} services and {guides} cancel guides.")
        )
