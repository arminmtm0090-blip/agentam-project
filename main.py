from urllib.parse import quote, unquote
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from agents import educational_agent, exam_agent, get_active_api_status
from database import (
    add_calendar_note,
    create_user,
    get_analytics_summary,
    init_db,
    list_calendar_notes,
    list_exams,
    list_study_guides,
    log_pomodoro,
    save_exam,
    save_study_guide,
    verify_user,
)
from models import CalendarNoteRequest, PeerIntegrationRequest, PomodoroLogRequest
from pdf_utils import extract_text_from_upload

app = FastAPI(title="استودیو هوشمند چندایجنتی دانشگاهی")
templates = Jinja2Templates(directory="templates")


@app.on_event("startup")
def on_startup() -> None:
    init_db()


def _parse_weights(weights_str: str):
    parts = [p.strip() for p in weights_str.replace("،", ",").split(",") if p.strip()]
    weights = []
    for p in parts:
        try:
            val = float(p)
            if val > 0:
                weights.append(val)
        except ValueError:
            continue
    return weights or [1.0, 1.0, 2.0, 2.0, 4.0]


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html", context={})


@app.post("/api/auth/login")
async def api_login(username: str = Form(...), password: str = Form(...)):
    user = verify_user(username, password)
    if not user:
        raise HTTPException(status_code=401, detail="نام کاربری یا رمز عبور اشتباه است.")
    resp = JSONResponse({"ok": True, "user": user})
    resp.set_cookie(key="session_user", value=quote(user["username"]), httponly=False, max_age=86400 * 7)
    resp.set_cookie(key="session_name", value=quote(user["full_name"]), httponly=False, max_age=86400 * 7)
    return resp


@app.post("/api/auth/signup")
async def api_signup(username: str = Form(...), full_name: str = Form(""), password: str = Form(...)):
    if len(password) < 4:
        raise HTTPException(status_code=400, detail="رمز عبور باید حداقل ۴ کاراکتر باشد.")
    ok = create_user(username, full_name or username, password)
    if not ok:
        raise HTTPException(status_code=400, detail="این نام کاربری قبلاً ثبت شده است.")
    resp = JSONResponse({"ok": True, "message": "حساب کاربری با موفقیت ساخته شد."})
    resp.set_cookie(key="session_user", value=quote(username.strip().lower()), httponly=False, max_age=86400 * 7)
    resp.set_cookie(key="session_name", value=quote((full_name or username).strip()), httponly=False, max_age=86400 * 7)
    return resp


@app.get("/logout")
async def logout():
    resp = RedirectResponse(url="/login", status_code=302)
    resp.delete_cookie("session_user")
    resp.delete_cookie("session_name")
    return resp


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    session_user_raw = request.cookies.get("session_user")
    session_user = unquote(session_user_raw) if session_user_raw else None
    if not session_user:
        return RedirectResponse(url="/login", status_code=302)
    session_name_raw = request.cookies.get("session_name")
    session_name = unquote(session_name_raw) if session_name_raw else session_user
    api_status = get_active_api_status()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "api_status": api_status,
            "username": session_user,
            "full_name": session_name,
        },
    )


@app.post("/api/generate-exam")
async def generate_exam(
    course_name: str = Form(...),
    weights: str = Form("1, 1, 2, 2, 4"),
    style: str = Form("ترکیبی استاندارد دانشگاهی"),
    raw_text: Optional[str] = Form(""),
    file: Optional[UploadFile] = File(None),
):
    text_content = (raw_text or "").strip()
    if file and file.filename:
        content = await file.read()
        extracted = extract_text_from_upload(file.filename, content)
        if extracted:
            text_content = extracted

    if not text_content:
        raise HTTPException(status_code=400, detail="لطفاً فایل جزوه (PDF یا TXT) آپلود کنید یا متن جزوه را وارد نمایید.")

    parsed_weights = _parse_weights(weights)
    try:
        result = exam_agent.run(
            course_name=course_name.strip(),
            lecture_text=text_content,
            weights=parsed_weights,
            style=style.strip(),
        )
        exam_id = save_exam(course_name.strip(), style.strip(), weights, result)
        return JSONResponse({"ok": True, "id": exam_id, "data": result})
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"خطا در پردازش ایجنت آزمون: {exc}")


@app.post("/api/generate-study-guide")
async def generate_study_guide(
    course_name: str = Form(...),
    level: str = Form("متوسط"),
    raw_text: Optional[str] = Form(""),
    file: Optional[UploadFile] = File(None),
):
    text_content = (raw_text or "").strip()
    if file and file.filename:
        content = await file.read()
        extracted = extract_text_from_upload(file.filename, content)
        if extracted:
            text_content = extracted

    if not text_content:
        raise HTTPException(status_code=400, detail="لطفاً فایل جزوه (PDF یا TXT) آپلود کنید یا متن فصل را وارد نمایید.")

    try:
        result = educational_agent.run(
            course_name=course_name.strip(),
            lecture_text=text_content,
            level=level.strip(),
        )
        guide_id = save_study_guide(course_name.strip(), level.strip(), result)
        return JSONResponse({"ok": True, "id": guide_id, "data": result})
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"خطا در پردازش ایجنت محتوای آموزشی: {exc}")


@app.get("/api/archive")
async def get_archive():
    return JSONResponse(
        {
            "ok": True,
            "exams": list_exams(),
            "study_guides": list_study_guides(),
        }
    )


@app.get("/api/analytics")
async def api_analytics():
    return JSONResponse({"ok": True, "data": get_analytics_summary()})


@app.post("/api/pomodoro/log")
async def api_log_pomodoro(payload: PomodoroLogRequest):
    log_id = log_pomodoro(payload.mode, payload.minutes)
    return JSONResponse({"ok": True, "id": log_id})


@app.get("/api/calendar/notes")
async def api_get_notes():
    return JSONResponse({"ok": True, "notes": list_calendar_notes()})


@app.post("/api/calendar/notes")
async def api_add_note(payload: CalendarNoteRequest):
    note_id = add_calendar_note(payload.note_date, payload.title)
    return JSONResponse({"ok": True, "id": note_id})


@app.post("/api/peer-integrate")
async def peer_integrate(payload: PeerIntegrationRequest):
    return JSONResponse(
        {
            "ok": True,
            "message": f"بسته داده برای سیستم «{payload.peer_name}» آماده و ثبت شد.",
            "preview": {
                "peer_name": payload.peer_name,
                "endpoint_url": payload.endpoint_url or "محلی",
                "length": len(payload.payload_text),
            },
        }
    )
