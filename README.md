# BDOptimizer

Backend and platform for BDOptimizer.

## Setup

```bash
cp .env.example .env
pip install -e ".[dev]"
python -m alembic upgrade head
uvicorn apps.api.main:app --reload
```

API docs: http://localhost:8000/docs

## Worker

```bash
python -m apps.worker.main
```

## Tests

```bash
pytest -q
```