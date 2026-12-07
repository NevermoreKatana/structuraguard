# M16 G — полный автоматический импорт с локальной LLM

Требование: CLI `./demo FILE --auto` выполняет SDK semantic parsing с LLM,
read-only inspection БД, LLM mapping, независимую validation и транзакционный
import без stdin. Архив не подменяет этот сценарий и выбирается явно.

1. SDK: добавить opt-in преобразование semantic types через существующие M12
   normalizers в ParsePlan execution. Validator и provenance replay используют
   одну bound policy; raw/source coordinates сохраняются. Проверить CSV boolean,
   numbers, отказ потерь/неоднозначности и неизменность default поведения.
2. SDK: разрешить настройку существующих M10 options через SDKDependencies;
   `llm_first` вызывает mapping LLM и при полном deterministic draft. Применять
   только полный validated assignment. Отдельная opt-in policy разрешает
   GENERIC_NAME_ONLY при совместимом типе, выбранном SEMANTIC_MATCH/ENTITY_CONTEXT ≥ 0.75;
   остальные blockers, thresholds и ambiguity остаются обязательными.
   M13 принимает conversion/span traces только после независимого physical
   replay по bound ParseReplayEvidence; без evidence сохраняет copy-only guard.
3. Demo: local provider для structure/document/mapping purposes. Шлюз принимает
   только зарегистрированные SDK schemas и проверяет native output; убрать
   принудительное review в новом auto contract. Tests с fake transport до
   реального Ollama; credentials не включать в prompts, task payload и logs.
4. CLI: auto + LLM по умолчанию; явные review/deterministic/archive режимы.
   Отдельная прикладная demo schema (enabled boolean, name text) создаётся
   явным bootstrap. Дедупликация запуска обеспечивается durable CLI receipt.
   Generated UNIQUE/PK без исходного ключа пока считаются SDK unverified;
   автоматический режим этот guard не обходит.
   Текущие таблицы/записи сохраняются. Печатать исходные records/fields/values,
   факт и purpose LLM calls, mapping, validation, load и provenance.
5. Собрать новый SDK wheel, установить в Demo через package manager, проверить
   отсутствие source mounts. E2E CSV/TXT/MD/JSON/XML/HTML и другие parsers:
   dry run, live import, duplicate, no stdin, реальные LLM calls. Fake provider
   покрывает обычный test suite; real Ollama — отдельная локальная acceptance.

Неизвестный/невалидный ответ, несовместимая целевая схема и неизвестный COMMIT
дают диагностический отказ без вопросов и без повторной DML. Автоматический
режим не означает разрешение писать выдуманные значения или выполнять SQL LLM.

Проверки SDK: lint, mypy, test, test-integration, test-security, docs, test-build.
Demo: соответствующие gates CLI/worker/API и локальный Compose/Ollama smoke.
