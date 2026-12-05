# chat2ctx

Конвертация экспортов ChatGPT, Claude и Grok в Markdown. Проверка исходных файлов и результата на распространённые признаки чувствительных данных перед публикацией.

[English](#english) | [Русский](#русский)

---

## Русский

### Что это

**chat2ctx** — локальная CLI-утилита на Python для преобразования экспортов переписок ChatGPT, Claude и Grok в отдельные Markdown-файлы. Дополнительно она проверяет файлы и каталоги на распространённые шаблоны персональных данных и секретов.

Во время работы данные остаются на компьютере: утилита не отправляет экспорты во внешние сервисы и не требует runtime-зависимостей за пределами стандартной библиотеки Python.

Сканер использует эвристики и регулярные выражения. Это не DLP-система и не гарантия безопасности публикации. Всегда проверяйте результаты и сами файлы вручную.

### Возможности

- Конвертация экспортов ChatGPT, Claude и Grok: один Markdown-файл на один диалог.
- Для ChatGPT учитывается выбранная ветка диалога через `current_node`.
- Поддерживаются известные роли пользователя и ассистента; служебные сообщения игнорируются.
- Ответы Grok сортируются по поддерживаемым временным меткам.
- Проверка содержимого файлов, имён файлов и каталогов, включая пустые вложенные каталоги и имя корневого каталога.
- Поиск email, телефонных номеров, номеров карт с проверкой Luhn, некоторых криптоадресов, API-токенов, Bearer-токенов, JWT, заголовков приватных ключей, присваиваний секретов, возможных seed-фраз и пользовательских ключевых слов.
- Полное маскирование обнаруженных значений в терминальном и JSON-выводе. Сохраняется только длина значения.
- Пропуск распространённых кэш-каталогов и символических ссылок; бинарные файлы отмечаются как непроверенные.
- Ограничения размера входных файлов и глубины JSON, чтобы некорректные или чрезмерно большие данные не считались успешно обработанными.

### Стек

- Python 3.10+
- Стандартная библиотека Python во время выполнения
- pytest и Ruff для разработки
- GitHub Actions для CI
- Docker

### Требования

- Python 3.10 или новее.
- Для установки из исходников: pip.
- Docker — опционально, если удобнее запускать утилиту в контейнере.
- API-ключи и переменные окружения не требуются.

### Быстрый старт

Клонировать репозиторий и установить пакет в editable-режиме:

```bash
git clone https://github.com/danarieel/chat2ctx.git
cd chat2ctx
python -m pip install -e .
```

Конвертировать экспорт Claude, ChatGPT или Grok:

```bash
chat2ctx convert claude ./export/claude -o ./out/claude
chat2ctx convert chatgpt ./export/chatgpt -o ./out/chatgpt
chat2ctx convert grok ./export/grok -o ./out/grok
```

Проверить сгенерированные Markdown-файлы:

```bash
chat2ctx scan ./out --keywords ./sample/keywords.txt
```

Проверить репозиторий перед публикацией:

```bash
chat2ctx scan . --exclude tests --exclude sample --exclude .git
```

### Команды

#### Конвертация

```text
chat2ctx convert {chatgpt,claude,grok} INPUT --output OUTPUT
```

- `INPUT` — JSON-файл или каталог экспорта; точная поддерживаемая структура зависит от источника.
- `-o, --output` — обязательный каталог для результата.
- Для каждого диалога создаётся отдельный Markdown-файл.
- Пустые диалоги пропускаются.
- Существующие файлы не перезаписываются. Для новых файлов используются ограничительные права доступа на POSIX-системах.

#### Сканирование

```text
chat2ctx scan PATH [--keywords FILE] [--exclude NAME ...]
                  [--substring] [--summary | --json]
```

| Параметр | Описание |
|---|---|
| `PATH` | Файл или каталог для проверки |
| `--keywords FILE` | UTF-8-файл с пользовательскими ключевыми словами, по одному на строку |
| `--exclude NAME` | Пропустить файл или каталог с точным именем; параметр можно повторять |
| `--substring` | Искать ключевые слова внутри других слов; по умолчанию совпадение целиком |
| `--summary` | Вывести только количество находок каждого типа |
| `--json` | Вывести результаты в JSON |

`--summary` и `--json` взаимоисключающие. Параметр `--exclude` сопоставляет только точное имя файла или каталога на любой глубине. Это не glob-шаблон и не фильтр по относительному пути.

Ключевые слова нечувствительны к регистру. Пустые строки и строки, начинающиеся с `#`, игнорируются.

### Коды завершения

| Код | Значение |
|---|---|
| `0` | Находок нет |
| `1` | Обнаружена одна или несколько находок |
| `2` | Некорректный ввод, ошибка ввода-вывода или разбора данных (стандартное поведение argparse) |

### Поддерживаемые форматы экспортов

- **ChatGPT:** JSON-файл с произвольным именем либо каталог, содержащий один или несколько файлов `conversations*.json`.
- **Claude:** файл `conversations.json`, каталог с таким файлом или прямой путь к JSON-файлу.
- **Grok:** файл `prod-grok-backend.json`, прямой путь к JSON-файлу или каталог, в котором этот файл ищется рекурсивно. Если найдено несколько файлов, выбирается первый путь в отсортированном порядке.

Схемы экспортов не являются стабильными публичными API. При изменениях формата неподдерживаемые данные должны приводить к понятной ошибке; новые варианты следует закреплять синтетическими регрессионными фикстурами.

### Ограничения и безопасность

- Сканер ограничивает размер одного файла 10 MiB.
- Парсеры экспортов используют отдельный лимит 100 MiB на файл и отклоняют JSON с глубиной вложенности более 1 000 контейнеров.
- Файлы с байтом NUL в начальном блоке помечаются как `binary_skipped` и не сканируются как текст.
- Некорректный UTF-8 отклоняется, а не проверяется частично. Ошибки файловой системы передаются как ошибки сканирования.
- Сканер может пропускать секреты и выдавать ложные срабатывания. Он не анализирует изображения, вложения, зашифрованные файлы и сжатые архивы.
- Чистый результат не доказывает, что файл не содержит персональных или конфиденциальных данных.
- Имена файлов и пользовательские ключевые слова сами могут содержать чувствительную информацию.
- Не добавляйте в Git реальные экспорты переписок, сгенерированные диалоги, базы данных, архивы, учётные данные или приватные ключи.
- Каталог `sample/` предназначен только для синтетических тестовых данных.
- `.gitignore` — вспомогательная мера, а не граница безопасности. Проверяйте staged-файлы и историю Git перед публикацией.
- GitHub Actions запускает Gitleaks по полной истории checkout. Локальное сканирование не заменяет проверку истории.

### Разработка

Установить зависимости для разработки:

```bash
python -m pip install -e ".[dev]"
```

Запустить проверки:

```bash
python -m compileall -q src tests
ruff check .
python -m pytest -q
python -m pip wheel --no-deps --wheel-dir dist .
```

Команда `make check` выполняет компиляцию, lint, тесты и сканирование исходников репозитория. Сборку wheel она не выполняет.

CI проверяет Python 3.10, 3.12 и 3.13, а также сборку и запуск Docker-образа.

### Конфигурация

Переменные окружения, API-ключи и внешние сервисы не нужны. Пользовательские ключевые слова передаются через файл UTF-8 с одним термином на строку.

### Лицензия

MIT. См. [LICENSE](LICENSE).

---

## English

### Description

**chat2ctx** is a local Python CLI that converts ChatGPT, Claude, and Grok conversation exports into individual Markdown files. It can also scan files and directories for common patterns associated with personal data and secrets.

Data stays on the local machine: the tool does not upload exports to external services and has no runtime dependencies outside the Python standard library.

The scanner is heuristic and regex-based. It is not a DLP product and cannot guarantee that a file is safe to publish. Always review findings and the files themselves.

### Features

- Convert ChatGPT, Claude, and Grok exports into one Markdown file per conversation.
- Follow the selected ChatGPT conversation branch through `current_node`.
- Normalize known user and assistant roles; ignore service messages.
- Sort Grok responses by supported timestamps.
- Scan file contents, file names, directory names, empty nested directories, and the selected root directory name.
- Detect email addresses, phone numbers, Luhn-valid card numbers, selected crypto addresses, API tokens, Bearer tokens, JWTs, private-key headers, secret assignments, possible seed phrases, and custom keywords.
- Fully redact detected values in terminal and JSON output; only the detected value length is retained.
- Skip common cache directories and symbolic links; report binary files as uninspected.
- Apply input-size and JSON-nesting limits so malformed or oversized inputs are not silently treated as successfully processed.

### Stack

- Python 3.10+
- Python standard library at runtime
- pytest and Ruff for development
- GitHub Actions for CI
- Docker

### Requirements

- Python 3.10 or newer.
- pip for installation from source.
- Docker is optional if you prefer running the tool in a container.
- No API keys or environment variables are required.

### Quick Start

Clone the repository and install the package in editable mode:

```bash
git clone https://github.com/danarieel/chat2ctx.git
cd chat2ctx
python -m pip install -e .
```

Convert a Claude, ChatGPT, or Grok export:

```bash
chat2ctx convert claude ./export/claude -o ./out/claude
chat2ctx convert chatgpt ./export/chatgpt -o ./out/chatgpt
chat2ctx convert grok ./export/grok -o ./out/grok
```

Scan generated Markdown files:

```bash
chat2ctx scan ./out --keywords ./sample/keywords.txt
```

Scan the repository before publishing:

```bash
chat2ctx scan . --exclude tests --exclude sample --exclude .git
```

### Commands

#### Convert

```text
chat2ctx convert {chatgpt,claude,grok} INPUT --output OUTPUT
```

- `INPUT` is an export JSON file or directory; the exact supported layout depends on the source.
- `-o, --output` is the required output directory.
- A separate Markdown file is created for each conversation.
- Empty conversations are skipped.
- Existing files are not overwritten. New output files use restrictive permissions on POSIX systems.

#### Scan

```text
chat2ctx scan PATH [--keywords FILE] [--exclude NAME ...]
                  [--substring] [--summary | --json]
```

| Option | Description |
|---|---|
| `PATH` | File or directory to scan |
| `--keywords FILE` | UTF-8 file containing one custom keyword per line |
| `--exclude NAME` | Skip a file or directory with this exact name; repeatable |
| `--substring` | Match keywords inside words; whole-word matching is the default |
| `--summary` | Print counts per finding type only |
| `--json` | Print findings as JSON |

`--summary` and `--json` are mutually exclusive. `--exclude` matches an exact file or directory name at any depth. It is not a glob pattern or a relative-path filter.

Keywords are case-insensitive. Blank lines and lines beginning with `#` are ignored.

### Exit Codes

| Code | Meaning |
|---|---|
| `0` | No findings |
| `1` | One or more findings detected |
| `2` | Invalid input or an I/O/parse error (argparse standard behavior) |

### Supported Export Layouts

- **ChatGPT:** a JSON file with any filename, or a directory containing one or more `conversations*.json` files.
- **Claude:** `conversations.json`, its containing directory, or a direct JSON file path.
- **Grok:** `prod-grok-backend.json`, a direct JSON file path, or a directory searched recursively for that filename. If multiple matches exist, the first path in sorted order is selected.

Export schemas are not stable public APIs. Unsupported schema changes should fail clearly and be covered by synthetic regression fixtures.

### Limitations and Security

- The scanner has a 10 MiB per-file limit.
- Export parsers have a separate 100 MiB per-file limit and reject JSON nested deeper than 1,000 containers.
- Files containing NUL bytes in the initial block are reported as `binary_skipped` and are not scanned as text.
- Invalid UTF-8 is rejected rather than partially scanned. Filesystem errors are surfaced as scan errors.
- The scanner can miss secrets and produce false positives. It does not inspect images, attachments, encrypted files, or compressed archives.
- A clean scan does not prove that a file contains no personal or confidential information.
- File names and custom keyword values may themselves contain sensitive information.
- Do not commit real conversation exports, generated conversations, databases, archives, credentials, or private keys.
- The `sample/` directory is reserved for synthetic test data only.
- `.gitignore` is a convenience, not a security boundary. Review staged files and Git history before publishing.
- GitHub Actions runs Gitleaks against the complete checked-out Git history. Local scans do not replace this history check.

### Development

Install development dependencies:

```bash
python -m pip install -e ".[dev]"
```

Run checks:

```bash
python -m compileall -q src tests
ruff check .
python -m pytest -q
python -m pip wheel --no-deps --wheel-dir dist .
```

`make check` runs compilation, lint, tests, and the repository source scan. It does not build the wheel.

CI tests Python 3.10, 3.12, and 3.13, and builds and runs the Docker image.

### Configuration

No environment variables, API keys, or external services are required. Custom keywords are supplied through a UTF-8 text file with one term per line.

### License

MIT. See [LICENSE](LICENSE).
