# Phase 9 — Error responses

Every HTTP error has the same shape, whatever went wrong:

```json
{
  "error": {
    "code": "validation_error",
    "message": "The request is not valid",
    "fields": [{ "field": "amount", "message": "Input should be greater than 0" }]
  }
}
```

- **`code`**: for the app to check. It never changes for the same kind of error.
- **`message`**: for people to read. The wording can change, so don't compare it in code.
- **`fields`**: only filled in for `validation_error`. List items use their position, like
  `shares.0.user_id`. `body` means the problem is about several fields together.

| Status | `code`               | Meaning                                            |
| ------ | -------------------- | -------------------------------------------------- |
| 400    | `bad_request`        | e.g. a webhook with an invalid signature           |
| 401    | `unauthorized`       | not logged in, or the token expired                |
| 403    | `forbidden`          | logged in, but not allowed                         |
| 404    | `not_found`          |                                                    |
| 405    | `method_not_allowed` |                                                    |
| 409    | `conflict`           | e.g. voting on a closed poll                       |
| 410    | `gone`               | an expired invite                                  |
| 413    | `too_large`          | the request is over 1 MB                           |
| 422    | `validation_error`   | the input is wrong, see `fields`                   |
| 500    | `internal_error`     | a bug or an outage; details are in the server log  |
| 503    | `unavailable`        | `/health` can't reach the database                 |

## In the code

- Keep using `raise HTTPException(status_code=404, detail="...")`. The handlers in
  `core/errors.py` turn it into this shape.
- Unexpected exceptions become a plain 500, so internal details never reach the client.
- Validation errors don't repeat what was sent, so private data isn't echoed back.
- On an edit schema, use `reject_null` (`schemas/validators.py`) for fields that are
  required in the database. Leaving a field out keeps it; `null` only works for fields
  that can be empty.

WebSockets use close codes instead, see
[`../phase-5/websocket-endpoint.md`](../phase-5/websocket-endpoint.md).
