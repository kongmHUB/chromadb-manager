import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import chromadb
from chromadb.config import Settings
from fastapi import Body, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


APP_ROOT = Path(__file__).resolve().parent
STATIC_DIR = APP_ROOT / "static"
DEFAULT_DB_PATH = Path(os.environ.get("CHROMA_DB_PATH", APP_ROOT.parent / "data" / "chroma"))

_client = None
_current_db_path = DEFAULT_DB_PATH


def init_client(path: Path):
    """Initialize the Chroma persistent client for the given path."""
    global _client, _current_db_path
    db_path = Path(path).expanduser().resolve()
    db_path.mkdir(parents=True, exist_ok=True)
    _client = chromadb.PersistentClient(
        path=str(db_path),
        settings=Settings(anonymized_telemetry=False),
    )
    _current_db_path = db_path


init_client(DEFAULT_DB_PATH)
app = FastAPI(title="ChromaDB Manager", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class CollectionCreate(BaseModel):
    name: str = Field(..., min_length=1)
    metadata: Optional[Dict[str, Any]] = None


class UpsertItem(BaseModel):
    id: str
    document: str
    metadata: Dict[str, Any] = Field(default_factory=dict)


class UpsertRequest(BaseModel):
    items: List[UpsertItem]


class QueryRequest(BaseModel):
    text: str = Field(..., min_length=1)
    n_results: int = Field(default=5, ge=1, le=50)
    where: Optional[Dict[str, Any]] = None


class GlobalQueryRequest(QueryRequest):
    collection: str = Field(..., min_length=1)


class TextSearchRequest(BaseModel):
    text: str = Field(..., min_length=1)
    limit: int = Field(default=20, ge=1, le=100)


class DBPathChange(BaseModel):
    path: str = Field(..., min_length=1)


def get_client():
    if _client is None:
        raise HTTPException(status_code=500, detail="Chroma client is not initialized.")
    return _client


def get_collection(name: str):
    try:
        return get_client().get_collection(name)
    except Exception:
        raise HTTPException(status_code=404, detail=f"Collection '{name}' was not found.")


def safe_upsert(collection, payload: UpsertRequest):
    ids = [item.id for item in payload.items]
    documents = [item.document for item in payload.items]
    metadatas = [item.metadata for item in payload.items]

    upsert = getattr(collection, "upsert", None)
    if callable(upsert):
        upsert(ids=ids, documents=documents, metadatas=metadatas)
        return

    try:
        collection.add(ids=ids, documents=documents, metadatas=metadatas)
    except Exception:
        # Fall back to update if the ids already exist.
        collection.update(ids=ids, documents=documents, metadatas=metadatas)


@app.get("/", response_class=FileResponse)
def serve_index():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=500, detail="Frontend build is missing.")
    return FileResponse(index_path)


@app.get("/api/info")
def info():
    return {
        "db_path": str(_current_db_path),
        "collections": len(get_client().list_collections()),
    }


@app.post("/api/dbpath")
def update_db_path(payload: DBPathChange):
    try:
        init_client(Path(payload.path))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Unable to use path: {exc}")
    return {"db_path": str(_current_db_path), "collections": len(get_client().list_collections())}


@app.get("/api/collections")
def list_collections():
    collections = []
    for col in get_client().list_collections():
        try:
            count = col.count()
        except Exception:
            count = None
        collections.append({"name": col.name, "metadata": col.metadata or {}, "count": count})
    return {"collections": collections}


@app.post("/api/collections")
def create_collection(payload: CollectionCreate):
    collection = get_client().get_or_create_collection(name=payload.name, metadata=payload.metadata)
    try:
        count = collection.count()
    except Exception:
        count = None
    return {"name": collection.name, "metadata": collection.metadata or {}, "count": count}


@app.delete("/api/collections/{name}")
def delete_collection(name: str):
    # Ensure the collection exists before attempting deletion so we can return 404s.
    get_collection(name)
    get_client().delete_collection(name)
    return {"deleted": name}


@app.get("/api/collections/{name}")
def collection_details(name: str):
    collection = get_collection(name)
    data = collection.get(include=["documents", "metadatas"])
    items = []
    ids = data.get("ids", []) or []
    docs = data.get("documents", []) or []
    metas = data.get("metadatas", []) or []
    for idx, doc, meta in zip(ids, docs, metas):
        items.append({"id": idx, "document": doc, "metadata": meta or {}})
    return {"name": collection.name, "metadata": collection.metadata or {}, "items": items}


@app.get("/api/collections/{name}/items/{item_id}")
def item_detail(name: str, item_id: str):
    collection = get_collection(name)
    data = collection.get(ids=[item_id], include=["documents", "metadatas"])
    if not data.get("ids"):
        raise HTTPException(status_code=404, detail=f"Item '{item_id}' not found in '{name}'.")
    return {
        "id": data["ids"][0],
        "document": (data.get("documents") or [""])[0],
        "metadata": (data.get("metadatas") or [{}])[0] or {},
    }


@app.get("/api/collections/{name}/item")
def item_detail_query(name: str, id: str):
    return item_detail(name, id)


@app.post("/api/collections/{name}/items")
def upsert_items(name: str, payload: UpsertRequest):
    collection = get_client().get_or_create_collection(name=name)
    safe_upsert(collection, payload)
    return {"message": f"Upserted {len(payload.items)} item(s) into {name}."}


@app.delete("/api/collections/{name}/items")
def delete_items(name: str, ids: List[str] = Body(...)):
    collection = get_collection(name)
    collection.delete(ids=ids)
    return {"message": f"Deleted {len(ids)} item(s) from {name}."}


@app.post("/api/collections/{name}/query")
def query_collection(name: str, payload: QueryRequest):
    collection = get_collection(name)
    result = collection.query(query_texts=[payload.text], n_results=payload.n_results, where=payload.where)
    ids = result.get("ids", [[]])[0]
    docs = result.get("documents", [[]])[0]
    metas = result.get("metadatas", [[]])[0]
    distances = result.get("distances", [[]])[0] or []

    matches = []
    for idx, doc, meta, score in zip(ids, docs, metas, distances):
        matches.append({"id": idx, "document": doc, "metadata": meta or {}, "distance": score})
    return {"results": matches}


@app.post("/api/query")
def query_any(payload: GlobalQueryRequest):
    collection = get_collection(payload.collection)
    return query_collection(payload.collection, QueryRequest(text=payload.text, n_results=payload.n_results, where=payload.where))


@app.post("/api/collections/{name}/search")
def full_text_search(name: str, payload: TextSearchRequest):
    collection = get_collection(name)
    data = collection.get(
        where_document={"$contains": payload.text},
        include=["documents", "metadatas"],
        limit=payload.limit,
    )
    ids = data.get("ids", [])
    docs = data.get("documents", [])
    metas = data.get("metadatas", [])
    results = []
    for idx, doc, meta in zip(ids, docs, metas):
        results.append({"id": idx, "document": doc, "metadata": meta or {}})
    return {"results": results}
