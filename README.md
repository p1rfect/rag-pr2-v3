# Поиск по корпоративным регламентам

Практическая работа № 2, вариант 3. Баланов Артём Дмитриевич, Бивт-24-АЭ-2.

В комплекте три учебных документа, их поисковый индекс и четыре контрольных вопроса. Стенд показывает, какой фрагмент увидит сотрудник и на что можно сослаться в ответе.

[Отчёт и результаты проверки](отчет.md) · [Схема](architecture.png) · [Исходник draw.io](architecture.drawio)

```bash
docker compose up -d --wait
docker compose exec -T db psql -X -v ON_ERROR_STOP=1 -U student -d regulations -f /demo/check.sql
docker compose down
```
