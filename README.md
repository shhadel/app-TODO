# собрать образ
```docker build -t todo-app:1.0 .```

# запустить контейнер
```docker run -d --name my-todo-app -p 8000:8000 todo-app:1.0```

# остановить контейнер
```docker stop my-todo-app```

# запустить тесты
```pip install -r requirements.txt```
```python -m pytest tests/ -v```