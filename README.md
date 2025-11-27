# ChromaDB Manager

FastAPI + vanilla HTML UI for a local persistent [ChromaDB](https://docs.trychroma.com/) instance. Includes collection CRUD, document add/delete, vector queries, full-text search, document detail modal, and runtime DB path switching.

## Requirements

- Python 3.10+
- No external build; static HTML/JS only.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/ in your browser.

## Configuration

- `CHROMA_DB_PATH` – optional env var for initial persistent storage path (default `./data/chroma`).
- Runtime path switch: use the “DB Path” card in the UI or `POST /api/dbpath` with `{"path": "/new/path"}`.

## API (high level)

- `GET /api/info` – current DB path, collection count.
- `GET /api/collections` – list collections.
- `POST /api/collections` – create/load collection.
- `DELETE /api/collections/{name}` – delete collection.
- `GET /api/collections/{name}` – list docs (ids, docs, metadata).
- `POST /api/collections/{name}/items` – upsert docs.
- `DELETE /api/collections/{name}/items` – delete docs by ids.
- `POST /api/collections/{name}/query` – vector query with optional metadata filter.
- `POST /api/collections/{name}/search` – full-text contains filter.
- `GET /api/collections/{name}/item?id=...` – fetch single doc.
- `POST /api/query` – vector query with explicit collection.
- `POST /api/dbpath` – switch persistent store at runtime.

## Frontend highlights

- DB path switcher.
- Collection list with open/delete.
- Add document form (ID, document, metadata).
- Inline query results with detail/delete actions.
- Full-text search and vector query cards.
- Modal detail view for document metadata/content.

## Notes

- Telemetry disabled on Chroma client (`Settings(anonymized_telemetry=False)`).
- If you point to an old/incompatible Chroma store, reset or select a fresh path via the UI or `CHROMA_DB_PATH`.