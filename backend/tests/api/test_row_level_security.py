def test_every_table_has_row_level_security(sql):
    """A new table without it can be read by anyone through Supabase's public API.

    Fix it with this in the table's migration:
    op.execute('ALTER TABLE public.<table> ENABLE ROW LEVEL SECURITY')
    """
    unprotected = sql(
        "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace "
        "AND relkind IN ('r', 'p') AND NOT relrowsecurity"
    )
    assert unprotected == []
