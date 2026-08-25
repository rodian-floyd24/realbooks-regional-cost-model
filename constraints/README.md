# Dependency constraints

`python-3.12.txt` pins the complete dependency graph used by CI for the
governed research-planning calculator. Project requirements remain declared in
`pyproject.toml`; the constraints file only makes installation reproducible.

Regenerate with Python 3.12 after changing dependencies:

```bash
python -m piptools compile pyproject.toml --extra dev --strip-extras \
  --output-file constraints/python-3.12.txt
```

Then install and validate with:

```bash
python -m pip install -c constraints/python-3.12.txt -e ".[dev]"
ruff check .
pytest -q
```
