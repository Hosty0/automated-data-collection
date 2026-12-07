
# No-code workflow (n8n) — описание

Перед запуском, необходимо указать свои директории и информацию о бд postgresql

1. **Read Binary File / HTTP Request** — чтение subset CSV или JSONL (≥30 записей).
2. **Set / Code** — нормализация 3+ полей (trim, lower tags, ISO date).
3. **Remove Duplicates** — по business_key / (author + quote).
4. **IF / Filter** — разделение валидных / невалидных (длина quote ≥10, author ≥2).
5. **Postgres / SQLite node** — Upsert по business_key (ON CONFLICT DO UPDATE).
   *В бесплатном облачном n8n узел Postgres доступен; полный Upsert с условием «обновлять только при изменении» требует Code-ноды или stored procedure — это одна из сложностей.*
6. **Schedule Trigger** — ежедневный запуск.

Что реализовать в no-code **не удалось / сложно**:
- полноценный SCD2 с закрытием valid_to предыдущей версии;
- pydantic-уровень валидаторов и model_validator;
- точный протокол «до/после» по каждому из 6 шагов очистки;
- прерывание пайплайна по «красному» светофору с детальной причиной;
- партиционированные Parquet-снапшоты.
