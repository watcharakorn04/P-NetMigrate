"""Module 7 — Topology Analysis & Configuration Advisory."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, Response

from backend.config import Settings, get_settings
from backend.core.advisory import PREVIEW_NOTE, advise_sections
from backend.core.ir import Provenance, Vendor
from backend.core.requirements import MAX_REQUIREMENT_CHARS, ai_facts, ai_section, parse_requirements
from backend.core.topology import TopologyInput, ai_summary, analyze
from backend.deps import get_translator
from backend.services import batch_service as batch
from backend.services.ai_translator import AIError, Translator
from backend.web import page_lang, render_page

router = APIRouter()
MAX_UPLOAD = 10_000_000


@router.get("/topology", response_class=HTMLResponse)
def topology_page(request: Request, settings: Settings = Depends(get_settings)) -> Response:
    return render_page(request, "topology.html", "nav_m7", settings)


async def _read_uploads(files: list[UploadFile]) -> batch.Extracted:
    extracted = batch.Extracted()
    total = 0
    for upload in files:
        data = await upload.read(MAX_UPLOAD + 1)
        total += len(data)
        if total > MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="upload too large")
        batch.extract_upload(upload.filename or "config.txt", data, extracted)
    if not extracted.files:
        raise HTTPException(status_code=422, detail="no readable .txt/.cfg configuration in the upload")
    return extracted


def _uplinks(dev: dict) -> set[str]:
    return {p["name"] for p in dev["ports"] if p["role"] == "uplink"}


@router.post("/api/topology/analyze")
async def api_topology_analyze(files: list[UploadFile] = File(...)) -> dict:
    """Several configs of ONE network (.txt/.cfg or a .zip of them) -> topology + audit + advisory."""
    extracted = await _read_uploads(files)
    result = analyze([TopologyInput(f.name, f.text) for f in extracted.files])
    irs = result.pop("_irs")
    for dev, ir in zip(result["devices"], irs):
        dev["advisory"] = {str(k): v for k, v in advise_sections(ir, _uplinks(dev)).items()}
    result["skipped"] = [{"filename": s.name, "reason": s.reason} for s in extracted.skipped]
    result["summary"] = ai_summary(result)
    return result


@router.post("/api/topology/tailor")
async def api_topology_tailor(files: list[UploadFile] = File(...), requirement: str = Form(...), device: int = Form(0),
                              use_ai: bool = Form(False),
                              translator: Optional[Translator] = Depends(get_translator)) -> dict:
    """The 3-level advisory of ONE device (`device` = id from /analyze of the same files), adjusted to the
    user's free-text requirement. Stateless preview: never stored, never deployed, no path to /api/deploy.

    Rules apply first. Clauses no rule recognises go to AI only with `use_ai`, and never when any line of
    the text looks like it holds a credential."""
    if not requirement.strip():
        raise HTTPException(status_code=422, detail="the requirement is empty")
    if len(requirement) > MAX_REQUIREMENT_CHARS:
        raise HTTPException(status_code=422, detail=f"the requirement is longer than {MAX_REQUIREMENT_CHARS} characters")
    extracted = await _read_uploads(files)
    result = analyze([TopologyInput(f.name, f.text) for f in extracted.files])
    if not 0 <= device < len(result["devices"]):
        raise HTTPException(status_code=422, detail="unknown device")
    dev, ir = result["devices"][device], result["_irs"][device]
    req = parse_requirements(requirement, ir)
    advisory = {str(k): v for k, v in advise_sections(ir, _uplinks(dev), req.adjustments).items()}
    ai_lines: dict[str, list[str]] = {v.value: [] for v in Vendor}
    status = "not_requested"
    tailor = getattr(translator, "tailor_advisory", None)
    if not req.unmatched:
        status = "not_needed"
    elif use_ai and req.secrets_removed:
        status = "blocked_secret"
    elif use_ai and tailor is None:
        status = "unavailable"
    elif use_ai:
        try:
            answer = await run_in_threadpool(tailor, req.unmatched, ai_facts(ir, dev["ports"]))
            ai_lines = {v.value: ai_section(answer[v.value], v) for v in Vendor}
            status = "ok" if any(ai_lines.values()) else "failed"
        except AIError:
            status = "failed"
    advisory["ai"] = ai_lines
    advisory["notice"] = {v.value: [f"{v.comment_marker} ⚠ {text}" for text in PREVIEW_NOTE] for v in Vendor}
    return {"device": device, "name": dev["name"], "advisory": advisory,
            "clauses": [c.as_dict() for c in req.clauses], "secrets_removed": req.secrets_removed,
            "ai": {"status": status, "label": Provenance.AI.value}, "deployable": False}


@router.post("/api/topology/describe")
def api_topology_describe(request: Request, summary: dict[str, Any] = Body(..., embed=True),
                          lang: Optional[str] = Body(None, embed=True),
                          translator: Optional[Translator] = Depends(get_translator)) -> dict:
    """AI part of 7.2 (roles / unresolved links / explanation). Without AI: rules-only notice."""
    describe = getattr(translator, "describe_topology", None)
    if translator is None or describe is None:
        return {"available": False, "text": None}
    try:
        text = describe(summary, page_lang(request, lang))
    except AIError:
        return {"available": True, "error": True, "text": None}
    return {"available": True, "text": text, "label": "มาจาก AI ต้องตรวจสอบก่อนใช้"}
