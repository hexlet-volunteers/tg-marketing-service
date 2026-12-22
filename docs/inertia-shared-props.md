# Inertia shared props

Каждый Inertia-ответ проекта содержит канонический набор общих props. Они формируются в `config.middleware.SharedInertiaPropsMiddleware` и являются единственным источником состояния авторизации, CSRF-токена и flash-сообщений для фронтенда.

## Контракт

```json
{
  "auth": null | {
    "id": number,
    "name": string,
    "email": string,
    "avatar_url": string | null,
    "role": "guest" | "user" | "partner" | "admin" | "channel_moderator"
  },
  "role": "guest" | "user" | "partner" | "admin" | "channel_moderator",
  "is_admin": boolean,
  "csrfToken": string,
  "flash": null | { "success"?: string, "error"?: string }
}
```

### auth

Объект авторизованного пользователя или `null` для гостя.

| Поле | Описание |
|------|----------|
| `id` | PK пользователя |
| `name` | `get_full_name()` или `username` |
| `email` | Email пользователя |
| `avatar_url` | URL аватара или пустая строка |
| `role` | Роль пользователя в нижнем регистре |

### role

Текущая роль сессии. Гости всегда получают `"guest"`. Авторизованные пользователи получают одну из ролей: `"user"`, `"partner"`, `"admin"`, `"channel_moderator"`.

### is_admin

`true`, если пользователь имеет роль `"admin"`, является staff (`is_staff`) или superuser (`is_superuser`). Для гостя — `false`.

### csrfToken

Токен CSRF для текущей сессии. Единственное место его формирования — `config.middleware.SharedInertiaPropsMiddleware`. Не дублировать вручную во views.

### flash

Одноразовое сообщение из сессии.

```json
{"success": "Пользователь успешно зарегистрирован"}
{"error": "Недостаточно прав"}
```

Записывается перед redirect:

```python
request.session["flash"] = {"success": "Профиль изменён."}
return redirect(...)
```

Middleware извлекает его через `request.session.pop("flash", None)` и передаёт в props. Использование отдельных ключей `flash_success` / `flash_error` запрещено.

## Правило расширения

Смежные задачи, которым нужно добавить новое общее поле (например, `show_upgrade_banner`), **не создают собственный `share()`**. Они расширяют `config.middleware.SharedInertiaPropsMiddleware`:

```python
# config/middleware.py
share(
    request,
    auth=...,
    role=...,
    csrfToken=...,
    flash=...,
    show_upgrade_banner=...,
)
```

Это единственный слой определения общих props.

### show_upgrade_banner и plan_code

| Ключ | Тип | Значение |
| ---  | --- | --- |
| `show_upgrade_banner` | bool | `true` для авторизованного пользователя на тарифе Free (или без подписки), иначе `false` |
| `plan_code` | string \| null | рекомендуемый тариф (`Pro`), когда баннер включён, иначе `null` |

Флаг считается централизованно в `SharedInertiaPropsMiddleware._get_upgrade_banner`
и доступен на всех экранах без дублирования по view. Статус подписки не учитывается.

**Триггер «близость к лимитам» пока не реализован.** Использование каналов и
AI-запросов считается отдельными запросами к БД, а middleware выполняется на
каждый запрос, поэтому такой расчёт нельзя делать здесь напрямую. Когда он
понадобится, лимиты нужно считать отдельным сервисом или кэшем, а решение о
показе баннера оставить в `_get_upgrade_banner`.
