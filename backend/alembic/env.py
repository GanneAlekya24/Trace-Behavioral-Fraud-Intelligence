from alembic import context
from sqlalchemy import create_engine

from app.settings import settings

config = context.config
url = config.get_main_option("sqlalchemy.url") or settings.postgres_url  # tests override it
if context.is_offline_mode():
    context.configure(url=url, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with create_engine(url).connect() as conn:
        context.configure(connection=conn)
        with context.begin_transaction():
            context.run_migrations()
        conn.commit()
