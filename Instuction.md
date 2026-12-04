# Как это всё запустить:

## Требуется правильная база в postgreSQL
Ее нужно создать, указав правильное название - mini_paas_db
И указать пароль от пользователя в .env файле с указанием правильного адреса:
DATABASE_URL=postgresql://postgres:{пароль}@localhost:5432/mini_paas_db?sslmode=disable
(работает для пользователя с ником postgres)
Иначе не будет работать связь с базой вообще.

А потом к базе применить файлы schema.sql и users.sql, 
например через консоль psql или через отдельный терминал SQL Shell, переключившись через \c и применить командой \i 'путь'

## Запускать из разных терминалов:

## Запустить minikube (отдельно или вместе с docker desktop)
minikube start
minikube dashboard

## Запустить API сервер через uvicorn
Из папки mini-paas:
 
uvicorn api.main:app --reload --port 8000

## Запустить worker
Связать worker и api:
$env:API_EVENTS_URL = "http://localhost:8000/internal/events"

Из папки mini-paas:
python -m worker.main

## Запустить Angular приложение
Из папки frontend (вроде как):
ng serve