from app.config import Settings


def test_database_url_escapes_special_characters_in_password():
    settings = Settings(
        _env_file=None,
        postgres_user="u",
        postgres_password="p@ss/word",
        postgres_db="d",
        postgres_host="127.0.0.1",
        postgres_port=5433,
    )
    url = settings.database_url.render_as_string(hide_password=False)
    assert url == "postgresql+psycopg://u:p%40ss%2Fword@127.0.0.1:5433/d"
