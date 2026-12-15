from base64 import urlsafe_b64encode

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from django.conf import settings
from django.core.management.base import BaseCommand


def encode(data):
    return urlsafe_b64encode(data).rstrip(b"=").decode()


class Command(BaseCommand):
    help = "Print a new pair of keys for phone alerts, to copy into .env. Saves nothing."

    def handle(self, *args, **options):
        key = ec.generate_private_key(ec.SECP256R1())
        public = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        private = key.private_numbers().private_value.to_bytes(32, "big")
        sender = settings.EMAIL_HOST_USER or "your-address@gmail.com"
        self.stdout.write("Copy these three lines into .env, then restart LeakGuard:\n\n")
        self.stdout.write(f"VAPID_PUBLIC_KEY={encode(public)}")
        self.stdout.write(f"VAPID_PRIVATE_KEY={encode(private)}")
        self.stdout.write(f"VAPID_SUBJECT=mailto:{sender}")
        self.stdout.write(
            "\nKeep the private key secret. Do this once for each site: with new keys, "
            "everyone has to turn on phone alerts again."
        )
