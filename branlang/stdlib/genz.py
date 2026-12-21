# genz - optional playful mode: import "genz"
#
# The Gen Z keywords and functions (yeet, vibe, vibecheck) always work; importing
# this module also makes uncaught errors read playfully ("bruh moment (line 3): ...").
import random
from .. import stdlib

HYPE = ["slay", "no cap, that ran", "it's giving correct", "main character energy", "ate and left no crumbs"]


def build(ctx):
    stdlib.enable_genz()

    def _hype(args):
        if args: raise ctx.Error("genz.hype() takes no arguments.")
        return random.choice(HYPE)

    def _rate(args):
        """genz.rate(score): turn a 0-10 score into a verdict."""
        if len(args) != 1 or isinstance(args[0], bool) or not isinstance(args[0], (int, float)):
            raise ctx.Error("genz.rate() takes one number from 0 to 10.")
        n = args[0]
        if n >= 9: return "absolute W"
        if n >= 7: return "valid"
        if n >= 5: return "mid"
        if n >= 3: return "kinda sus"
        return "L"

    return {"hype": _hype, "rate": _rate}
