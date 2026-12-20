"""Build a small P&ID, then write SVG, DEXPI XML and JSON into ./out."""
import os

from engines import pid_engine

DOC = {
    "name": "example-pid", "type": "pid", "title": "Transfer pump",
    "elements": [
        {"ref": "t1", "kind": "tank", "tag": "T-101", "x": 100, "y": 200},
        {"ref": "p1", "kind": "pump", "tag": "P-101", "x": 420, "y": 200},
    ],
    "lines": [
        {"ref": "l1", "tag": "100-P-101", "size": '6"', "spec": "CS SCH40",
         "from": {"element": "t1", "nozzle": "N1"},
         "to": {"element": "p1", "nozzle": "S"}},
    ],
    "runs": [],
}

if __name__ == "__main__":
    problems = pid_engine.validate_doc(DOC)
    if problems:
        raise SystemExit("\n".join(problems))
    os.makedirs("out", exist_ok=True)
    print(pid_engine.render_svg(DOC, "out/example-pid.svg"))
    print(pid_engine.export_dexpi(DOC, "out"))
