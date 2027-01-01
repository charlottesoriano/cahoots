def reject_null(value):
    """For edits: a field may be left out, but not set to null.

    Without this, null passes the schema and then breaks on the NOT NULL column.
    """
    if value is None:
        raise ValueError("can't be null, leave it out to keep the current value")
    return value
