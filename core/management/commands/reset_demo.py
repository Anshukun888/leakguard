from core import demo

from .seed_demo import Command as SeedDemoCommand


class Command(SeedDemoCommand):
    help = "Delete everything the two demo accounts have, then run seed_demo again."
    action = staticmethod(demo.reset_demo)
