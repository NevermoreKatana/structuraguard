# ADR 0043 — преобразование типов при исполнении ParsePlan

Статус: принято для M16 G по требованию автоматического SDK ingest с LLM.

Semantic type в ParseField ранее был только metadata. Это не позволяло записать
CSV `true/false` в boolean column через публичный orchestrator: M11 видел string.
Ручная подмена NormalizedData нарушила бы fingerprints и проверку provenance.

Выбран opt-in `ParsePlanOptions.normalize_semantic_types`. Существующий M12
registry выполняет ограниченные scalar conversions для объявленного типа при
выборке значения. Policy входит в validation fingerprint. M5 validator и
executor, затем M12 physical replay повторяют одно и то же преобразование.
Raw value/selection/origins сохраняются, фактические преобразования отражены
в trace. Отказ или неоднозначность normalizer останавливают план до записи.

Default false сохраняет существующее поведение. Нельзя менять уже выданный
normalized snapshot. LLM выбирает только semantic type из grammar и не получает
прав генерировать Python, SQL, callbacks или произвольный normalizer.

M13 раньше принимал только copy-only snapshot. Новый необязательный
`DryRunRequest.parse_evidence: ParseReplayEvidence` содержит physical batches,
ValidatedParsePlan, execution context и ParsePlanOptions. Loader самостоятельно
повторяет provenance validation, проверяет fingerprint плана, каждое значение
и EOF manifest. Только после этого допускает преобразования и text span traces.
Orchestrator передаёт evidence автоматически; standalone callers должны
предоставить его явно. Старый запрос без evidence сохраняет прежнюю семантику.

Для полного auto M10 получает отдельную opt-in настройку
`SemanticMappingOptions.allow_generic_name_resolution` (default false).
GENERIC_NAME_ONLY снимается только для совместимого выбранного кандидата при
SEMANTIC_MATCH/ENTITY_CONTEXT и model score ≥ 0.75. Это доверенная политика приложения,
а не доказательство семантической правильности. Остальные blockers, ambiguity,
security penalties, полный assignment и SDK thresholds сохраняются. CLI
применяет такую политику к явно настроенному списку целевых таблиц.
