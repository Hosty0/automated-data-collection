# Лабораторная работа № 6  
## Хранение, очистка и структурирование собранных данных

**Вариант:** 3 — Цитаты и авторы  
**Источники:** HTML (quotes.toscrape.com, Scrapy lab5) + API (dummyjson.com/quotes)   

---

### 1. Цель и источники

Построен трёхслойный конвейер raw → clean → mart для цитат.  
Объединены два источника разной природы:

| Источник | Тип | Записей (raw) | Особенности |
|----------|-----|---------------|-------------|
| quotes.toscrape.com | HTML (Scrapy) | 124 | quote, author, tags, birth date/location, bio, author_url |
| dummyjson.com/quotes | REST API (JSON) | 302 | quote, author, api_id; тегов и био нет |

Служебные поля (`_source`, `_source_url`, `_collected_at` UTC ISO 8601, `_parser_version`, `_status`). Для HTML сохранены поля для возможности перепарсинга без повторного обращения к сайту. Пересборка clean из raw реализована в `src/rebuild.py` / `src/clean.py`.

Синтетически «испорчено» ~8 % записей (пропуски обязательных полей, дубли, неразрывные пробелы, zero-width, пустые теги) для демонстрации очистки и контракта.

---

### 2. Слой raw

- Формат: JSON Lines, только дозапись.  
- Каталог: `raw/quotes_html.jsonl`, `raw/quotes_api.jsonl`.  
- Неизменяемость: повторный запуск `clean.py` / `rebuild.py` не трогает raw.

---

### 3. Сравнение форматов

Набор записей (с искусственным полем даты и строкой с ведущим нулём) сохранён в CSV / JSONL / Parquet.

| format  | size_bytes | full_read_s | cols_read_s |
|---------|------------|-------------|-------------|
| CSV     | 59038      | ~0.004      | ~0.002      |
| JSONL   | 114455     | ~0.020      | ~0.010      |
| Parquet | 31844      | ~0.005      | ~0.002      |

**Вывод:**  
- **raw** — JSON Lines (человекочитаемость, дозапись, схема на уровне записи).  
- **clean / mart** — Parquet (компактность, сохранение типов, колоночное чтение, партиционирование).  
CSV непригоден как основное хранилище из-за потери типов и ведущих нулей.

---

### 4. Протокол очистки (6 шагов)

| step                        | rows_before | rows_after | removed | note |
|-----------------------------|-------------|------------|---------|------|
| 1. Нормализация текста      | 426         | 426        | 0       | NFKC, \xa0/zero-width, collapse spaces, tags lower+unique |
| 2. Бизнес-ключ              | 426         | 426        | 0       | slug(author)_sha256(author\|quote) |
| 3. Типизация                | 426         | 426        | 0       | nullable, api_id→Int64 |
| 4. Пропуски                 | 426         | 415        | 11      | обязательные quote/author/business_key → reject |
| 5. Дубликаты                | 415         | 345        | 70      | по business_key, keep newest |
| 6. Бизнес-правила           | 345         | 345        | 0       |более 5 правил (длина, буквы, known source, формат ключа…) |

Итого clean: **345** записей. Отбраковки — `clean/rejects.jsonl` (причина + step).

---

### 5. Контракт данных (pydantic)

Модель `QuoteContract`:  
- обязательные поля, `min_length` / `max_length`,  
- ≥2 `field_validator` (quote must contain letters; author not digits-only; tags normalized; business_key format; collected_at ISO),  
- `model_validator` (согласованность api_id и source, quote≠author, status 2xx).

Демонстрация на заведомо битых записях (`clean/contract_demo.csv`):

| check                     | result   | error (кратко) |
|---------------------------|----------|----------------|
| missing quote             | REJECTED | min_length 10 |
| quote no letters          | REJECTED | must contain letter |
| bad business_key format   | REJECTED | must be slug_hex16 |
| api_id with wrong source  | REJECTED | api_id vs source |
| quote == author           | REJECTED | must differ |
| status not 2xx            | REJECTED | must be 2xx |

---

### 6. Схема БД и загрузка

Файл: `db/schema.sql` (SQLite).

- PK = `business_key`.  
- NOT NULL на quote/author/source/collected_at/updated_at.  
- CHECK (length(quote) ≥ 10, length(author) ≥ 2).  
- Индексы: author, source, collected_at.  
- Таблица `rejects`, нормализованные `tags` + `quote_tags`.  
- История: **SCD Type 2** (`quotes_history` с `valid_from` / `valid_to` / `is_current`).

**Три прогона (идемпотентность):**

| Run | inserted | updated | unchanged | quotes | history |
|-----|----------|---------|-----------|--------|---------|
| 1   | 345      | 0       | 0         | 345    | 345     |
| 2 (те же данные) | 0 | 0 | 345 | 345 | 345 |
| 3 (2 записи изменены) | 0 | 2 | 343 | 345 | 347 |

`updated_at` меняется только при реальном изменении значений. История фиксирует новую версию и закрывает предыдущую.

**Ограничения БД:**  
- CHECK length(quote) - rejected.  
- UNIQUE/PK business_key - rejected.

---

### 7. Метрики качества и светофор

| metric                    | value  | green | yellow | status  |
|---------------------------|--------|-------|--------|---------|
| completeness_required     | 1.00   | 0.99  | 0.95   | green   |
| completeness_optional     | 0.32   | 0.40  | 0.20   | yellow  |
| uniqueness_key            | 1.00   | 1.00  | 0.99   | green   |
| validity_rate             | 0.81   | 0.85  | 0.70   | yellow  |
| rejection_rate            | 0.19   | 0.15  | 0.30   | yellow  |
| html_author_url_presence  | 1.00   | 0.90  | 0.70   | green   |
| freshness_hours           | ~0.03  | 24    | 168    | green   |
| volume_stability          | 1.00   | 0.80  | 0.50   | green   |

**Вердикт: YELLOW** (ожидаемо: API-источник не содержит bio/tags/URL автора → низкая optional completeness; часть записей отбракована намеренно).  
Функция `assert_can_load_mart` прерывает загрузку только при RED.

---

### 8. Слой mart

- **Представления:**  
  - `mart/views/by_author.parquet` — топ авторов по числу цитат;  
  - `mart/views/by_tag.parquet` — частота тегов;  
  - `mart/views/by_source.parquet` — объём и средняя длина по источнику.  
- **Партиционирование:** `mart/snapshots/dt=YYYY-MM-DD/part.parquet` (чтение одной партиции — обычный `read_parquet` по пути).  
- **Графики:** `top_authors_tags.png`, `by_source.png`, `quote_length_dist.png`.

---

### 9. No-code vs код

| Этап пайплайна              | В коде                          | В no-code (n8n)                          | Что не удалось / сложно |
|-----------------------------|---------------------------------|------------------------------------------|-------------------------|
| Нормализация 3+ полей       | clean.py step1                  | Set / Code / Formatter                   | - |
| Дедупликация                | step5 по business_key           | Remove Duplicates                        | - |
| Разделение valid/invalid    | rejects.jsonl + step4/6         | IF / Filter → отдельный лист/таблица     | - |
| Upsert по ключу             | ON CONFLICT + условие изменения | Postgres node Upsert                     | Точный «update only if changed» + SCD2 |
| История изменений (SCD2)    | quotes_history                  | -                                        | **нереализуемо** без кода |
| Контракт + валидаторы       | pydantic                        | -                                        | **нереализуемо** |
| Светофор + прерывание       | quality.py                      | IF + Stop-and-Error                      | Детальные пороги и 7 метрик |
| Партиции Parquet            | pyarrow                         | -                                        | **нереализуемо** |

Слой качества (контракт, SCD2, идемпотентный UPSERT с историей, метрики со светофором) практически не переносится в no-code.

---

### 10. Правовой раздел

- **Состав данных:** публичные цитаты и метаданные авторов с учебных/демо-сайтов (quotes.toscrape.com, dummyjson.com).  
- **Персональные данные:** отсутствуют (нет ФИО реальных пользователей, телефонов, email, cookies и т.п.). Биографии авторов - общедоступная информация.  
- **Место и срок хранения:** локальный репозиторий. 
- **Правовое основание:** обработка в учебных целях. Источники разрешают сбор в образовательных сценариях (robots.txt / публичный API).  
- **152-ФЗ / GDPR:** Собираются только необходимые поля. Сырой слой неизменяем. Отбракованные записи хранятся отдельно с причиной.

---
