# Итоговый проект: NHL
Конфигурация B: Python - сбор и качество, n8n - запуск по расписанию

## Запуск (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:PIPELINE_CONTACT = 'Ваш EMAIL'
python -m src.run_pipeline --mode incremental
python -m src.run_pipeline --mode incremental
python -m src.run_pipeline --mode refresh
python -m src.run_pipeline --fail
jupyter notebook analysis.ipynb
```
По умолчанию выбран один сезон 2011/2012
Watermark фиксирует последний успешно опубликованный сезон
Расширение диапазона в config приводит к загрузке недостающих клубных сезонов. Для расширения периода измените start_year и end_year.

## n8n
`uvicorn src.service:app --host 0.0.0.0 --port 8000`. Импортируйте nocode/workflow.json, укажите доступный из n8n адрес сервиса
