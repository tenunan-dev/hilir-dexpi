# hilir-dexpi

The PFD and P&ID engine of [cad.hilir.app](https://cad.hilir.app): it turns a small JSON
drawing document into a validated [DEXPI](https://dexpi.org/) model and writes SVG,
DEXPI XML and JSON.

It is built on [pyDEXPI](https://github.com/process-intelligence-research/pyDEXPI) 2.1.0
by the Process Intelligence Research group, which is installed from PyPI unmodified.

This repository holds only the parts of the CAD service that use pyDEXPI. The service's
other drawing types, server and sign-in code are not here.

| File | What it does |
|---|---|
| `engines/pid_engine.py` | Document validation, DEXPI model, SVG rendering, DEXPI XML/JSON export |
| `engines/symbols.py` | Symbol library: equipment, valves, instruments and their nozzles |
| `dexpi_import.py` | Reads a DEXPI XML file into an SVG and a JSON summary |

## Run it

Python 3.12:

```bash
pip install -r requirements.txt
```

```bash
python example.py
```

This writes `out/example-pid.svg`, `.xml` and `.json`.

To run the tests:

```bash
pip install pytest
```

```bash
python -m pytest tests
```

## Licence

Copyright (C) 2026 Tenunan Digital.

This program is free software: you can redistribute it and/or modify it under the terms of
the GNU Affero General Public License, version 3, as published by the Free Software
Foundation. It comes with no warranty. See [LICENSE](LICENSE).
