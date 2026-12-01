# chat2ctx

[English](#english) | [Русский](#русский)

---

## Русский

Пет-проект: локальный CLI, который конвертирует выгрузки данных ChatGPT, Claude и Grok в Markdown и проверяет их на чувствительные данные перед тем, как ими делиться.

Личный инструмент: сделан с помощью нейросети (Claude), проверен тестами на синтетических данных.

**Что делает:**
- `convert`: одна выгрузка превращается в папку md-файлов, по одному на чат (`YYYY-MM-DD_название_id.md`, реплики `**user:**` / `**assistant:**`).
- `scan`: ищет email, телефоны, номера карт, крипто-адреса, API-ключи, возможные сид-фразы и ваши ключевые слова. Выводит только замаскированные находки, возвращает код 1, если что-то найдено.

**Стек:** Python 3.10+ (только стандартная библиотека), pytest, ruff, GitHub Actions, Docker.

**Запуск:**
```bash
pip install -e .
chat2ctx convert claude sample/claude -o out/claude
chat2ctx scan out/ --keywords sample/keywords.txt
```
Источники: `chatgpt` (папка с `conversations-*.json`), `claude` (`conversations.json`), `grok` (`prod-grok-backend.json` или папка выгрузки). Проверка перед пушем: `chat2ctx scan . --exclude tests --exclude sample`.

Ключевые слова ищутся как целые слова (`--substring` включает поиск внутри слов). `--summary` печатает только счётчики по типам находок.

Пример вывода `scan`:
```
out/claude/2026-01-02_chat_bbbbbbbb.md:12  email  bo...rg (len 15)
out/claude/2026-01-02_chat_bbbbbbbb.md:30  card_number  41...11 (len 19)
findings: 2
```

**Что ломалось и как починено:**
1. ChatGPT хранит чат деревом, перегенерированные ответы попадали в вывод. Теперь идём от `current_node` к корню и берём одну ветку.
2. У Claude поле `text` бывает пустым. Добавлен запасной вариант из текстовых блоков `content`, служебные блоки игнорируются.
3. У Grok порядок сообщений в файле не по времени. Добавлена сортировка по временной метке.
4. Самопроверка находила фейковые данные в тестах. Добавлен флаг `--exclude`.
5. Правило `conversations*.json` в `.gitignore` прятало тестовые данные. Добавлено исключение для `sample/`.

**Ограничения:** форматы выгрузок не документированы и могут измениться; вложения и картинки игнорируются; `scan` работает на регулярках и эвристике, даёт ложные срабатывания и пропускает часть данных, результат нужно просматривать глазами. Не реализовано: `distill` (факты через локальную модель) и `build` (сборка контекстного файла).

**Лицензия:** MIT

---

## English

Pet project: a local CLI that converts ChatGPT, Claude and Grok data exports to Markdown and scans them for sensitive data before you share anything.

Personal tool: built with the help of an AI assistant (Claude), tested on synthetic data.

**What it does:**
- `convert`: turns an export into a folder of md files, one per chat (`YYYY-MM-DD_title_id.md`, turns as `**user:**` / `**assistant:**`).
- `scan`: looks for emails, phone numbers, card numbers, crypto addresses, API keys, possible seed phrases and your own keywords. Prints masked findings only and exits with code 1 if anything is found.

**Stack:** Python 3.10+ (standard library only), pytest, ruff, GitHub Actions, Docker.

**Usage:**
```bash
pip install -e .
chat2ctx convert claude sample/claude -o out/claude
chat2ctx scan out/ --keywords sample/keywords.txt
```
Sources: `chatgpt` (folder with `conversations-*.json`), `claude` (`conversations.json`), `grok` (`prod-grok-backend.json` or the export folder). Pre-push check: `chat2ctx scan . --exclude tests --exclude sample`.

Keywords match whole words (`--substring` enables matching inside words). `--summary` prints only counts per finding type.

Example `scan` output:
```
out/claude/2026-01-02_chat_bbbbbbbb.md:12  email  bo...rg (len 15)
out/claude/2026-01-02_chat_bbbbbbbb.md:30  card_number  41...11 (len 19)
findings: 2
```

**What broke & how it was fixed:**
1. ChatGPT stores a chat as a tree, regenerated answers leaked into the output. Now we walk from `current_node` up to the root and keep one branch.
2. Claude's `text` field can be empty. Added a fallback to the text blocks in `content`, service blocks are ignored.
3. Grok's message order in the file is not chronological. Added sorting by timestamp.
4. Self-scan flagged fake data in the tests. Added the `--exclude` flag.
5. A `conversations*.json` rule in `.gitignore` hid the test data. Added an exception for `sample/`.

**Limitations:** export formats are undocumented and may change; attachments and images are ignored; `scan` is regex and heuristics, so it has false positives and misses things, review the result yourself. Not implemented: `distill` (facts via a local model) and `build` (assembling a context file).

**License:** MIT
