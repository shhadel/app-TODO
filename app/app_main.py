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
from pydantic import BaseModel, Field, field_validator, ConfigDict
from datetime import datetime

DATABASE_URL = "sqlite:///lab.db"
engine = create_engine(DATABASE_URL, echo=False, future=True)
Base = declarative_base()

templates = Jinja2Templates(directory="templates")


# Pydantic модели для валидации данных

class TaskBase(BaseModel):
    """Базовая модель задачи с общими полями"""
    title: str = Field(..., min_length=3, max_length=200, description="Название задачи")
    details: Optional[str] = Field(None, max_length=1000, description="Подробное описание")
    priority: int = Field(1, ge=1, le=3, description="Приоритет (1-3)")
    due_date: Optional[str] = Field(None, description="Срок выполнения в формате ISO 8601")

    @field_validator('due_date')
    @classmethod
    def validate_due_date(cls, v):
        if v is not None:
            try:
                # Пробуем преобразовать строку в datetime
                datetime.fromisoformat(v.replace('Z', '+00:00'))
            except ValueError:
                raise ValueError('Некорректный формат даты. Используйте ISO 8601')
        return v


class TaskCreate(TaskBase):
    """Модель для создания новой задачи"""
    is_done: bool = Field(False, description="Статус выполнения")


class TaskUpdate(BaseModel):
    """Модель для обновления задачи (все поля опциональны)"""
    title: Optional[str] = Field(None, min_length=3, max_length=200)
    details: Optional[str] = Field(None, max_length=1000)
    is_done: Optional[bool] = None
    priority: Optional[int] = Field(None, ge=1, le=3)
    due_date: Optional[str] = Field(None)

    @field_validator('due_date')
    @classmethod
    def validate_due_date(cls, v):
        if v is not None:
            try:
                datetime.fromisoformat(v.replace('Z', '+00:00'))
            except ValueError:
                raise ValueError('Некорректный формат даты. Используйте ISO 8601')
        return v


class TaskResponse(BaseModel):
    """Модель для ответа API (чтение данных)"""
    model_config = ConfigDict(from_attributes=True)  # Позволяет создавать из SQLAlchemy объектов

    id: int
    title: str
    details: Optional[str]
    is_done: bool
    priority: int
    due_date: Optional[str]
    created_at: str
    updated_at: Optional[str]


# SQLAlchemy модель (остаётся без изменений)
class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String, nullable=False)
    details: Mapped[str] = mapped_column(String, nullable=True)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default=1)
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


# Убираем старую функцию validate_task, так как её заменяют Pydantic модели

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
    # Используем Pydantic модель для валидации
    task_data = TaskCreate(
        title=title,
        details=details,
        priority=priority,
        due_date=due_date,
        is_done=False
    )

    now = datetime.now().isoformat()
    task = Task(
        title=task_data.title.strip(),
        details=task_data.details,
        is_done=task_data.is_done,
        priority=task_data.priority,
        due_date=task_data.due_date,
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
            task.updated_at = datetime.now().isoformat()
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


@app.get("/tasks", response_model=List[TaskResponse])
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

        # фильтры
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

        # сортировка
        sort_column = getattr(Task, sort)
        if order == "desc":
            sort_column = sort_column.desc()
        stmt = stmt.order_by(sort_column)

        stmt = stmt.offset(offset).limit(limit)
        tasks = session.scalars(stmt).all()

        return tasks  # Pydantic автоматически преобразует через response_model


@app.get("/tasks/{task_id}", response_model=TaskResponse)
def get_task(task_id: int = Path(ge=1)):
    with Session(engine) as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(404, "Задача не нашлась")
        return task


@app.post("/tasks", status_code=status.HTTP_201_CREATED, response_model=TaskResponse)
def create_task(payload: TaskCreate):
    """Создание задачи через API с Pydantic валидацией"""

    now = datetime.now().isoformat()
    task = Task(
        title=payload.title.strip(),
        details=payload.details,
        is_done=payload.is_done,
        priority=payload.priority,
        due_date=payload.due_date,
        created_at=now,
        updated_at=None
    )

    with Session(engine) as session:
        session.add(task)
        session.commit()
        session.refresh(task)

    return task


@app.put("/tasks/{task_id}", response_model=TaskResponse)
def update_task(task_id: int, payload: TaskUpdate):
    """Обновление задачи через API с Pydantic валидацией"""
    with Session(engine) as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(404, "Задача не нашлась")

        # Обновляем только те поля, которые переданы в payload
        update_data = payload.model_dump(exclude_unset=True)

        for field, value in update_data.items():
            if value is not None:  # Позволяет очистить поле, если передано None
                setattr(task, field, value)
            elif field in ["details", "due_date"]:  # Поля, которые можно очистить
                setattr(task, field, None)

        task.updated_at = datetime.now().isoformat()
        session.commit()
        session.refresh(task)

    return task


@app.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int = Path(ge=1)):
    with Session(engine) as session:
        task = session.get(Task, task_id)
        if not task:
            raise HTTPException(404, "Задача не нашлась")
        session.delete(task)
        session.commit()

    return None