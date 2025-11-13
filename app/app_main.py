from email.policy import default
from fastapi import FastAPI, HTTPException, Query, Path, status, Request, Form
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, RedirectResponse
from typing import Any, Dict, Optional, List
from sqlalchemy import create_engine, select
from sqlalchemy.orm import declarative_base, mapped_column, Mapped, Session
from sqlalchemy.types import Integer, String, Float, Boolean
import datetime
import os

DATABASE_URL = "sqlite:///lab.db"
engine = create_engine(DATABASE_URL, echo=False, future=True)
Base = declarative_base()

templates = Jinja2Templates(directory="templates")

class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    details : Mapped[str] = mapped_column(String, nullable=True)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default = 1)
    due_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[str] = mapped_column(String, nullable=False)
    updated_at: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "details": self.details,
            "is_done": self.is_done,
            "priority": self.priority,
            "due_date": self.due_date,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

# Создаём таблицу, если нет
Base.metadata.create_all(engine)

app = FastAPI(title="TODO list")

def validate_task(data: Dict[str, Any], is_update: bool = False):
    errors = []
    #валидации
    if not is_update or "title" in data:
        title = data.get("title", "").strip()
        if not title or len(title) < 3:
            errors.append("Заголовок должен содержать не менее трех символов")

    if "priority" in data and data["priority"] not in [1, 2, 3]:
        errors.append("Допускаются только знач ения 1, 2,3")

    if "is_done" in data and not isinstance(data["is_done"], bool):
        errors.append("'is_done' не является логическим значением")

    if "due_date" in data and data["due_date"]:
        try:
            datetime.datetime.fromisoformat(data["due_date"].replace('Z', '+00:00'))
        except ValueError:
            errors.append("Должно быть в формате ISO 8601")

    if "details" in data and data["details"] is not None and not isinstance(data["details"], str):
        errors.append("Должно быть строкой или NULL")

    if errors:
        raise HTTPException(status_code=400, detail="; ".join(errors))


@app.get("/", response_class=HTMLResponse)
def read_root(request: Request):
    """Главная страница с списком задач"""
    with Session(engine) as session:
        stmt = select(Task).order_by(Task.created_at.desc())
        tasks = session.scalars(stmt).all()
        tasks_dict = [task.to_dict() for task in tasks]

    return templates.TemplateResponse("index.html", {
        "request": request,
        "tasks": tasks_dict
    })


@app.post("/tasks/create", response_class=RedirectResponse)
def create_task_from_form(
        title: str = Form(...),
        details: str = Form(None),
        priority: int = Form(1),
        due_date: str = Form(None)
):
    """Создание задачи из формы"""
    task_data = {
        "title": title,
        "details": details,
        "priority": priority,
        "due_date": due_date,
        "is_done": False
    }

    validate_task(task_data)

    now = datetime.datetime.now().isoformat()
    task = Task(
        title=title.strip(),
        details=details,
        is_done=False,
        priority=priority,
        due_date=due_date,
        created_at=now,
        updated_at=None
    )

    with Session(engine) as session:
        session.add(task)
        session.commit()

    return RedirectResponse("/", status_code=303)


@app.post("/tasks/{task_id}/toggle", response_class=RedirectResponse)
def toggle_task(task_id: int):
    """Переключение статуса выполнения задачи"""
    with Session(engine) as session:
        task = session.get(Task, task_id)
        if task:
            task.is_done = not task.is_done
            task.updated_at = datetime.datetime.now().isoformat()
            session.commit()

    return RedirectResponse("/", status_code=303)


@app.post("/tasks/{task_id}/delete", response_class=RedirectResponse)
def delete_task_from_form(task_id: int):
    """Удаление задачи из формы"""
    with Session(engine) as session:
        task = session.get(Task, task_id)
        if task:
            session.delete(task)
            session.commit()

    return RedirectResponse("/", status_code=303)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok"}

@app.get("/tasks")
def list_tasks(
    q: Optional[str] = Query(None, description="поиск по названию/описанию"),
    is_done: Optional[bool] = Query(None, description="фильтр по статусу выполнения"),
    priority: Optional[int] = Query(None, description="фильтр по приоритету"),
    due_before: Optional[str] = Query(None, description="задачи до определенной даты"),
    due_after: Optional[str] = Query(None, description="задачи после определенной даты"),
    sort: str = Query("created_at", description="поле для сортировки"),
    order: Optional[str] = Query("asc", description="порядок сортировки: asc или desc"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    with Session(engine) as session:
        stmt = select(Task)

        #фильтры
        if q:
            ql = f"%{q.lower()}%"
            stmt = stmt.where((Task.title.ilike(ql) | Task.details.ilike(ql)))
        if is_done is not None:
            stmt = stmt.where(Task.is_done == is_done)

        if priority is not None:
            stmt = stmt.where(Task.priority == priority)

        if due_before:
            stmt = stmt.where(Task.due_date <= due_before)

        if due_after:
            stmt = stmt.where(Task.due_date >= due_after)

        #сортировка
        sort_column = getattr(Task, sort)
        if order == "desc":
            sort_column = sort_column.desc()
        stmt = stmt.order_by(sort_column)

        stmt = stmt.offset(offset).limit(limit)
        tasks = session.scalars(stmt).all()

        return [task.to_dict() for task in tasks]

@app.get("/tasks/{task_id}")
def get_task(task_id: int = Path(ge=1)):
    with Session(engine) as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(404, "Задача не нашлась")
        return task.to_dict()

@app.post("/tasks", status_code=status.HTTP_201_CREATED)
def create_task(payload: Dict[str, Any]):
    validate_task(payload)  # Теперь эта функция работает правильно

    now = datetime.datetime.now().isoformat()
    task = Task(
        title=payload["title"].strip(),
        details=payload.get("details"),
        is_done=payload.get("is_done", False),
        priority=payload.get("priority", 1),
        due_date=payload.get("due_date"),
        created_at=now,
        updated_at=None
    )

    with Session(engine) as session:
        session.add(task)
        session.commit()
        session.refresh(task)

    return task.to_dict()

@app.put("/tasks/{task_id}")
def update_task(task_id: int, payload: Dict[str, Any]):
    with Session(engine) as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(404, "Задача не нашлась")

        # мердж и валидация
        merged = task.to_dict() | payload
        validate_task(merged)

        task.title = merged["title"].strip()
        task.details = merged["details"]
        task.is_done = merged["is_done"]
        task.priority = merged["priority"]
        task.due_date = merged["due_date"]
        task.updated_at = datetime.datetime.now().isoformat()

        session.commit()
        session.refresh(task)

    return task.to_dict()

@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int = Path(ge=1)):
    with Session(engine) as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(404, "Задача не нашлась")
        session.delete(task)
        session.commit()

    return None