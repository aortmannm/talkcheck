"""Saved point lists ("favorites"): kept on the server, the same for every browser."""

from typing import Annotated

from fastapi import APIRouter, Depends

from .. import protocol as p
from ..services import Services
from ..storage import ListsError
from . import ApiProblem, get_services

router = APIRouter(prefix="/api/lists", tags=["lists"])
Svc = Annotated[Services, Depends(get_services)]
STATUS = {"list_not_found": 404, "list_exists": 409, "too_many_lists": 409}


def _problem(e: ListsError) -> ApiProblem:
    return ApiProblem(STATUS[e.code], e.code)  # type: ignore[arg-type]


@router.get("", response_model=p.SavedLists)
def list_lists(svc: Svc):
    return {"lists": svc.lists.all()}


@router.post("", response_model=p.SavedList, status_code=201)
def create_list(svc: Svc, body: p.SavedListIn):
    """A new list, first in the order. A name that is taken (ignoring case) is `list_exists`."""
    try:
        return svc.lists.create(body.model_dump())
    except ListsError as e:
        raise _problem(e) from None


@router.put("/{lid}", response_model=p.SavedList)
def update_list(svc: Svc, lid: str, body: p.SavedListIn):
    """Replace a list's name, points and target: saving over it, or renaming it."""
    try:
        return svc.lists.update(lid, body.model_dump())
    except ListsError as e:
        raise _problem(e) from None


@router.delete("/{lid}", response_model=p.Ok)
def delete_list(svc: Svc, lid: str):
    try:
        svc.lists.delete(lid)
    except ListsError as e:
        raise _problem(e) from None
    return {"ok": True}


@router.post("/import", response_model=p.ListsImported)
def import_lists(svc: Svc, body: p.ListsImport):
    try:
        lists, added = svc.lists.import_([x.model_dump() for x in body.lists], body.on_conflict)
    except ListsError as e:
        raise _problem(e) from None
    return {"lists": lists, "added": added}
