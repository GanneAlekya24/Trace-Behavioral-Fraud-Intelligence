"""Compare saved model versions. Every training run already keeps its scorecard in models/<version>/."""
import json

from ..detection.store import current_dir, models_dir


def compare_models() -> str:
    current = current_dir()
    lines = [f"{'version':<20}{'caught':>9}{'precision':>11}{'false alerts':>14}{'confirmed fraud used':>22}"]
    for d in sorted(models_dir().glob("v*")):
        if not (d / "evaluation.json").exists():
            continue
        t = json.loads((d / "evaluation.json").read_text(encoding="utf-8"))["trace"]
        used = json.loads((d / "metadata.json").read_text(encoding="utf-8"))["confirmed_fraud"]
        lines.append(f"{d.name:<20}{t['recall']:>9.1%}{t['precision']:>11.1%}{t['false_alerts']:>14}"
                     f"{used['train'] + used['validation']:>22}{'  <- in use' if d == current else ''}")
    return "\n".join(lines)
