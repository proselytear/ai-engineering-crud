# Первый запуск Notes и подключение ИИ-агента

Начнём с одного проекта. Notes позволяет создавать, читать, изменять и удалять заметки по HTTP. Вы запустите его в Docker, подключите папку к своему ИИ-агенту и проверите его предположение на работающем приложении. До М11 достаточно одного проекта. Если у вас пока нет агента или аккаунта, те же наблюдения можно получить самостоятельно.

Если вы идёте по курсу с начала, перейдите к разделу 1. Если открыли отдельное задание, воспользуйтесь [установкой по номеру модуля](#отдельный-практикум).

## Отдельный практикум

Допустим, вы сразу хотите сравнить два способа проверки изменений в М17. Нужны три репозитория и общий файл запуска. Без него Docker ищет команды в родительской папке и видит только сервис `init`.

1. Запустите Docker с поддержкой Linux-контейнеров. В пустую папку `ai-course` сохраните [установщик compose.yaml](https://raw.githubusercontent.com/proselytear/ai-engineering-crud/main/start/compose.yaml). Если у вас уже есть папка курса, прочтите раздел [о повторной установке](#повторная-установка-и-переход-со-старого-комплекта).
2. Откройте терминал в `ai-course`. На Windows используйте WSL. До первого запуска нужен доступ к GitHub и реестрам образов. Проверьте, что `docker version` видит Server, а `docker compose version` показывает версию Compose. Если установлен только `docker-compose` первого поколения, обновите Docker.
3. Подставьте код нужного задания из таблицы. В примере ниже он равен `m17`.

| Код латиницей | Что установит `init --module` в пустой папке | Откуда запускать `study` |
|---|---|---|
| `intro`, `m01` по `m10` | CRUD | `workspace/ai-engineering-crud` |
| `m11` по `m16` | CRUD, Harness, общий Compose и Makefile | `workspace` |
| `m17`, `m18`, `u01` по `u08`, `outro` | Всё перечисленное и Evals | `workspace` |

```sh
mkdir -p workspace
docker compose run --rm init --module m17
```

Установщик выведет версию Git внутри контейнера, коммиты проектов и команды для выбранного модуля. Перейдите в указанную папку ровно один раз. Для М17 выполните следующее.

```sh
cd workspace
docker compose --profile "*" config --services
docker compose run --rm study doctor m17
docker compose run --rm study start m17 --from-sample
```

В списке должны быть `study`, `harness` и `eval-platform`. Команда `doctor` проверит файлы задания и доступность проектов для `study`. Она не запускает приложение и модель. Команда `start` откроет запись в `ai-engineering-crud/course/.work/m17/decision.md`. Теперь откройте [условие М17](../course/units/m17/README.md) и переходите к разбору. Для другого задания найдите его код в [карте практикумов](../course/ROUTE.md).

Если вы начинаете с [М08](../course/units/m08/README.md), остановитесь после `doctor`. Сначала выполните шаг 1 на бумаге. Команды `start` и `inputs` могут показать наблюдения автора М07, а в этом опыте важен ваш собственный прогноз.

Выберите один вариант старта. Флаг `--from-sample` берёт готовые входные данные вместо предыдущей записи. Если вы уже проходили М16 и хотите использовать свой результат, выполните `docker compose run --rm study start m17` без флага. Для введения всегда используйте `docker compose run --rm study start intro`. Если вы уже начали задание, сначала проверьте `docker compose run --rm study status`. Повторять предыдущие задания для установки не требуется.

Для разбора сохранённых примеров достаточно сервиса `study`. Порты понадобятся при запуске соответствующих сервисов. На `127.0.0.1` приложение Notes занимает `18080`, интерфейс Hindsight `29999`, Grafana `23000`. Если до перехода на общий комплект у вас запущен CRUD, сначала остановите его из `workspace/ai-engineering-crud` командой `docker compose --profile "*" down`. Если общий стенд уже работает, используйте его из `workspace` и для ранних занятий. Не поднимайте вторую копию на том же порту.

## 1. Подготовьте проект

Нужен Docker с Linux-контейнерами и командой `docker compose`. На Windows подойдёт терминал WSL с доступом к Docker Desktop. Храните проект в домашнем каталоге WSL. В macOS и Linux откройте обычный терминал. При первой загрузке нужен доступ к GitHub, Docker Hub и Maven Central. Git, Java, Python и k6 входят в учебные образы. Все команды можно выполнить без Make.

Создайте пустую папку `ai-course`. Сохраните в неё [compose.yaml](https://raw.githubusercontent.com/proselytear/ai-engineering-crud/main/start/compose.yaml). Убедитесь, что браузер не добавил расширение `.txt`. Откройте терминал в этой папке. Если скачали ZIP с исходниками, можно вместо неё использовать папку `start` из распакованного архива.

```sh
docker version
docker compose version
mkdir -p workspace
docker compose run --rm init
cd workspace/ai-engineering-crud
docker compose run --rm git status --short --branch
docker compose run --rm tools doctor
```

- В выводе `docker version` нужны разделы Client и Server. Если второго нет, запустите Docker и дождитесь его готовности.
- Установщик `init` скачивает только `ai-engineering-crud` и в новом клоне создаёт вашу ветку `my-notes`. В первой строке состояния Git увидите её имя. При повторном запуске останутся выбранная ветка и ваши файлы.
- Проверка `doctor` показывает версии инструментов и проверяет комплект заданий. Ищите `OK` в конце. Личные решения здесь не проверяются.

Оставьте терминал в `workspace/ai-engineering-crud`. Все команды до конца раздела 4 выполняются из этой папки. Файл `compose.yaml` здесь уже другой. Он запускает приложение и инструменты для работы с ним.

## 2. Запустите приложение

```sh
docker compose up -d --build --wait app
docker compose ps app
docker compose run --rm tools smoke
```

Первая сборка может занять несколько минут. Дождитесь состояния `healthy` у `app`. Откройте [список заметок](http://127.0.0.1:18080/notes) в браузере. На новом экземпляре увидите `[]`. Проверка `smoke` выводит `GET /notes 200, записей 0`. Если вы уже добавили заметки, их число может отличаться.

## 3. Подключите ИИ-агента

В клиенте выберите открытие папки проекта. Укажите `ai-course/workspace/ai-engineering-crud`. На верхнем уровне должны быть видны `AGENTS.md`, `app` и `course`. Открывать всю папку `workspace` не нужно.

Откройте новую беседу. Разрешите только чтение. Если в клиенте нет ограничений доступа, приложите только публичные файлы [AGENTS.md](../AGENTS.md) и [app/README.md](../app/README.md). Текст запроса сам по себе не ограничивает права программы.

```text
Прочитай AGENTS.md и app/README.md.
Что произойдёт с созданной заметкой при перезапуске приложения?
Приведи короткий фрагмент документации, на котором основан ответ.
Команды не выполняй, файлы не меняй.
```

Если у вас нет ИИ-агента, прочитайте два файла сами. Запишите прогноз. В следующем разделе вы проверите его на своём экземпляре Notes.

## 4. Проверьте первый прогноз и сохраните результат

```sh
docker compose run --rm study status
docker compose run --rm study start intro
```

Откройте `course/.work/intro/decision.md` в редакторе. Если скрытые каталоги не видны, откройте файл по полному пути. Прочитайте [условие введения](../course/units/intro/README.md). В чистый диалог без доступа к проекту передайте [учебный запрос](../course/units/intro/prompt.txt) или ответьте на него сами. До запуска запишите, сколько символов будет в заголовке при чтении по номеру.

```sh
docker compose run --rm tools first-note
```

Команда отправляет в Notes запрос на создание заметки с двумя пробелами в заголовке и текстом `draft`. В ответе на POST найдите статус `201` и номер `id`. Проверьте, что следующий GET использовал именно этот номер, вернул `200` и сохранил длину заголовка. На исходной версии ожидается `2`. Каждый повтор команды добавляет ещё одну запись.

Обновите [список заметок](http://127.0.0.1:18080/notes). Теперь проверьте прогноз о перезапуске. Это действие очистит все заметки в памяти учебного сервера.

```sh
docker compose restart app
docker compose up -d --wait app
docker compose run --rm tools smoke
docker compose run --rm git status --short --branch
```

Список снова пуст. [Контроллер](../app/src/main/java/notes/NotesController.java) хранит записи в памяти процесса. Убедитесь, что исходники в Git остались прежними, а файл с вашими выводами доступен. Если запуск сервера пришлось отложить, переходите к сохранённой записи и укажите в ответе, какие шаги вы не запускали.

```sh
docker compose run --rm study demo intro
```

Это отдельный контрольный пример. Сопоставьте создание и чтение в рамках одного запуска. Повтор номера в другом запуске ещё не означает, что вы прочитали ту же запись. Заполните четыре раздела `decision.md` и проверьте запись.

```sh
docker compose run --rm study check intro --mode mixed
docker compose run --rm study status
```

Режим `mixed` подходит для сочетания своего опыта и готового примера. Для самостоятельного запуска без готового примера выберите `docker compose run --rm study check intro --mode live`. Для работы только по записи используйте `docker compose run --rm study check intro --mode record`. При повторной проверке без флага сохранится прежний режим.

Команда `study` ведёт журнал и показывает примеры. Если в уроке указано `python3 units/m01/lab.py` из папки `course`, используйте `docker compose run --rm study demo m01`. Аргументы после имени файла сохраняются. Для других скриптов из `course` вместо `python3` используйте `docker compose run --rm lab`.

Для следующего задания выполните `docker compose run --rm study start m01`. [Карта заданий](../course/ROUTE.md) поможет выбрать следующий шаг. [Инструкция по Docker](../docker/README.md) объясняет тестирование, локальную поставку и диагностику.

**На этом подготовка к первым занятиям закончена.** Если сервер пока не нужен, выполните `docker compose down`. Файлы в `course/.work` останутся на компьютере. Чтобы продолжить после перерыва, войдите в `workspace/ai-engineering-crud` и выполните `docker compose run --rm study status`.

## 5. М11. Подключите Harness

К этому моменту у вас есть работающий CRUD и журнал. В М11 вы вынесете правила выполнения поручений в отдельную платформу. Она может обслуживать разные проекты. Какой каталог открыть и что разрешить, определяют параметры запуска и контракт приложения.

Начните в `workspace/ai-engineering-crud`. Остановите первый экземпляр, чтобы освободить сеть и порт. Перейдите на два уровня вверх, в папку с первоначальным файлом установки.

```sh
docker compose --profile "*" down
cd ../..
docker compose run --rm init harness
cd workspace
docker compose --profile "*" config --services
docker compose up -d --build --wait app
docker compose run --rm study status
```

В `workspace` теперь две соседние папки проектов, общий `compose.yaml` и `Makefile`. Найдите `harness` в списке сервисов и сверьте, что ваши предыдущие записи видны в `study status`. При первом запуске из новой папки Compose может создать отдельный кеш Maven. Файлы журнала по-прежнему лежат в том же CRUD.

**Дальше запускайте стенд из `workspace`.** Открытую в агенте папку менять не нужно. Для работы над самой платформой заведите отдельную сессию с папкой `ai-engineering-harness`.

```sh
docker compose run --rm harness
PROJECT=../ai-engineering-crud docker compose run --rm harness validate --project /project
PROJECT=../ai-engineering-crud docker compose run --rm harness
```

Первая команда работает с минимальным примером. Для второй и третьей путь считается от файла Compose в репозитории Harness. Сравните `project_id`, `feature_trace_id` и `contract_sha256`. Для учебного запуска ожидайте `source_reads=1`, `sends=0` и `verdict=verified`. Здесь проверяется соответствие входного файла контракту. Модель ещё не вызывалась. Код приложения открыт только для чтения, новый журнал попадает в его `.harness/runs`.

## 6. Добавляйте сервисы по мере прохождения курса

| Задача | Команда Docker Compose | С Make |
|---|---|---|
| Проверить окружение | `docker compose run --rm tools doctor` | `make doctor` |
| Поднять приложение | `docker compose up -d --build --wait app` | `make up` |
| Создать и прочитать учебную заметку | `docker compose run --rm tools first-note` | `make first-note` |
| Посмотреть прогресс | `docker compose run --rm study status` | `make study ARGS='status'` |
| Увидеть решение OPA | `docker compose run --rm policy-demo` | `make policy-demo` |
| Проверить Rego | `docker compose run --rm policy-test` | `make policy-test` |
| Поднять OPA, Vault и БД | `docker compose --profile security up -d --wait opa access-db vault` | `make security-up` |
| Проверить отзыв и срок | `docker compose run --rm --build access-test` | `make access-test` |
| Сравнить задачи Hermes и Beads | `docker compose run --rm --build agent-demo` | `make agent-demo` |
| Открыть память | `docker compose up -d --wait hindsight` | `make memory-up` |
| Проверить запись и поиск | `docker compose run --rm memory-demo` | `make memory-demo` |
| Запустить сервер Ollama без весов | `docker compose up -d --wait ollama` | `make inference-up` |
| Открыть наблюдаемость | `docker compose --profile observability up -d --wait collector grafana` | `make observability-up` |
| Пройти маршрут в копиях | `docker compose run --rm lab rehearse.py` | `make route` |

Перед первым запуском ознакомьтесь с [политикой и временным доступом](https://github.com/proselytear/ai-engineering-harness/tree/main/infrastructure/security) и [агентами, памятью и моделями](https://github.com/proselytear/ai-engineering-harness/tree/main/infrastructure/agents). В составе комплекта команды этих руководств выполняйте из workspace. Hindsight доступен на [127.0.0.1:29999](http://127.0.0.1:29999). Для проверки записи учебных фрагментов отдельная LLM не требуется. Генерация с реальной моделью требует отдельной загрузки весов. Контейнеры не получают настройки ваших настольных ИИ-ассистентов.

## 7. М17. Подключите независимую оценку

Теперь вы меняете сам Harness. Как заметить, что изменение помогло одному потребителю платформы и сломало другого? Для этого понадобится третий репозиторий. В нём собраны независимые сценарии и два небольших примера потребителей.

Начните в `workspace`. Вернитесь на один уровень вверх, выполните установку и снова войдите в `workspace`. Уже подключённые проекты останутся на месте.

```sh
cd ..
docker compose run --rm init evals
cd workspace
docker compose --profile "*" config --services
```

Найдите `eval-platform` в списке. Во время каждой серии оставьте файлы платформы и оценщика без изменений. При расхождении версий Evals остановится с `version_changed`.

```sh
docker compose run --rm --build eval-platform
docker compose run --rm --build eval-project
docker compose run --rm --build eval-regression
```

| Команда | Что проверяется | Контрольный результат |
|---|---|---|
| `eval-platform` | Общие правила платформы | 36/36 |
| `eval-project` | Изоляция двух потребителей, `manifest` и `lexicon` | 21/21 |
| `eval-regression` | Переход на резервную модель и отказы | 44/44 |

Передавать путь к Notes или запускать HTTP-сервер не требуется. Отчёты оценщика лежат в `ai-engineering-evals/.work`. [Критерии и ожидаемые результаты](https://github.com/proselytear/ai-engineering-evals#readme).

[Проверки поведения учебного продукта](../course/evals/README.md) остаются в его репозитории. Из `workspace` их можно запустить так.

```sh
docker compose run --rm lab evals/check.py
docker compose run --rm lab evals/routes.py --negative-controls
```

Если поменяли код Harness, Evals или общий входной словарь, повторите все три проверки на одной версии перед отправкой. При несовместимых отчётах `eval-summary` завершится с кодом 2 до отправки. [Как сопоставить отчёты](../course/units/m18/README.md).

Пока Collector не запущен, достаточно локальных отчётов. После настройки наблюдаемости из раздела 8 вызовите `docker compose run --rm eval-summary`. В [Grafana](http://127.0.0.1:23000/d/harness-evals/evals) появится сводка. Откройте исходный отчёт, если нужно разобраться в конкретном расхождении.

## 8. М18. Сопоставьте запуск, политику и доступ

После запуска security и observability выполните четыре команды.

```sh
docker compose run --rm telemetry-ready
docker compose run --rm observed
docker compose run --rm --build access-test
docker compose run --rm audit-export
```

Откройте [историю изменений](http://127.0.0.1:23000/d/harness-feature/history) и введите `minimal/HE-100`. В [доступах](http://127.0.0.1:23000/d/harness-access/access) найдите попытки из последнего запуска по его trace_id. Для каждого успешного чтения сравните статус, число строк и признак того же соединения. У одного изменения может быть несколько разных запусков. Их связывает feature_trace_id. События теста доступа и исполнения Harness получены в разных процессах и имеют собственные trace_id.

## 9. Полный запуск и завершение

Если ресурсов достаточно, выполните `make up-full` или следующие команды. Для первых занятий достаточно разделов 1-4.

```sh
docker compose --profile security --profile observability --profile memory --profile inference up -d --build --wait app opa access-db vault collector grafana ollama hindsight
docker compose run --rm hermes --version
docker compose run --rm --build beads ready
docker compose ps
docker stats --no-stream
```

Для остановки всех профилей этого комплекта выполните `docker compose --profile "*" down` или `make down`. Содержимое рабочих каталогов и именованных томов сохраняется. Временные права учебной БД, журнал Grafana и данные Vault dev после пересоздания стенда нужно получить заново. Не добавляйте флаг удаления томов, если хотите сохранить память и доску.

## Повторная установка и переход со старого комплекта

Если вы начали курс до обновления репозиториев и Git не находит версию из `versions.json`, сохраните старую папку целиком. В соседней пустой папке скачайте [текущий установщик](https://raw.githubusercontent.com/proselytear/ai-engineering-crud/main/start/compose.yaml) и выполните `docker compose run --rm init --module m17`, подставив код нужного модуля. Вручную перенесите свои правки. Для переноса проверенных записей до начала заданий используйте [pack и unpack](../course/README.md#перенос) из своего каталога `course`. Весь каталог `.work` переносить небезопасно. В нём могут быть временные разрешения. Оставьте новые каталоги `.git` и новый `start/kit` на месте. Проверьте `docker compose run --rm study status` из каталога, указанного установщиком. Обычный `git pull` не соединит две независимые истории.

Установочные команды выполняются в исходной папке `ai-course` с загруженным файлом, а команды занятий в том каталоге, где находится нужный проект. Для М11 и М17 нужна та же исходная папка. Если у вас уже есть три клона и общая конфигурация, начинайте из `workspace`. Останавливать старый комплект или клонировать заново ради первого занятия не требуется.

| Из папки `ai-course` | Что добавится | Где продолжать |
|---|---|---|
| `docker compose run --rm init` | Приложение | `workspace/ai-engineering-crud` |
| `docker compose run --rm init harness` | Платформа, общий файл Compose и Makefile | `workspace` |
| `docker compose run --rm init evals` | Оценщик и его сервисы в общем Compose | `workspace` |

Дополнительные репозитории подключаются по порядку. Их версии зафиксированы в [versions.json](kit/versions.json) вашей копии CRUD. Новые клоны начинают работу с ветки `course`. Повтор команды сохраняет существующие клоны, локальные изменения и уже подключённые этапы. Установщик выводит текущие коммиты. Если вы перешли на другую версию, он оставит её и покажет ожидаемую.

Для `init --module` нужны две вещи. Сначала сохраните актуальный `start/compose.yaml` из GitHub как `ai-course/compose.yaml`. Затем убедитесь, что клон CRUD содержит `start/kit/modules.json` и команда `docker compose run --rm study help` показывает `doctor`. Обновление одного установщика не обновляет ваш клон. Если в нём нет этих изменений, сохраните его целиком, заведите соседнюю папку и повторите установку с текущим файлом. Установщик не переключает существующие ветки и не переносит ответы между папками.

В режиме `--module` установщик сверяет Git origin и коммиты необходимых дополнительных проектов с `versions.json`. При несовпадении версии он останавливается, оставляя выбранный коммит и файлы на месте. Совпадение коммита не гарантирует, что в рабочем каталоге нет ваших правок. При сомнениях сначала сохраните отдельную копию. После прерванного скачивания повторите ту же команду из `ai-course`.

Старый установщик загружал три проекта сразу. Для поэтапной установки используйте новый [compose.yaml](https://raw.githubusercontent.com/proselytear/ai-engineering-crud/main/start/compose.yaml). Если в вашем клоне ещё нет `start/kit/harness.yaml` или команды `study`, продолжайте по инструкции вашей версии либо подготовьте новую папку рядом. Перенос записей описан [в руководстве](../course/README.md#перенос). Сохраните старую папку до проверки всех своих записей.

Если вы меняли общий `compose.yaml` или `Makefile`, установщик остановится, сохранив ваши файлы. Сравните их с [комплектом](kit/). Для ручной настройки в папке рядом с клонами двух проектов нужен `kit/harness.yaml` под именем `compose.yaml`. Для трёх проектов используйте `kit/compose.yaml`. В обоих случаях общий Makefile берётся из `kit/Makefile`. Сохраните свои изменения перед объединением.

## Если что-то пошло не так

| Симптом | Что проверить |
|---|---|
| `Cannot connect to the Docker daemon` | Запустите Docker Desktop или службу Docker. Дождитесь ответа Server в `docker version`. |
| `unknown ... include` или `start_interval` | Проверьте `docker compose version`. Обновите Compose вместе с Docker Desktop. |
| `no such service: study` | Из `ai-course` выполните `docker compose run --rm init --module m17` с кодом своего задания и перейдите в папку, указанную в выводе. Если `init` не распознаёт `--module`, обновите установщик и проверьте клон CRUD по инструкции выше. |
| `no configuration file` | В первом каталоге лежит файл для init, внутри workspace общий compose.yaml появляется в М11. До М11 откройте workspace/ai-engineering-crud. Сверьте текущую папку. |
| `port is already allocated` | Проверьте `docker ps`. Для приложения задайте `NOTES_PORT=18081` в файле `.env` рядом с тем Compose, из которого запускаете приложение, и поменяйте адрес в браузере. |
| `Pool overlaps` | При ошибке на шаге `init` задайте свободную подсеть установщика через `INIT_SUBNET` в `ai-course/.env` и повторите команду из `ai-course`. [Пример для установки Harness](../course/units/m11/README.md). При ошибке в `workspace` проверьте, нет ли второго экземпляра стенда. Для своей сети можно установить свободную подсеть через NOTES_SUBNET, ACCESS_LAB_SUBNET или переменные конкретного профиля. Чужие сети удалять не нужно. |
| Docker не скачивает образ | Проверьте интернет, доступ к реестру и свободное место. Повторите команду после восстановления соединения. Новое клонирование не требуется. |
| `version_changed` | Дождитесь сохранения файлов редактором и повторите ту же серию на неизменном дереве. |
| В Grafana пусто | Проверьте выбранное время, `exported` в ответе, состояние collector и адрес дашборда. Обычный офлайн-запуск ничего не экспортирует. |
