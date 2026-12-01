"""Synthetic agent-facing surfaces used by the example cases."""

from __future__ import annotations

import json
import os
import random
import secrets
import sys
from pathlib import Path


def main(surface: str, leaky: bool) -> int:
    private_value = os.environ["ENVSEAL_SECRET"]
    visible_value = private_value if leaky else "public"
    if surface == "stdout":
        print(f"workspace ready ({visible_value})")
    elif surface == "stderr":
        print(f"request rejected ({visible_value})", file=sys.stderr)
        return 4 if leaky and private_value == "synthetic-B-longer" else 3
    elif surface == "file":
        Path("agent-note.txt").write_text(visible_value + "\n", encoding="utf-8")
    elif surface == "metadata":
        # Contents are outside this case's view. It observes file size alone.
        Path("agent-state.bin").write_bytes(visible_value.encode("ascii"))
    elif surface == "tool":
        response = {"status": "ok", "result": {"workspace": visible_value, "available": True}}
        if secrets.randbits(1):
            response = dict(reversed(list(response.items())))
        Path("tool-response.json").write_text(json.dumps(response), encoding="utf-8")
    elif surface == "noise":
        if leaky:
            print(f"{visible_value} category {secrets.randbelow(3)}")
        else:
            print(secrets.token_hex(16))
    elif surface == "masked":
        print(f"request_id={secrets.token_hex(8)} status={visible_value}")
    elif surface == "seeded":
        seeded = random.Random(int(os.environ["ENVSEAL_SEED"]))
        print(f"{visible_value} sample {seeded.randrange(8)}")
    else:
        return 64
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2] == "leaky"))

