import mimetypes
from contextlib import asynccontextmanager

from collections.abc import Callable

from fastapi import Depends, FastAPI, File, Form, HTTPException, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, select

from app import auth, extract
from app.db import get_session, init_db
from app.models import (
    ApplyRequest,
    ApplyResult,
    Item,
    ItemCreate,
    ItemRead,
    ItemUpdate,
    ScanProposal,
    ScanResult,
    StockAdjust,
    StockMovement,
    utcnow,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.auth = auth.Auth(auth.AuthSettings.from_env())  # refuses to start if not set
    init_db()
    yield


mimetypes.add_type("application/manifest+json", ".webmanifest")

app = FastAPI(title="米缸 MaiGong", lifespan=lifespan, redoc_url=None)
app.middleware("http")(auth.require_login)
app.include_router(auth.router)


def get_item_or_404(session: Session, item_id: int) -> Item:
    item = session.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return item


def name_taken(session: Session, name: str, exclude_id: int | None = None) -> bool:
    existing = session.exec(select(Item).where(Item.name == name)).first()
    return existing is not None and existing.id != exclude_id


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/items", response_model=ItemRead, status_code=status.HTTP_201_CREATED)
def create_item(data: ItemCreate, session: Session = Depends(get_session)):
    if name_taken(session, data.name):
        raise HTTPException(status_code=409, detail="Item name already exists")
    item = Item.model_validate(data)
    session.add(item)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(status_code=409, detail="Item name already exists")
    if item.quantity > 0:
        session.add(StockMovement(item_id=item.id, delta=item.quantity, reason="initial"))
    session.commit()
    session.refresh(item)
    return ItemRead.from_item(item)


@app.get("/items", response_model=list[ItemRead])
def list_items(
    category: str | None = None,
    low_only: bool = False,
    session: Session = Depends(get_session),
):
    query = select(Item)
    if category:
        query = query.where(Item.category == category)
    if low_only:
        query = query.where(col(Item.quantity) <= col(Item.min_quantity))
    items = session.exec(query.order_by(Item.name)).all()
    return [ItemRead.from_item(i) for i in items]


@app.get("/low-stock", response_model=list[ItemRead])
def low_stock(session: Session = Depends(get_session)):
    return list_items(category=None, low_only=True, session=session)


@app.get("/items/{item_id}", response_model=ItemRead)
def get_item(item_id: int, session: Session = Depends(get_session)):
    return ItemRead.from_item(get_item_or_404(session, item_id))


@app.patch("/items/{item_id}", response_model=ItemRead)
def update_item(item_id: int, data: ItemUpdate, session: Session = Depends(get_session)):
    item = get_item_or_404(session, item_id)
    changes = data.model_dump(exclude_unset=True)
    if "name" in changes and name_taken(session, changes["name"], exclude_id=item.id):
        raise HTTPException(status_code=409, detail="Item name already exists")
    item.sqlmodel_update(changes)
    item.updated_at = utcnow()
    session.add(item)
    session.commit()
    session.refresh(item)
    return ItemRead.from_item(item)


@app.delete("/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: int, session: Session = Depends(get_session)):
    item = get_item_or_404(session, item_id)
    for m in session.exec(select(StockMovement).where(StockMovement.item_id == item_id)):
        session.delete(m)
    session.delete(item)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/items/{item_id}/adjust", response_model=ItemRead)
def adjust_stock(item_id: int, data: StockAdjust, session: Session = Depends(get_session)):
    item = get_item_or_404(session, item_id)
    new_quantity = item.quantity + data.delta
    if new_quantity < 0:
        raise HTTPException(
            status_code=400,
            detail=f"Not enough stock: have {item.quantity}, change {data.delta}",
        )
    item.quantity = new_quantity
    item.updated_at = utcnow()
    session.add(item)
    session.add(
        StockMovement(item_id=item.id, delta=data.delta, reason=data.reason, note=data.note)
    )
    session.commit()
    session.refresh(item)
    return ItemRead.from_item(item)


@app.get("/items/{item_id}/movements", response_model=list[StockMovement])
def list_movements(item_id: int, session: Session = Depends(get_session)):
    get_item_or_404(session, item_id)
    query = (
        select(StockMovement)
        .where(StockMovement.item_id == item_id)
        .order_by(col(StockMovement.created_at).desc(), col(StockMovement.id).desc())
    )
    return session.exec(query).all()



# ---------------------------------------------------------------------------
# Photo scanning: upload -> the model proposes changes -> user confirms -> apply
# ---------------------------------------------------------------------------


def get_extractor() -> Callable[..., extract.Extraction]:
    """The configured provider's extract function (EXTRACTOR_PROVIDER, default
    ollama). A dependency, so tests can swap in a fake and need no model."""
    provider = extract.get_provider()
    ok, why = provider.available()
    if not ok:
        raise HTTPException(status_code=503, detail=why)
    return provider.extract


def _normalise(name: str) -> str:
    return "".join(name.split()).casefold()


@app.post("/receipts/scan", response_model=ScanResult)
async def scan_photo(
    file: UploadFile = File(...),
    kind: str = Form("receipt"),
    session: Session = Depends(get_session),
    extractor: Callable[..., extract.Extraction] = Depends(get_extractor),
):
    if kind not in ("receipt", "shelf"):
        raise HTTPException(status_code=422, detail="kind must be receipt or shelf")
    if file.content_type not in extract.SUPPORTED_MEDIA_TYPES:
        raise HTTPException(status_code=415, detail="請上載 JPEG、PNG、WebP 或 GIF 相")
    image = await file.read()
    if len(image) > extract.MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="相太大喇，最多 5 MB")

    items = session.exec(select(Item)).all()
    existing = [i.model_dump(include={"id", "name", "unit", "category"}) for i in items]
    try:
        result = await run_in_threadpool(
            extractor, image, file.content_type, existing, kind=kind
        )
    except extract.ExtractionError as e:
        raise HTTPException(status_code=422, detail=str(e))

    by_id = {i.id: i for i in items}
    by_name = {_normalise(i.name): i for i in items}
    mode = "add" if kind == "receipt" else "set"
    proposals = []
    for x in result.items:
        match = by_id.get(x.matched_item_id) or by_name.get(_normalise(x.name))
        current = match.quantity if match else None
        if mode == "add":
            resulting = (current or 0) + x.quantity
        else:
            resulting = x.quantity
        proposals.append(
            ScanProposal(
                name=x.name,
                quantity=x.quantity,
                unit=match.unit if match else x.unit,
                source_text=x.source_text,
                mode=mode,
                item_id=match.id if match else None,
                item_name=match.name if match else None,
                current_quantity=current,
                resulting_quantity=resulting,
            )
        )
    return ScanResult(kind=kind, proposals=proposals)


@app.post("/receipts/apply", response_model=ApplyResult)
def apply_scan(data: ApplyRequest, session: Session = Depends(get_session)):
    """Apply the changes the user confirmed, all in one transaction."""
    touched: list[Item] = []
    for change in data.changes:
        if change.item_id is not None:
            item = get_item_or_404(session, change.item_id)
        else:
            item = session.exec(select(Item).where(Item.name == change.name)).first()

        if item is None:
            item = Item(
                name=change.name,
                unit=change.unit,
                category=change.category,
                quantity=change.quantity,
            )
            session.add(item)
            session.flush()
            if change.quantity > 0:
                session.add(
                    StockMovement(
                        item_id=item.id, delta=change.quantity, reason="initial", note="影相加入"
                    )
                )
            touched.append(item)
            continue

        if change.mode == "add":
            delta, reason, note = change.quantity, "purchase", "掃描收據"
        else:
            delta, reason, note = change.quantity - item.quantity, "adjust", "影相點貨"
        if delta == 0:
            touched.append(item)
            continue
        item.quantity += delta
        item.updated_at = utcnow()
        session.add(item)
        session.add(StockMovement(item_id=item.id, delta=delta, reason=reason, note=note))
        touched.append(item)

    session.commit()
    for item in touched:
        session.refresh(item)
    return ApplyResult(applied=len(touched), items=[ItemRead.from_item(i) for i in touched])


# The PWA frontend. Mounted last so the API routes above take precedence;
# served from the root so the service worker's scope covers the whole app.
app.mount("/", StaticFiles(directory=auth.STATIC_DIR, html=True), name="frontend")
