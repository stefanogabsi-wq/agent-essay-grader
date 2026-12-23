"""Marking key API: read, save and reset the teacher's own key.

    GET  /api/key                       active key (+ where it comes from, grade formula)
    PUT  /api/key                       validate and save as the active key (used for the next essay)
    GET  /api/key/templates             ready keys in keys/ (German, French, Italian, English)
    POST /api/key/reset?template=<id>   start again from a ready key; without template, back to the default key

Include in office_server.py with:  from api_key import router as key_router; app.include_router(key_router)
"""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Query

import rubric
from api_settings import local_only  # changes only from the app's own pages on this computer

router = APIRouter(prefix="/api/key", tags=["marking key"])

MAX_BODY_CHARS = 60_000  # a full key is ~10 KB; anything far bigger is not a key


def _answer(key: dict) -> dict:
    return {"key": key, "source": rubric.key_source(), "formula": rubric.grade_formula(key),
            "info": rubric.info(key), "roundings": list(rubric.ROUNDINGS),
            "limits": {**rubric.LIMITS, "min_weight": rubric.MIN_WEIGHT, "max_weight": rubric.MAX_WEIGHT}}


@router.get("")
async def get_key():
    try:
        return _answer(rubric.load_key())
    except ValueError as e:  # broken default key file
        raise HTTPException(500, f"The default marking key cannot be read: {e}")


@router.put("", dependencies=[Depends(local_only)])
async def put_key(body: dict = Body(...)):
    # Accept either the key itself or {"key": {...}} (what GET returns).
    raw = body.get("key") if isinstance(body.get("key"), dict) else body
    if len(str(raw)) > MAX_BODY_CHARS:
        raise HTTPException(413, "This marking key is too large")
    try:
        key = rubric.save_key(raw)
    except rubric.KeyValidationError as e:
        raise HTTPException(422, {"message": "The marking key was not saved. Please fix these points.", "errors": e.errors})
    except OSError:
        raise HTTPException(500, "The marking key could not be saved on this computer")
    return {**_answer(key), "saved": True}


@router.get("/templates")
async def templates():
    return {"templates": rubric.list_templates()}


@router.get("/templates/{template_id}")
async def template(template_id: str):
    """Full text of one ready key, to preview it before using it."""
    try:
        return {"key": rubric.load_template(template_id)}
    except FileNotFoundError:
        raise HTTPException(404, "There is no ready key with this name")


@router.post("/reset", dependencies=[Depends(local_only)])
async def reset(template: str | None = Query(None, max_length=40)):
    try:
        key = rubric.reset_key(template or None)
    except FileNotFoundError:
        raise HTTPException(404, "There is no ready key with this name")
    except rubric.KeyValidationError as e:
        raise HTTPException(500, {"message": "This ready key is not valid", "errors": e.errors})
    return {**_answer(key), "reset": True}
