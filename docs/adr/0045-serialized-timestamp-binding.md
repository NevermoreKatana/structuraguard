# ADR 0045 — строгая привязка сериализованных timestamps

Статус: принято для исправления импорта JSON/syslog в существующий TIMESTAMP.

JSON не содержит native datetime. После принятого семантического сопоставления
полная ISO timestamp-строка должна проходить повторную проверку SQL-типа.
Признак совместимости не выбирает смысл колонки и не разрешает произвольный cast.

Общий bounded recognizer принимает полную ISO дату и время с секундами и не более
шести знаков дробной части. Дата без времени, текст, неверная дата, неизвестная
зона `-00:00`, ошибочный offset и выход за диапазон UTC отклоняются.

Для TIMESTAMPTZ необходим явный offset; значение связывается с DateTimeScalar UTC.
Для TIMESTAMP WITHOUT TIME ZONE допустимы локальное wall time без зоны и явно
нулевой offset. Часы не сдвигаются, ненулевой offset без отдельной политики
отклоняется. Native DateTimeScalar не получает нового разрешения терять timezone.

Беззонная сериализация имеет единый StringScalar с ISO форматом и шестью знаками
microseconds. Внутренние ключи UNIQUE/FK, read-only predicates и writer используют
одну привязку. Только на границе параметров SQL возникает Python naive datetime;
normalized snapshot, raw values, provenance и DateTimeScalar contract сохраняются.

Поддержаны только известные builtin native types с default temporal precision.
`timestamp(n)` остаётся неподтверждённым: существующий каталог не моделирует
temporal precision достаточно для проверки округления и совпадения ключей.
Новых dependencies, SQL-возможностей модели и DB privileges нет.
