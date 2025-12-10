import pytest
from fastapi.testclient import TestClient
from datetime import datetime, timedelta
from app.app_main import app, Task, engine, Base
from sqlalchemy.orm import Session
import json

@pytest.fixture
def client():
    return TestClient(app)


#очистка БД перед тестом
@pytest.fixture(autouse=True)
def cleanup_db():
    Base.metadata.create_all(bind=engine)

    with Session(engine) as session:
        session.query(Task).delete()
        session.commit()

    yield

    with Session(engine) as session:
        session.query(Task).delete()
        session.commit()


# создание задачи
@pytest.fixture
def sample_task(client):
    task_data = {
        "title": "Тестовая задача",
        "details": "Описание тестовой задачи",
        "priority": 2,
        "due_date": (datetime.now() + timedelta(days=7)).isoformat()
    }
    response = client.post("/tasks", json=task_data)
    return response.json()


# /health
def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert data["status"] == "ok"


# POST /tasks
class TestCreateTask:
    def test_create_task_success(self, client):
        task_data = {
            "title": "Новая задача",
            "details": "Подробное описание",
            "priority": 1,
            "due_date": "2024-12-31T23:59:59"
        }

        response = client.post("/tasks", json=task_data)

        assert response.status_code == 201
        data = response.json()
        assert "id" in data
        assert data["title"] == task_data["title"]
        assert data["priority"] == task_data["priority"]
        assert data["is_done"] is False # по умолчанию
        assert "created_at" in data

    def test_create_task_minimal(self, client):
        task_data = {"title": "Минимальная задача"}

        response = client.post("/tasks", json=task_data)

        assert response.status_code == 201
        data = response.json()
        assert data["title"] == "Минимальная задача"
        assert data["priority"] == 1  # по умолчанию
        assert data["is_done"] is False
        assert data["details"] is None

    def test_create_task_validation_error(self, client):
        response = client.post("/tasks", json={"title": "ab"}) # короткое название
        assert response.status_code == 422  # 422 при ошибках валидации

        # priority неверное
        response = client.post("/tasks", json={
            "title": "Задача",
            "priority": 5
        })
        assert response.status_code == 422

        # дата некорректна
        response = client.post("/tasks", json={
            "title": "Задача",
            "due_date": "неправильная-дата"
        })
        assert response.status_code == 422


# GET /tasks
class TestGetTasks:
    def test_get_tasks_empty(self, client):
        response = client.get("/tasks")
        assert response.status_code == 200
        assert response.json() == []

    def test_get_tasks_with_data(self, client, sample_task):
        response = client.get("/tasks")

        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["title"] == "Тестовая задача"

    def test_filter_by_status(self, client):
        client.post("/tasks", json={"title": "Выполненная задача", "is_done": True})
        client.post("/tasks", json={"title": "Невыполненная задача", "is_done": False})

        # выполненные (фильтр)
        response = client.get("/tasks?is_done=true")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 1
        assert data[0]["title"] == "Выполненная задача"

        # невыполненные (фильтр)
        response = client.get("/tasks?is_done=false")
        assert len(response.json()) == 1
        assert response.json()[0]["title"] == "Невыполненная задача"

    def test_filter_by_priority(self, client):
        client.post("/tasks", json={"title": "Высокий приоритет", "priority": 1})
        client.post("/tasks", json={"title": "Средний приоритет", "priority": 2})

        response = client.get("/tasks?priority=1")
        data = response.json()
        assert len(data) == 1
        assert data[0]["priority"] == 1

    def test_search_by_query(self, client):
        client.post("/tasks", json={
            "title": "Купить молоко",
            "details": "2.5%"
        })
        client.post("/tasks", json={
            "title": "Подготовить пересказ",
            "details": "На выбранную тему по английскому"
        })

        response = client.get("/tasks?q=пересказ")
        data = response.json()
        assert len(data) == 1
        assert "пересказ" in data[0]["title"].lower() or "пересказ" in (data[0]["details"] or "").lower()

    def test_sorting(self, client):
        from datetime import datetime, timedelta
        now = datetime.now()
        client.post("/tasks", json={
            "title": "Старая задача",
            "created_at": (now - timedelta(days=2)).isoformat()
        })
        client.post("/tasks", json={
            "title": "Новая задача",
            "created_at": now.isoformat()
        })
        response = client.get("/tasks?sort=created_at&order=desc")
        data = response.json()
        assert len(data) == 2


# GET /tasks/{id}
class TestGetSingleTask:
    def test_get_existing_task(self, client, sample_task):
        task_id = sample_task["id"]
        response = client.get(f"/tasks/{task_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == task_id
        assert data["title"] == sample_task["title"]

    def test_get_nonexistent_task(self, client):
        response = client.get("/tasks/999999")

        assert response.status_code == 404

    def test_invalid_task_id(self, client):
        response = client.get("/tasks/abc")

        assert response.status_code == 422


# PUT /tasks/{id}
class TestUpdateTask:
    def test_partial_update(self, client, sample_task):
        task_id = sample_task["id"]
        update_data = {
            "title": "Новое название",
            "is_done": True,
            "priority": 3
        }
        response = client.put(f"/tasks/{task_id}", json=update_data)

        assert response.status_code == 200
        data = response.json()
        assert data["title"] == "Новое название"
        assert data["is_done"] is True
        assert data["priority"] == 3
        assert data["updated_at"] is not None

    def test_update_nonexistent_task(self, client):
        response = client.put("/tasks/999999", json={"title": "New name"})

        assert response.status_code == 404

    def test_validation_error_on_update(self, client, sample_task):
        task_id = sample_task["id"]

        response = client.put(f"/tasks/{task_id}", json={"priority": 10})
        assert response.status_code == 422


# DELETE /tasks/{id}
class TestDeleteTask:
    def test_delete_existing_task(self, client, sample_task):
        task_id = sample_task["id"]

        response = client.delete(f"/tasks/{task_id}")
        assert response.status_code == 204

        response = client.get(f"/tasks/{task_id}")
        assert response.status_code == 404

    def test_delete_nonexistent_task(self, client):
        response = client.delete("/tasks/999999")

        assert response.status_code == 404

if __name__ == "__main__":
    pytest.main([__file__, "-v"])